"""Check restart behavior and comment submission without Azure credentials."""

import asyncio
import json

import httpx

from hackshield_agent.boards import ROOT, Listener, analyze_changes
from hackshield_agent.storage import Store
from hackshield_agent.workflow import Request, process


def test_restart_and_comment_deduplication(tmp_path):
    db = tmp_path / "boards.db"
    calls = []
    human_comments = []

    def reply(request):
        if request.url.path.endswith("/wiql"):
            return httpx.Response(200, json={"workItems": [{"id": 42}]})
        if request.method == "POST" and request.url.path.endswith("/comments"):
            calls.append(json.loads(request.content)["text"])
            return httpx.Response(200, json={"id": 8})
        if request.url.path.endswith("/comments"):
            return httpx.Response(200, json={"comments": human_comments})
        return httpx.Response(
            200,
            json={
                "fields": {
                    "System.Title": "Inventaire",
                    "System.Description": "Inventaire pour équipe Achats",
                }
            },
        )

    async def analyzer(number, text):
        region = "italynorth" if "italynorth" in text else None
        return "mock", await process(
            Request(
                ticket_id=number, application="Inventaire", team="Achats", region=region
            )
        )

    async def cycle():
        async with httpx.AsyncClient(
            base_url=ROOT, transport=httpx.MockTransport(reply)
        ) as client:
            for _ in range(2):
                store = Store(db)
                listener = Listener(client, store=store)
                await analyze_changes(
                    listener,
                    await listener.poll(),
                    analyzer=analyzer,
                    write_comments=True,
                )
                store.close()
            assert len(calls) == 1
            human_comments.append(
                {"id": 9, "createdBy": {"id": "human"}, "text": "italynorth"}
            )
            store = Store(db)
            listener = Listener(client, store=store)
            await analyze_changes(
                listener, await listener.poll(), analyzer=analyzer, write_comments=True
            )
            assert len(calls) == 1
            assert (
                store.connection.execute("SELECT status FROM tickets").fetchone()[0]
                == "SIMULATED"
            )
            store.close()

    asyncio.run(cycle())


def test_uncertain_comment_is_checked_before_a_new_attempt(tmp_path):
    """Boards stored the comment but its answer was lost: never post it twice."""
    from hackshield_agent.boards import publish_clarification

    stored = []

    def reply(request):
        if request.method == "POST":
            stored.append({"text": json.loads(request.content)["text"]})
            raise httpx.ReadTimeout("response lost")
        return httpx.Response(200, json={"comments": stored})

    async def cycle():
        async with httpx.AsyncClient(
            base_url=ROOT, transport=httpx.MockTransport(reply)
        ) as client:
            store = Store(tmp_path / "uncertain.db")
            listener = Listener(client, store=store)
            message = "Merci de préciser la région."
            try:
                await publish_clarification(listener, 42, message)
            except httpx.ReadTimeout:
                pass
            await publish_clarification(listener, 42, message)
            assert len(stored) == 1
            state = store.connection.execute("SELECT state FROM comments").fetchone()
            assert state[0] == "POSTED"
            store.close()

    asyncio.run(cycle())
