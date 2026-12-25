"""Genie's connection to the Twiggy MCP server. Genie logs in with the user's token, like any other client."""
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.mcp_server import mcp_app

# Fields that cost tokens and do not help Genie decide.
NOT_FOR_THE_MODEL = {"description", "price_band", "open_hours", "prep_minutes", "history", "confirmation_id"}


@dataclass
class ToolOutcome:
    ok: bool
    text: str  # what the model reads
    data: dict | None = None


class TwiggyTools:
    def __init__(self, client: Client, schemas: list[dict]):
        self._client = client
        self.schemas = schemas
        self.names = {schema["function"]["name"] for schema in schemas}

    async def call(self, name: str, arguments: dict) -> ToolOutcome:
        result = await self._client.call_tool(name, arguments)
        if result.is_error:
            text = result.content[0].text if result.content else "The tool failed."
            return ToolOutcome(False, re.sub(r"^Error executing tool \w+: (\w+: )?", "", text))
        data = result.structured_content
        return ToolOutcome(True, json.dumps(_trim(data), ensure_ascii=False), data)


@asynccontextmanager
async def open_tools(token: str) -> AsyncIterator[TwiggyTools]:
    # The MCP server runs inside this same program, so requests go straight to it without a network.
    http = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=mcp_app), headers={"Authorization": f"Bearer {token}"}
    )
    async with http, Client(streamable_http_client("http://twiggy/mcp", http_client=http)) as client:
        tools = (await client.list_tools()).tools
        yield TwiggyTools(client, [_as_function(tool) for tool in tools])


def _as_function(tool) -> dict:
    schema = _simplify(tool.input_schema)
    if tool.name == "place_order":
        # Genie's code supplies the confirmation id and the reasons, so the model cannot get them wrong.
        schema = {"type": "object", "properties": {}}
    return {
        "type": "function",
        "function": {"name": tool.name, "description": tool.description, "parameters": schema},
    }


def _simplify(schema):
    """Remove parts of JSON Schema that some providers reject, such as "this or null"."""
    if isinstance(schema, list):
        return [_simplify(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if "anyOf" in schema:
        real = next(option for option in schema["anyOf"] if option.get("type") != "null")
        schema = {**{key: value for key, value in schema.items() if key != "anyOf"}, **real}
    dropped = ("title", "default", "exclusiveMinimum", "additionalProperties")
    return {
        key: {name: _simplify(value) for name, value in part.items()} if key == "properties" else _simplify(part)
        for key, part in schema.items()
        if key not in dropped
    }


def _trim(value):
    if isinstance(value, dict):
        return {k: _trim(v) for k, v in value.items() if k not in NOT_FOR_THE_MODEL and v is not None}
    if isinstance(value, list):
        return [_trim(item) for item in value]
    return value
