"""Exercise polling with a simulated Boards server and no local credentials."""

import asyncio

import httpx

from hackshield_agent.boards import ROOT, Listener


def test_changes_and_comments():
    fields = {"System.Title": "Inventaire", "System.Description": "<div>Achats</div>"}
    comments = []

    def reply(request):
        if request.method == "POST":
            assert request.url.path.endswith("/wiql")
            return httpx.Response(200, json={"workItems": [{"id": 42}]})
        assert request.method == "GET"
        if request.url.path.endswith("/comments"):
            if "continuationToken" not in request.url.params:
                return httpx.Response(
                    200, json={"comments": [], "continuationToken": "next"}
                )
            return httpx.Response(200, json={"comments": comments})
        return httpx.Response(200, json={"fields": fields})

    async def scenario():
        async with httpx.AsyncClient(
            base_url=ROOT, transport=httpx.MockTransport(reply)
        ) as client:
            listener = Listener(client, "bot")
            first = await listener.poll()
            assert first[0].text == "Inventaire\nAchats"
            assert await listener.poll() == []
            fields["System.Description"] = "Correction"
            assert (await listener.poll())[0].kind == "MODIFIÉ"
            for i, (author, text) in enumerate(
                [("bot", "Précisez"), ("user", "Merci !"), ("user", "Italy North")]
            ):
                comments.append({"id": i, "createdBy": {"id": author}, "text": text})
            events = await listener.poll()
            assert len(events) == 1 and events[0].text == "Italy North"
            assert await listener.poll() == []
            comments[-1]["text"] = "italynorth"
            assert (await listener.poll())[0].kind == "COMMENTAIRE"

    asyncio.run(scenario())


def test_listener_to_graph(monkeypatch, capsys):
    """Exercise both tickets through HTTP mocks, the real graph and Hammam's gate."""
    import json

    from scripts.gate import check_parameters

    from hackshield_agent.boards import analyze_changes
    from hackshield_agent.deepseek import analyze
    from hackshield_agent.demo_tasks import TASKS

    monkeypatch.setenv("AZURE_FOUNDRY_API_KEY", "test-only")
    tasks = dict(enumerate(TASKS.items(), start=42))
    tasks[44] = ("Autre tâche", "Ne pas transmettre")
    comments = []
    calls = []
    results = {}

    def boards(request):
        path = request.url.path
        if path.endswith("/wiql"):
            return httpx.Response(200, json={"workItems": [{"id": i} for i in tasks]})
        assert request.method == "GET"
        if path.endswith("/comments"):
            return httpx.Response(
                200,
                json={"comments": comments if path.endswith("/43/comments") else []},
            )
        title, description = tasks[int(path.split("/")[-1])]
        fields = {"System.Title": title, "System.Description": description}
        if title == "Autre tâche":
            fields["System.Tags"] = "projet; interne"
        return httpx.Response(200, json={"fields": fields})

    def model(request):
        text = json.loads(request.content)["messages"][-1]["content"]
        assert "Ne pas transmettre" not in text
        fields = {
            "application": "Inventaire",
            "team": "Achats",
            "region": "Italy North" if "Italy North" in text else None,
        }
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(fields)},
                    }
                ]
            },
        )

    async def extract(number, text):
        calls.append(number)
        source, state = await analyze(
            number, text, transport=httpx.MockTransport(model)
        )
        results[number] = state
        return source, state

    async def scenario():
        async with httpx.AsyncClient(
            base_url=ROOT, transport=httpx.MockTransport(boards)
        ) as client:
            listener = Listener(client)
            await analyze_changes(listener, await listener.poll(), analyzer=extract)
            assert results[42].status == "SIMULATED"
            assert results[43].status == "WAITING_FOR_INFO"
            await analyze_changes(listener, await listener.poll(), analyzer=extract)
            assert sorted(calls) == [42, 43]
            comments.extend(
                [
                    {"id": i, "createdBy": {"id": "human"}, "text": text}
                    for i, text in enumerate(["Équipe Achats", "Italy North"])
                ]
            )
            await analyze_changes(listener, await listener.poll(), analyzer=extract)
            assert len(calls) == 3 and results[43].status == "SIMULATED"
            for state in results.values():
                import re

                params = {
                    re.sub(r"([A-Z])", r"_\1", k).upper(): v
                    for k, v in state.parameters.items()
                }
                check_parameters(params, "deliver", "italynorth")

    asyncio.run(scenario())
    assert "Ne pas transmettre" not in capsys.readouterr().out


def test_seed_skips_existing_and_creates_missing():
    """A second invocation must find both tasks without writing again."""
    import json

    from hackshield_agent.demo_tasks import TASKS, seed

    existing = {next(iter(TASKS)): 42}
    writes = []

    def reply(request):
        data = json.loads(request.content)
        if request.url.path.endswith("/wiql"):
            matches = [
                {"id": number}
                for title, number in existing.items()
                if title.replace("'", "''") in data["query"]
            ]
            return httpx.Response(200, json={"workItems": matches})
        assert request.url.path.endswith("/$Task")
        assert request.headers["Content-Type"] == "application/json-patch+json"
        title = data[0]["value"]
        writes.append(title)
        existing[title] = 43
        return httpx.Response(200, json={"id": 43})

    with httpx.Client(base_url=ROOT, transport=httpx.MockTransport(reply)) as client:
        seed(client)
        seed(client)
    assert writes == [list(TASKS)[1]]
