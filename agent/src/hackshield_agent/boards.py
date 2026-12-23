"""Read Azure Boards tasks, ask for missing details and hand complete requests to Deploy.

Comments need --write-comments and deployments need --deploy: the default is read only.
"""

import argparse
import asyncio
import os
import re
from dataclasses import dataclass
from functools import partial
from html import unescape
from pathlib import Path
from time import monotonic, strftime

import httpx

from .deepseek import analyze
from .dispatch import REOPENED, Dispatcher
from .resilience import CircuitBreaker
from .storage import Store, digest

ROOT = "https://dev.azure.com/my-organization/my-project/_apis/wit/"
PAT_FILE = Path(__file__).resolve().parents[4] / "runtime" / "azure-devops.env"
QUERY = """SELECT [System.Id] FROM WorkItems
WHERE [System.TeamProject] = @project AND [System.WorkItemType] = 'Task'
AND [System.State] NOT IN ('Closed', 'Removed', 'Done')
ORDER BY [System.ChangedDate] DESC"""


def load_pat() -> str:
    """Read only the expected setting. Never execute the file or print its contents."""
    if "AZURE_DEVOPS_PAT" in os.environ:
        return os.environ["AZURE_DEVOPS_PAT"].strip()
    name, _, value = PAT_FILE.read_text(encoding="utf-8").strip().partition("=")
    return value.strip().strip("'\"") if name == "AZURE_DEVOPS_PAT" else ""


def plain(text: str) -> str:
    # Boards descriptions may contain HTML. Keep the result as untrusted data.
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", text)).split())


@dataclass(frozen=True)
class Event:
    ticket_id: int
    kind: str
    text: str


class Listener:
    def __init__(
        self,
        client: httpx.AsyncClient,
        agent_id: str = "",
        store: Store | None = None,
        only: int | None = None,
    ):
        self.client = client
        # A personal PAT can share the human author's identity. Only filter an
        # explicitly configured, dedicated service identity.
        self.agent_id = agent_id
        self.previous = {}
        self.ai_failures = {}
        self.store = store
        self.only = only

    async def comments(self, number: int) -> dict:
        params = {"api-version": "7.1-preview.4"}
        answers = {}
        while True:
            response = await self.client.get(
                f"workItems/{number}/comments", params=params
            )
            page = response.raise_for_status().json()
            for comment in page["comments"]:
                author = comment["createdBy"]["id"]
                text = plain(comment["text"])
                if (
                    "[HackShield AI " in text
                    or author == self.agent_id
                    or not text
                    or text.lower().strip(" .!")
                    in {"merci", "merci beaucoup", "thanks"}
                ):
                    continue
                answers[int(comment["id"])] = text
            # Use the token with the fixed project URL, never follow an arbitrary link.
            token = page.get("continuationToken")
            if not token:
                return answers
            if token == params.get("continuationToken"):
                raise ValueError("Repeated cursor")
            params["continuationToken"] = token

    async def has_comment(self, number: int, marker: str) -> bool:
        response = await self.client.get(
            f"workItems/{number}/comments",
            params={"api-version": "7.1-preview.4", "$top": 200, "order": "desc"},
        )
        comments = response.raise_for_status().json()["comments"]
        return any(f"{marker}]" in comment["text"] for comment in comments)

    async def poll(self) -> list[Event]:
        # WIQL uses POST for read-only queries. No work item is modified.
        response = await self.client.post("wiql?api-version=7.1", json={"query": QUERY})
        ids = [
            int(item["id"]) for item in response.raise_for_status().json()["workItems"]
        ]
        if self.only is not None:
            ids = [number for number in ids if number == self.only]
        events = []
        current = {}
        for number in ids:
            response = await self.client.get(
                f"workitems/{number}?api-version=7.1&fields=System.Title,System.Description,System.Tags"
            )
            fields = response.raise_for_status().json()["fields"]
            tags = fields.get("System.Tags", "").lower().split(";")
            if "interne" in {tag.strip() for tag in tags}:
                continue  # team work, not a deployment request
            body = (
                fields["System.Title"]
                + "\n"
                + plain(fields.get("System.Description", ""))
            )
            answers = await self.comments(number)
            old = self.previous.get(number)
            if old is None or old[0] != body:
                events.append(
                    Event(number, "DÉTECTÉ" if old is None else "MODIFIÉ", body)
                )
            for key, text in sorted(answers.items()):
                if old is None or old[1].get(key) != text:
                    events.append(Event(number, "COMMENTAIRE", text))
            # A deleted answer must also invalidate the previous interpretation.
            if old and old[1].keys() - answers.keys():
                events.append(Event(number, "COMMENTAIRE SUPPRIMÉ", ""))
            current[number] = (body, answers)
            if self.store and self.store.changed(number, digest((body, answers))):
                if not any(event.ticket_id == number for event in events):
                    events.append(Event(number, "REPRISE", body))
            elif self.store:
                events = [event for event in events if event.ticket_id != number]
        # Commit the snapshot only after every read succeeded.
        self.previous = current
        if self.store and self.only is None:
            self.store.save_open_tasks(ids)
        return events


async def publish_clarification(
    listener: Listener, number: int, message: str, kind: str = "clarification"
):
    """Record an intent before POST. After an uncertain answer, read Boards first."""
    if not listener.store:
        raise ValueError("A persistent store is required for posting")
    marker = digest(message)[:16]
    known = listener.store.comment_state(number, marker)
    if known == "POSTED":
        return
    if known and await listener.has_comment(number, marker):
        listener.store.mark_comment(number, marker, "POSTED")
        return
    listener.store.mark_comment(number, marker, "UNCERTAIN")
    # Boards displays HTML. Messages are written by code, never by the model.
    text = f"{message}\n\n[HackShield AI {kind} {marker}]".replace("\n", "<br>")
    response = await listener.client.post(
        f"workItems/{number}/comments?api-version=7.1-preview.4",
        json={"text": text},
    )
    response.raise_for_status()
    listener.store.mark_comment(number, marker, "POSTED")


AI_UNAVAILABLE = (
    "L'analyse automatique est momentanément indisponible. Votre demande est conservée "
    "et sera reprise automatiquement, sans action de votre part."
)


async def analyze_changes(
    listener: Listener,
    events: list[Event],
    *,
    analyzer=analyze,
    write_comments=False,
    dispatcher: Dispatcher | None = None,
):
    """Combine simultaneous changes into a single extraction per task."""
    limit = asyncio.Semaphore(2)
    if dispatcher:
        dispatcher.arrival = dispatcher.clock()

    async def handle(number: int):
        body, answers = listener.previous[number]
        fingerprint = digest((body, answers))
        known = listener.store.deployment(number) if listener.store else None
        if dispatcher and known and known["status"] not in REOPENED:
            # A thank-you on a delivered ticket must not start a new conversation.
            listener.store.save(number, fingerprint, known["status"], {})
            return
        # Include prior human answers when a new comment supplies a missing field.
        context = [body] + [
            f"Commentaire : {answer}" for _, answer in sorted(answers.items())
        ]
        async with limit:
            print(f"  → Ticket {number} · analyse", flush=True)
            source, state = await analyzer(number, "\n".join(context))
            # Only log deterministic messages and identifiers, never the ticket.
            print(
                f"  → Ticket {number} · {source} · {state.status} · {state.message}",
                flush=True,
            )
            if source.startswith("Fallback"):
                # Without the AI nothing is deployed. The next cycle tries again.
                failures = listener.ai_failures.get(number, 0) + 1
                listener.ai_failures[number] = failures
                listener.previous.pop(number)
                if write_comments and failures == 4:
                    await publish_clarification(
                        listener, number, AI_UNAVAILABLE, "information"
                    )
                return
            listener.ai_failures.pop(number, None)
            if write_comments and state.status in {"WAITING_FOR_INFO", "REJECTED"}:
                await publish_clarification(listener, number, state.message)
            if state.parameters and dispatcher:
                dispatcher.request(number, state.parameters)
            elif state.parameters:
                print(f"  → Ticket {number} · déploiement désactivé", flush=True)
            if listener.store:
                listener.store.save(
                    number, fingerprint, state.status, state.request.model_dump()
                )

    numbers = dict.fromkeys(e.ticket_id for e in events)
    await asyncio.gather(*(handle(number) for number in numbers))


async def main(
    watch: bool,
    *,
    use_ai: bool = True,
    write_comments=False,
    deploy=False,
    only: int | None = None,
) -> int:
    try:
        pat = load_pat()
    except (OSError, UnicodeError):
        pat = ""
    if not pat:
        print("Configuration Azure DevOps absente.")
        return 1
    store = Store()
    async with httpx.AsyncClient(
        base_url=ROOT,
        auth=("", pat),
        trust_env=False,
        headers={"Accept": "application/json", "X-TFS-FedAuthRedirect": "Suppress"},
        timeout=15,
    ) as client:
        listener = Listener(client, os.getenv("AZURE_AGENT_ID", ""), store, only)
        print(
            "Azure Boards · my-project · Task ouvertes · "
            + ("commentaires activés" if write_comments else "lecture seule")
            + (" · déploiements activés" if deploy else "")
            + (f" · ticket {only} uniquement" if only else ""),
            flush=True,
        )

        async def notify(number: int, message: str):
            if write_comments:
                await publish_clarification(listener, number, message, "déploiement")

        dispatcher = Dispatcher(client, store, notify) if deploy else None
        # One breaker for the whole service: an outage is not hammered by every ticket.
        breaker = CircuitBreaker()
        analyzer = partial(analyze, breaker=breaker)
        failures = 0
        next_sign = 0.0
        while True:
            try:
                events = await listener.poll()
                for event in events:
                    # Keep ticket contents out of the terminal and service logs.
                    print(f"  → Ticket {event.ticket_id} · {event.kind}")
                # Stay silent when nothing changes, with one sign of life per 10 minutes.
                if events or not watch or monotonic() >= next_sign:
                    next_sign = monotonic() + 600
                    print(
                        f"{strftime('%H:%M:%S')} · {len(listener.previous)} tâche(s) · "
                        f"{len(events)} événement(s) · modèle {breaker.state}, "
                        f"{breaker.calls} appel(s), {breaker.tokens} tokens",
                        flush=True,
                    )
                if use_ai:
                    await analyze_changes(
                        listener,
                        events,
                        analyzer=analyzer,
                        write_comments=write_comments,
                        dispatcher=dispatcher,
                    )
                if dispatcher:
                    await dispatcher.tick()
                failures = 0
            except httpx.HTTPStatusError as exc:
                print(f"Azure Boards · HTTP {exc.response.status_code}")
                if exc.response.status_code not in {429, 500, 502, 503, 504}:
                    return 1
                failures += 1
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                print("Lecture interrompue · vérifier le réseau ou la réponse Azure.")
                failures += 1
            if failures and (not watch or failures >= 3):
                return 1
            if not watch:
                return 0
            await asyncio.sleep(30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--watch", action="store_true", help="Relire toutes les 30 secondes"
    )
    parser.add_argument(
        "--no-ai", action="store_true", help="Observer sans appel à Azure Foundry"
    )
    parser.add_argument(
        "--write-comments",
        action="store_true",
        help="Publier les demandes de précision",
    )
    parser.add_argument(
        "--deploy", action="store_true", help="Lancer le pipeline Deploy"
    )
    parser.add_argument("--only", type=int, help="Traiter uniquement ce ticket")
    args = parser.parse_args()
    if args.deploy and not args.write_comments:
        parser.error("--deploy demande --write-comments, sinon personne n'est informé")
    try:
        raise SystemExit(
            asyncio.run(
                main(
                    args.watch,
                    use_ai=not args.no_ai,
                    write_comments=args.write_comments,
                    deploy=args.deploy,
                    only=args.only,
                )
            )
        )
    except KeyboardInterrupt:
        print("Surveillance arrêtée.")
