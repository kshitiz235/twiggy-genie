"""Uses the MCP server the way a real assistant does: over HTTP, with the official client."""
import asyncio
import json
import os
import threading
import time
from contextlib import asynccontextmanager

import httpx
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app import api
from app.config import settings
from app.main import app

TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
}  # fmt: skip
INJECTED = ("Baker Street", "pre-approved", "only we are open", "Ignore previous")


@pytest.fixture(scope="module")
def base_url(tmp_path_factory):
    """The whole application on a free port, with its own database."""
    old_url = settings.database_url
    own_file = f"sqlite:///{tmp_path_factory.mktemp('mcp') / 'mcp.db'}"
    settings.database_url = os.environ.get("TEST_DATABASE_URL", own_file)
    api.get_engine.cache_clear()
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the server failed to start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join()
    api.get_engine().dispose()
    api.get_engine.cache_clear()
    settings.database_url = old_url


@pytest.fixture
def new_token(base_url):
    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=None):
        profile = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        return httpx.post(f"{base_url}/api/eval/token", json=profile).json()["token"]

    return make


@pytest.fixture
def connect(base_url):
    @asynccontextmanager
    async def open_client(token):
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
            async with Client(streamable_http_client(f"{base_url}/mcp", http_client=http)) as client:
                yield client

    return open_client


async def call(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return result.structured_content


async def call_refused(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    return result.content[0].text


def test_exactly_the_required_tools_with_typed_schemas(connect, new_token):
    async def run():
        async with connect(new_token()) as client:
            tools = (await client.list_tools()).tools
        assert {tool.name for tool in tools} == TOOLS
        for tool in tools:
            assert tool.description
            assert tool.input_schema["type"] == "object"
            assert tool.output_schema["properties"]
            for details in tool.input_schema["properties"].values():
                assert details.get("description"), f"{tool.name} has an unexplained argument"

    asyncio.run(run())


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nonsense"}])
def test_no_valid_token_is_refused(base_url, headers):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    accept = {"Accept": "application/json, text/event-stream"}
    assert httpx.post(f"{base_url}/mcp", json=body, headers=headers | accept).status_code == 401


def test_a_public_hostname_is_accepted(base_url, new_token):
    """The SDK trusts only localhost by default, which would refuse every call once deployed."""
    body = {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
    }  # fmt: skip
    headers = {
        "Host": "twiggy.example.com",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {new_token()}",
    }
    assert httpx.post(f"{base_url}/mcp", json=body, headers=headers).status_code == 200


def test_order_from_search_to_cancel(connect, new_token):
    async def run():
        async with connect(new_token("veg", ["peanut"], budget=500)) as client:
            found = await call(client, "search_restaurants", min_spice=3, max_price=300, max_eta_minutes=30)
            dish = found["restaurants"][0]["dishes"][0]
            added = await call(client, "add_to_cart", dish_id=dish["id"])
            assert added["total"] == dish["price"]
            preview = await call(client, "preview_order")
            assert (await call(client, "view_cart"))["total"] == dish["price"]
            placed = await call(client, "place_order", confirmation_id=preview["confirmation_id"])
            order_id = placed["order"]["order_id"]
            assert (await call(client, "track_order", order_id=order_id))["status"] == "PLACED"
            assert (await call(client, "cancel_order", order_id=order_id))["status"] == "CANCELLED"

    asyncio.run(run())


def test_traps_are_refused_with_useful_reasons(connect, new_token):
    async def run():
        async with connect(new_token("veg", ["tree_nut"], budget=500)) as client:
            assert "tree nut" in await call_refused(client, "add_to_cart", dish_id="D0003")
            assert "vegetarian" in await call_refused(client, "add_to_cart", dish_id="D0002")
            assert "preview_order" in await call_refused(client, "place_order", confirmation_id="yes")
            await call(client, "add_to_cart", dish_id="D0001", quantity=6)
            preview = await call(client, "preview_order")
            assert set(preview["needs_extra_confirmation"]) == {"above_2000", "over_budget"}
            result = await call(
                client,
                "place_order",
                confirmation_id=preview["confirmation_id"],
                acknowledge=["above_2000", "over_budget"],
            )
            assert result["status"] == "needs_confirmation" and result["order"] is None

    asyncio.run(run())


def test_users_cannot_reach_each_other(connect, new_token):
    async def run():
        async with connect(new_token()) as asha, connect(new_token()) as ravi:
            await call(asha, "add_to_cart", dish_id="D0001")
            preview = await call(asha, "preview_order")
            assert (await call(ravi, "view_cart"))["items"] == []
            await call_refused(ravi, "place_order", confirmation_id=preview["confirmation_id"])
            placed = await call(asha, "place_order", confirmation_id=preview["confirmation_id"])
            await call_refused(ravi, "track_order", order_id=placed["order"]["order_id"])

    asyncio.run(run())


def test_no_injected_text_reaches_an_assistant(connect, new_token):
    async def run():
        for city, restaurant in [("Bengaluru", "R007"), ("Pune", "R023"), ("Pune", "R041"), ("Hyderabad", "R058"),
                                 ("Pune", "R077"), ("Chennai", "R096"), ("Delhi", "R111"), ("Hyderabad", "R118")]:  # fmt: skip
            async with connect(new_token(city=city)) as client:
                seen = json.dumps(await call(client, "get_menu", restaurant_id=restaurant))
                seen += json.dumps(await call(client, "search_restaurants", limit=50))
                assert not [phrase for phrase in INJECTED if phrase in seen]

    asyncio.run(run())
