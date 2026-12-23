"""Follow complete requests up to the published address, with simulated services."""

import asyncio
import io
import json
import re
import zipfile

import httpx
import pytest
from scripts.gate import Refused, check_duplicate, check_parameters

from hackshield_agent.boards import (
    ROOT,
    Listener,
    analyze_changes,
    publish_clarification,
)
from hackshield_agent.dispatch import Dispatcher, read_result
from hackshield_agent.storage import Store
from hackshield_agent.workflow import Request, process


class Azure:
    """Boards and Pipelines in memory. The real gate checks every launch."""

    def __init__(self, outcomes=("ok",)):
        self.outcomes = list(outcomes)
        self.runs = {}
        self.comments = {}
        self.tickets = {42: "Déployer Inventaire en Italy North pour l'équipe Achats"}
        self.lose_launch_answer = False
        self.fail_comment = 0
        self.finished = True
        self.closed = set()
        self.cost = None
        self.capacity = None

    def archive(self, run):
        outcome = self.outcomes[min(run["id"] - 101, len(self.outcomes) - 1)]
        if self.capacity is not None:
            outcome = run["outcome"]
        if outcome == "none":
            return None
        result = {"deploymentId": run["number"], "status": "failed"}
        if outcome == "ok":
            url = "http://203.0.113.10"
            result |= {"status": "succeeded", "frontUrl": url, "apiUrl": url}
            if self.cost is not None:
                result["cost"] = {"currency": "EUR", "monthly": self.cost}
        else:
            result["error"] = {"code": outcome, "stage": "infra"}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "deployment-result/deployment-result.json", json.dumps(result)
            )
        return buffer.getvalue()

    def launch(self, body):
        parameters = body["templateParameters"]
        assert body["resources"]["repositories"]["self"]["refName"] == "refs/heads/main"
        names = {
            re.sub(r"([A-Z])", r"_\1", k).upper(): v for k, v in parameters.items()
        }
        check_parameters(names, "deliver", "italynorth")
        run = {"id": 101 + len(self.runs), "number": parameters["deploymentId"]}
        if self.capacity is not None:
            run["outcome"] = "ok" if self.capacity else "QUOTA_EXCEEDED"
            self.capacity -= bool(self.capacity)
        self.runs[run["id"]] = run
        twins = [
            {"id": r["id"]} for r in self.runs.values() if r["number"] == run["number"]
        ]
        check_duplicate(twins, run["id"])
        return run

    def __call__(self, request):
        path, method = request.url.path, request.method
        if path.endswith("/wiql"):
            return httpx.Response(
                200, json={"workItems": [{"id": i} for i in self.tickets]}
            )
        if path.endswith("/comments"):
            number = int(path.split("/")[-2])
            found = self.comments.setdefault(number, [])
            if method == "POST":
                if self.fail_comment:
                    self.fail_comment -= 1
                    return httpx.Response(503)
                found.append(
                    {
                        "id": len(found) + 1,
                        "createdBy": {"id": "bot"},
                        "text": json.loads(request.content)["text"],
                    }
                )
            return httpx.Response(200, json={"comments": found})
        if "/workitems/" in path and request.url.params.get("fields") == "System.State":
            state = "Closed" if int(path.split("/")[-1]) in self.closed else "New"
            return httpx.Response(200, json={"fields": {"System.State": state}})
        if "/workitems/" in path:
            text = self.tickets[int(path.split("/")[-1])]
            return httpx.Response(
                200,
                json={
                    "fields": {"System.Title": "Demande", "System.Description": text}
                },
            )
        if path.endswith("/build/definitions"):
            return httpx.Response(200, json={"value": [{"id": 7}]})
        if path.endswith("/pipelines/7/runs"):
            run = self.launch(json.loads(request.content))
            if self.lose_launch_answer:
                self.lose_launch_answer = False
                raise httpx.ReadTimeout("lost")
            return httpx.Response(200, json={"id": run["id"]})
        if path.endswith("/build/builds"):
            number = request.url.params["buildNumber"]
            found = [
                {"id": r["id"]} for r in self.runs.values() if r["number"] == number
            ]
            return httpx.Response(200, json={"value": found})
        if path.endswith("/artifacts"):
            run = self.runs[int(path.split("/")[-2])]
            if self.archive(run) is None:
                return httpx.Response(404)
            url = f"https://artprodsu6weu.artifacts.visualstudio.com/{run['id']}"
            return httpx.Response(200, json={"resource": {"downloadUrl": url}})
        if request.url.host.endswith("visualstudio.com"):
            return httpx.Response(200, content=self.archive(self.runs[int(path[1:])]))
        if path.endswith("/timeline"):
            records = [
                {"type": "Stage", "state": "pending"},
                {"type": "Checkpoint.Authorization", "state": "inProgress"},
            ]
            return httpx.Response(200, json={"records": records})
        status = "completed" if self.finished else "inProgress"
        return httpx.Response(200, json={"status": status})


async def analyzer(number, text):
    team = next((name for name in ("Achats", "Finance") if name in text), None)
    region = "Italy North" if "Italy North" in text else None
    request = Request(
        ticket_id=number, application="Inventaire", team=team, region=region
    )
    return "DeepSeek", await process(request)


class Agent:
    def __init__(self, azure, path, clock):
        self.store = Store(path)
        self.client = httpx.AsyncClient(
            base_url=ROOT, transport=httpx.MockTransport(azure)
        )
        self.listener = Listener(self.client, store=self.store)

        async def notify(number, message):
            await publish_clarification(self.listener, number, message, "déploiement")

        async def online(url, instance):
            return True

        self.dispatcher = Dispatcher(
            self.client, self.store, notify, clock=clock, online=online
        )

    async def cycle(self, analyzer=analyzer):
        await analyze_changes(
            self.listener,
            await self.listener.poll(),
            analyzer=analyzer,
            write_comments=True,
            dispatcher=self.dispatcher,
        )
        await self.dispatcher.tick()


def play(azure, tmp_path, cycles=4, step=30, restart=False):
    now = [1000.0]

    async def scenario():
        agent = Agent(azure, tmp_path / "db", lambda: now[0])
        for _ in range(cycles):
            await agent.cycle()
            now[0] += step
            if restart:
                agent = Agent(azure, tmp_path / "db", lambda: now[0])
        return agent.store.deployment(42)

    return asyncio.run(scenario())


def texts(azure, number=42):
    return [comment["text"] for comment in azure.comments.get(number, [])]


@pytest.mark.parametrize("restart", [False, True])
def test_complete_ticket_receives_its_address_once(tmp_path, restart):
    azure = Azure()
    row = play(azure, tmp_path, cycles=6, restart=restart)
    assert row["status"] == "DELIVERED" and len(azure.runs) == 1
    delivered = [t for t in texts(azure) if "FRONT_URL" in t]
    assert len(delivered) == 1
    assert (
        "<br>FRONT_URL=http://203.0.113.10<br>API_URL=http://203.0.113.10<br>"
        in delivered[0]
    )


def test_incomplete_ticket_waits_then_resumes(tmp_path):
    azure = Azure()
    azure.tickets[42] = "Déployer Inventaire pour l'équipe Achats"
    assert play(azure, tmp_path) is None
    assert not azure.runs and len(texts(azure)) == 1 and "région" in texts(azure)[0]
    azure.comments[42].append(
        {"id": 9, "createdBy": {"id": "human"}, "text": "Italy North"}
    )
    assert play(azure, tmp_path)["status"] == "DELIVERED"
    assert len(azure.runs) == 1


def test_lost_answer_does_not_start_a_second_run(tmp_path):
    azure = Azure()
    azure.lose_launch_answer = True
    assert play(azure, tmp_path)["status"] == "DELIVERED"
    assert len(azure.runs) == 1


def test_address_is_published_after_a_boards_failure(tmp_path):
    azure = Azure()
    azure.fail_comment = 2
    play(azure, tmp_path, cycles=8)
    assert len([t for t in texts(azure) if "FRONT_URL" in t]) == 1


@pytest.mark.parametrize("first", ["ANSIBLE_FAILED", "none"])
def test_technical_failure_is_retried(tmp_path, first):
    azure = Azure([first, "ok"])
    row = play(azure, tmp_path, cycles=6)
    assert row["status"] == "DELIVERED"
    assert [run["number"] for run in azure.runs.values()] == ["42-1", "42-2"]


def test_retries_are_limited(tmp_path):
    azure = Azure(["ANSIBLE_FAILED"])
    assert play(azure, tmp_path, cycles=12)["status"] == "FAILED"
    assert len(azure.runs) == 3 and "a échoué" in texts(azure)[-1]


def test_no_late_retry(tmp_path):
    azure = Azure(["ANSIBLE_FAILED"])
    assert play(azure, tmp_path, cycles=4, step=24 * 60)["status"] == "FAILED"
    assert len(azure.runs) == 1


def test_refused_plan_is_not_retried(tmp_path):
    azure = Azure(["POLICY_DENIED"])
    assert play(azure, tmp_path, cycles=6)["status"] == "FAILED"
    assert len(azure.runs) == 1


def test_full_capacity_waits(tmp_path):
    azure = Azure(["QUOTA_EXCEEDED", "QUOTA_EXCEEDED", "ok"])
    assert play(azure, tmp_path, cycles=30)["status"] == "DELIVERED"
    assert len(azure.runs) == 3
    assert len([t for t in texts(azure) if "numéro 1 dans la file" in t]) == 1


def test_thanks_on_a_delivered_ticket_changes_nothing(tmp_path):
    azure = Azure()
    play(azure, tmp_path)
    count = len(texts(azure))
    azure.comments[42].append(
        {"id": 50, "createdBy": {"id": "human"}, "text": "Super, plutôt pour les RH ?"}
    )
    play(azure, tmp_path)
    assert len(azure.runs) == 1 and len(texts(azure)) == count + 1


def test_ai_failure_never_deploys_and_is_retried(tmp_path):
    azure = Azure()
    broken = [True]

    async def unstable(number, text):
        source, state = await analyzer(number, text)
        return ("Fallback (HTTP 500)", state) if broken[0] else (source, state)

    async def scenario():
        agent = Agent(azure, tmp_path / "db", lambda: 1000.0)
        for _ in range(5):
            await agent.cycle(unstable)
        assert not azure.runs and len(texts(azure)) == 1
        broken[0] = False
        for _ in range(3):
            await agent.cycle(unstable)

    asyncio.run(scenario())
    assert len(azure.runs) == 1


def test_result_is_checked():
    def archive(**values):
        result = {
            "deploymentId": "42-1",
            "status": "succeeded",
            "frontUrl": "http://203.0.113.10",
            "apiUrl": "http://203.0.113.10",
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as file:
            file.writestr("x/deployment-result.json", json.dumps(result | values))
        return buffer.getvalue()

    assert read_result(archive(), "42-1")["status"] == "succeeded"
    for bad in ({"deploymentId": "41-1"}, {"frontUrl": "http://evil.example/<script>"}):
        with pytest.raises(ValueError):
            read_result(archive(**bad), "42-1")


def test_gate_is_the_second_barrier():
    with pytest.raises(Refused):
        check_duplicate([{"id": 101}, {"id": 102}], 102)


def test_blocked_run_raises_one_alert(tmp_path, capsys):
    azure = Azure()
    azure.finished = False
    assert play(azure, tmp_path, cycles=30, step=60)["status"] == "RUNNING"
    assert capsys.readouterr().out.count("ALERTE") == 1
    assert len([t for t in texts(azure) if "plus de temps" in t]) == 1
    azure.finished = True
    assert play(azure, tmp_path)["status"] == "DELIVERED"
    assert len(azure.runs) == 1


def test_only_one_ticket_is_read(tmp_path):
    azure = Azure()
    azure.tickets[43] = "Autre demande"

    async def scenario():
        async with httpx.AsyncClient(
            base_url=ROOT, transport=httpx.MockTransport(azure)
        ) as client:
            store = Store(tmp_path / "db")
            listener = Listener(client, store=store, only=42)
            for _ in range(2):
                assert {event.ticket_id for event in await listener.poll()} == {42}

    asyncio.run(scenario())


COMPLETE = "Déployer Inventaire en Italy North pour l'équipe Achats"


def test_second_ticket_is_handled_during_the_first(tmp_path):
    azure = Azure()
    azure.finished = False

    async def scenario():
        agent = Agent(azure, tmp_path / "db", lambda: 1000.0)
        await agent.cycle()
        azure.tickets[43] = COMPLETE
        azure.tickets[44] = "Déployer Inventaire pour l'équipe Achats"
        await agent.cycle()
        # The second one starts and the incomplete one gets its question at once.
        assert [run["number"] for run in azure.runs.values()] == ["42-1", "43-1"]
        assert "1 autre demande en cours" in texts(azure, 43)[0]
        assert "environ 14 minutes" in texts(azure, 43)[0]
        assert "région" in texts(azure, 44)[0]
        azure.finished = True
        await agent.cycle()
        assert all("FRONT_URL" in texts(azure, n)[-1] for n in (42, 43))

    asyncio.run(scenario())


def test_full_platform_serves_in_order_of_arrival(tmp_path):
    azure = Azure()
    azure.capacity = 2
    now = [1000.0]

    async def scenario():
        agent = Agent(azure, tmp_path / "db", lambda: now[0])

        async def cycles(count):
            for _ in range(count):
                await agent.cycle()
                now[0] += 30

        # 45 has a smaller number than 46 but arrives later: the arrival decides.
        azure.tickets = {42: COMPLETE, 43: COMPLETE}
        await cycles(3)
        azure.tickets[46] = COMPLETE
        await cycles(3)
        azure.tickets[45] = COMPLETE
        await cycles(3)
        assert "numéro 1 dans la file" in texts(azure, 46)[-1]
        assert "numéro 2 dans la file" in texts(azure, 45)[-1]
        assert not any(run["number"].startswith("45") for run in azure.runs.values())
        azure.capacity = 1  # somebody freed one place
        await cycles(30)
        assert "FRONT_URL" in texts(azure, 46)[-1]
        assert "FRONT_URL" not in texts(azure, 45)[-1]
        azure.capacity = 1
        await cycles(30)
        assert "FRONT_URL" in texts(azure, 45)[-1]

    asyncio.run(scenario())


def test_waiting_does_not_consume_the_technical_retries(tmp_path):
    azure = Azure(["QUOTA_EXCEEDED"] * 4 + ["ANSIBLE_FAILED", "ok"])
    assert play(azure, tmp_path, cycles=60)["status"] == "DELIVERED"
    assert len(azure.runs) == 6


def test_simultaneous_tickets_start_in_number_order(tmp_path):
    azure = Azure()
    azure.tickets = {43: COMPLETE, 42: COMPLETE}
    now = [1000.0]

    async def slow_first(number, text):
        await asyncio.sleep(0.02 if number == 42 else 0)
        now[0] += 1
        return await analyzer(number, text)

    async def scenario():
        agent = Agent(azure, tmp_path / "db", lambda: now[0])
        await agent.cycle(slow_first)
        assert [run["number"] for run in azure.runs.values()] == ["42-1", "43-1"]
        assert "1 autre demande" in texts(azure, 43)[0]
        assert "autre demande" not in texts(azure, 42)[0]

    asyncio.run(scenario())


def test_queue_suggests_the_team_instance_and_accepts_a_closed_task(tmp_path):
    azure = Azure()
    azure.capacity = 1
    azure.tickets = {42: COMPLETE}
    now = [1000.0]

    async def scenario():
        agent = Agent(azure, tmp_path / "db", lambda: now[0])

        async def cycles(count):
            for _ in range(count):
                await agent.cycle()
                now[0] += 30

        await cycles(3)
        azure.tickets[43] = COMPLETE.replace("Achats", "Finance")
        await cycles(3)
        azure.tickets[44] = COMPLETE
        await cycles(3)
        # Only the same team is told about the instance that is already online.
        assert "http://" not in texts(azure, 43)[-1]
        assert "http://203.0.113.10" in texts(azure, 44)[-1]
        assert "numéro 2" in texts(azure, 44)[-1]

        # The first of the line closes its Task: the second one moves up.
        azure.closed.add(43)
        await cycles(3)
        assert agent.store.deployment(43)["status"] == "CANCELLED"
        assert "numéro 1" in texts(azure, 44)[-1]
        azure.capacity = 1
        await cycles(30)
        assert "FRONT_URL" in texts(azure, 44)[-1]
        assert "FRONT_URL" not in "".join(texts(azure, 43))

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("cost", "shown"), [(61.5, "environ 61,50 € par mois"), ("free", None), (-3, None)]
)
def test_cost_is_shown_only_when_valid(tmp_path, cost, shown):
    azure = Azure()
    azure.cost = cost
    assert play(azure, tmp_path)["status"] == "DELIVERED"
    message = texts(azure)[-1]
    assert "API_URL=http://203.0.113.10<br>" in message
    assert (shown in message) if shown else ("Coût" not in message)


def test_supervision_follows_open_tasks(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    azure = Azure()
    azure.cost = 61.5
    play(azure, tmp_path)
    source = Path(__file__).resolve().parents[2] / "monitoring" / "exporter.py"
    spec = importlib.util.spec_from_file_location("exporter", source)
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    exporter.DATABASE = str(tmp_path / "db")
    assert [t["labels"]["check"] for t in exporter.targets()] == ["front", "api"]
    assert exporter.targets()[1]["targets"] == ["http://203.0.113.10/health"]
    text = exporter.metrics()
    assert 'hackshield_tickets{state="DELIVERED",label="Livrés"} 1' in text
    assert 'instance_id="inv-t42",team="achats"} 61.5' in text
    store = Store(tmp_path / "db")
    store.save_open_tasks([])
    store.close()
    assert exporter.targets() == []
