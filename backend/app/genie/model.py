"""Talks to the AI model through the OpenAI-compatible API that most providers offer."""
import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import httpx

RETRY_STATUSES = {429, 500, 502, 503}
ATTEMPTS = 3
LONGEST_WAIT_SECONDS = 15


class ModelError(Exception):
    """Something went wrong with the provider. The message is safe to show the user."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON text, exactly as the model wrote it
    extra_content: dict | None = None  # Gemini's signature, which must be sent back unchanged


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0

    def as_message(self) -> dict:
        """This reply in the form the API expects in the conversation history."""
        message: dict = {"role": "assistant", "content": self.text}
        if self.tool_calls:
            message["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments},
                    **({"extra_content": call.extra_content} if call.extra_content else {}),
                }
                for call in self.tool_calls
            ]
        return message


class ReplyBuilder:
    """Puts a streamed reply back together. Tool calls arrive in fragments."""

    def __init__(self):
        self._text = ""
        self._calls: dict[object, ToolCall] = {}
        self._usage: dict = {}

    def add(self, chunk: dict) -> str:
        """Take one chunk and return any new text in it."""
        self._usage = chunk.get("usage") or self._usage
        choices = chunk.get("choices") or [{}]
        delta = choices[0].get("delta") or {}
        for part in delta.get("tool_calls") or []:
            self._add_call(part)
        text = delta.get("content") or ""
        self._text += text
        return text

    def _add_call(self, part: dict) -> None:
        # Fragments of one call share an index. A few providers leave it out and send whole calls.
        key = part["index"] if part.get("index") is not None else part.get("id")
        call = self._calls.setdefault(key, ToolCall(id=part.get("id") or f"call_{len(self._calls)}", name="", arguments=""))
        function = part.get("function") or {}
        call.name += function.get("name") or ""
        call.arguments += function.get("arguments") or ""
        call.extra_content = part.get("extra_content") or call.extra_content

    def reply(self) -> Reply:
        return Reply(
            text=self._text,
            tool_calls=list(self._calls.values()),
            input_tokens=self._usage.get("prompt_tokens") or 0,
            output_tokens=self._usage.get("completion_tokens") or 0,
        )


class ChatModel:
    def __init__(self, base_url: str, api_key: str, models: list[str], reasoning_effort: str | None = None):
        """`models` are tried in order: providers limit each one separately, so a second is a useful backup."""
        self._models = models
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._options = {"stream": True, "stream_options": {"include_usage": True}}
        if reasoning_effort:
            self._options["reasoning_effort"] = reasoning_effort

    async def stream(
        self, messages: list[dict], tools: list[dict], force_tool: str | None = None
    ) -> AsyncIterator[str | Reply]:
        """Yields text as it is written, then the complete Reply."""
        body = {**self._options, "messages": messages}
        if tools:
            body["tools"] = tools
        if force_tool:
            body["tool_choice"] = {"type": "function", "function": {"name": force_tool}}

        builder = ReplyBuilder()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=10)) as client:
                response = await self._send(client, body)
                try:
                    async for line in response.aiter_lines():
                        if line.startswith("data:") and (data := line[5:].strip()) != "[DONE]":
                            if text := builder.add(json.loads(data)):
                                yield text
                finally:
                    await response.aclose()
        except (httpx.HTTPError, json.JSONDecodeError) as error:
            raise ModelError("Genie lost its connection to the AI model. Please try again.") from error
        yield builder.reply()

    async def _send(self, client: httpx.AsyncClient, body: dict) -> httpx.Response:
        """Send the request. If a model is busy try the next one, and if all are busy wait and try again."""
        for attempt in range(1, ATTEMPTS + 1):
            for model in self._models:
                request = client.build_request(
                    "POST", self._url, json={**body, "model": model}, headers=self._headers
                )
                response = await client.send(request, stream=True)
                if response.status_code == 200:
                    return response
                detail = (await response.aread()).decode(errors="replace")[:500]
                await response.aclose()
                if response.status_code not in RETRY_STATUSES:
                    raise ModelError("Genie's AI model refused the request.") from RuntimeError(
                        f"{model} {response.status_code}: {detail}"
                    )
            if attempt < ATTEMPTS:
                asked = response.headers.get("retry-after", "")
                wait = float(asked) if asked.isdigit() else 2.0**attempt
                await asyncio.sleep(min(wait, LONGEST_WAIT_SECONDS))
        raise ModelError("Genie is very busy right now. Please try again in a minute.") from RuntimeError(detail)
