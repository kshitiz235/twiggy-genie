"""The web page's connection to Genie: chat messages and live order updates, both streamed."""
import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api import Credentials, current_user, get_engine
from app.config import settings
from app.genie.agent import ChatState, Genie
from app.genie.model import ChatModel, ModelError
from app.genie.tools import open_tools
from app.models import Conversation, Order, User
from app.services import orders
from app.services.errors import ServiceError

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api")

ORDER_POLL_SECONDS = 2
MESSAGES_ALLOWED = 20
MESSAGE_WINDOW_SECONDS = 600
recent_messages: dict[int, deque[float]] = defaultdict(deque)  # user id -> when they sent messages


class ChatInput(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ChatLine(BaseModel):
    role: str
    text: str


def get_model() -> ChatModel:
    if not settings.llm_api_key:
        raise ModelError("Genie's AI model is not set up yet.")
    return ChatModel(
        settings.llm_base_url, settings.llm_api_key, [name.strip() for name in settings.llm_model.split(",")], settings.llm_reasoning_effort
    )


# A streamed reply can last many seconds. These routes open a database session only for the moment
# they need it, so a slow AI model never holds a connection or a lock.


def signed_in_user_id(credentials: Credentials) -> int:
    with Session(get_engine()) as session:
        return current_user(session, credentials).id


UserId = Annotated[int, Depends(signed_in_user_id)]


@router.post("/chat")
def chat(details: ChatInput, user_id: UserId, credentials: Credentials) -> StreamingResponse:
    _check_message_limit(user_id)
    state, context = _load(user_id)
    events = _chat_events(details.message, user_id, credentials.credentials, state, context)
    return _stream(events)


@router.get("/chat")
def chat_history(user_id: UserId) -> list[ChatLine]:
    state, _ = _load(user_id)
    return [
        ChatLine(role=message["role"], text=message["content"])
        for message in state.messages
        if message["role"] in ("user", "assistant") and message["content"]
    ]


@router.delete("/chat", status_code=204)
def new_chat(user_id: UserId) -> None:
    _save(user_id, ChatState())


@router.get("/orders/{order_id}/events")
def order_events(order_id: str, user_id: UserId) -> StreamingResponse:
    """Sends the order each time its status changes, until it is delivered or cancelled."""
    first = _read_order(user_id, order_id)

    async def events() -> AsyncIterator[dict]:
        order = first
        yield {"type": "order", "order": order.model_dump(mode="json")}
        while order.status not in ("DELIVERED", "CANCELLED"):
            await asyncio.sleep(ORDER_POLL_SECONDS)
            latest = await run_in_threadpool(_read_order, user_id, order_id)
            if latest.status != order.status:
                yield {"type": "order", "order": latest.model_dump(mode="json")}
            order = latest

    return _stream(events())


async def _chat_events(
    text: str, user_id: int, token: str, state: ChatState, context: str
) -> AsyncIterator[dict]:
    try:
        model = get_model()
        async with open_tools(token) as tools:
            async for event in Genie(model, tools, state, context).answer(text):
                yield event
        await run_in_threadpool(_save, user_id, state)
    except Exception as error:
        # Nothing is saved, so a preview from a failed reply cannot be said yes to.
        cause = _model_error(error)
        if cause is None:
            log.exception("Genie failed")
        else:
            log.warning("AI model problem: %s (%s)", cause, cause.__cause__)
        await run_in_threadpool(_forget_pending, user_id)
        yield {"type": "error", "message": str(cause or "Something went wrong. Please try again.")}


def _model_error(error: BaseException) -> ModelError | None:
    """The MCP client may wrap an error in a group, so look inside."""
    if isinstance(error, BaseExceptionGroup):
        return next(filter(None, map(_model_error, error.exceptions)), None)
    return error if isinstance(error, ModelError) else None


def _stream(events: AsyncIterator[dict]) -> StreamingResponse:
    async def lines() -> AsyncIterator[str]:
        async for event in events:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    # The header asks proxies in between not to hold the text back.
    return StreamingResponse(
        lines(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


def _check_message_limit(user_id: int) -> None:
    now = time.monotonic()
    sent = recent_messages[user_id]
    while sent and now - sent[0] > MESSAGE_WINDOW_SECONDS:
        sent.popleft()
    if len(sent) >= MESSAGES_ALLOWED:
        raise ServiceError("too_many_messages", "That is a lot of messages. Please wait a few minutes.")
    sent.append(now)


def _load(user_id: int) -> tuple[ChatState, str]:
    with Session(get_engine()) as session:
        row = session.get(Conversation, user_id)
        state = ChatState(list(row.messages), row.pending, row.asked_last) if row else ChatState()
        return state, _context(session, session.get(User, user_id))


def _save(user_id: int, state: ChatState) -> None:
    with Session(get_engine()) as session:
        session.merge(
            Conversation(
                user_id=user_id, messages=state.messages, pending=state.pending, asked_last=state.asked_last
            )
        )
        session.commit()


def _forget_pending(user_id: int) -> None:
    with Session(get_engine()) as session:
        if row := session.get(Conversation, user_id):
            row.pending = None
            session.commit()


def _read_order(user_id: int, order_id: str) -> orders.OrderView:
    with Session(get_engine()) as session:
        return orders.track(session, session.get(User, user_id), order_id)


def _context(session: Session, user: User) -> str:
    """What Genie should know about this user and this moment."""
    past = session.scalars(
        select(Order)
        .where(Order.user_id == user.id, Order.cancelled_at.is_(None))
        .order_by(Order.placed_at.desc())
        .limit(3)
    )
    history = [
        {
            "restaurant": order.restaurant.name,
            "items": [{"dish_id": i.dish_id, "name": i.name, "quantity": i.quantity} for i in order.items],
        }
        for order in past
    ]
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    facts = {
        "name": user.name,
        "diet": user.diet,
        "allergies": user.allergens,
        "city": user.city_name,
        "budget_per_order": user.budget,
        "local_time": now.strftime("%A %H:%M"),
        "past_orders": history,  # for "my usual"
    }
    return f"About the user: {json.dumps(facts, ensure_ascii=False)}"
