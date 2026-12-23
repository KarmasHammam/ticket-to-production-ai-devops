"""Start the Deploy pipeline once per request, follow it and report its answer.

Two barriers prevent a double deployment: an intent is stored and the run history is
searched before each launch, then the gate of the pipeline refuses an older twin.

Several requests advance together. When Azure is full they form a line: first come,
first served. A newer request never overtakes an older one.
"""

import io
import json
import math
import re
import statistics
import time
import zipfile
from collections.abc import Awaitable, Callable

import httpx

from .storage import Store

API = "https://dev.azure.com/my-organization/my-project/_apis/"
PIPELINE = "Deploy"
BRANCH = "refs/heads/main"
MAX_ATTEMPTS = 3
RETRY_WINDOW = 23 * 60  # seconds: a later start could exceed the 45 minutes
CAPACITY_DELAY = 5 * 60
BLOCKED_AFTER = 12 * 60  # about twice a normal deployment
USUAL_DURATION = 7 * 60  # used until real deployments have been measured
REOPENED = {"FAILED", "CANCELLED"}  # a new analysis may start again from here
# Nothing to gain from another try: the request or the rules must change first.
FINAL_ERRORS = {
    "INVALID_PARAMS",
    "RESERVATION_MISMATCH",
    "DUPLICATE_RUN",
    "ARTIFACT_INTEGRITY",
    "POLICY_DENIED",
}
URL = re.compile(r"http://([0-9]{1,3}\.){3}[0-9]{1,3}")

Notify = Callable[[int, str], Awaitable[None]]


def read_result(content: bytes, deployment_id: str) -> dict:
    """Accept only the expected answer. Anything else is an unknown result."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        name = next(
            n for n in archive.namelist() if n.endswith("deployment-result.json")
        )
        if archive.getinfo(name).file_size > 100_000:
            raise ValueError("Result too large")
        result = json.loads(archive.read(name))
    if result["deploymentId"] != deployment_id:
        raise ValueError("Result of another deployment")
    if result["status"] == "succeeded" and not (
        URL.fullmatch(result["frontUrl"]) and URL.fullmatch(result["apiUrl"])
    ):
        raise ValueError("Invalid address")
    if result["status"] != "succeeded" and not result["error"]["code"].isascii():
        raise ValueError("Invalid error code")
    return result


def monthly_cost(result: dict) -> float | None:
    """The price is optional. An absent or absurd value is simply not shown."""
    cost = result.get("cost")
    value = cost.get("monthly") if isinstance(cost, dict) else None
    valid = isinstance(value, int | float) and not isinstance(value, bool)
    return float(value) if valid and 0 < value < 10_000 else None


async def is_online(url: str, instance: str) -> bool:
    """Check that the address still serves this instance. No token is sent there."""
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            answer = await client.get(f"{url}/config.js")
        return answer.status_code == 200 and f'"{instance} ' in answer.text
    except httpx.HTTPError:
        return False


class Dispatcher:
    def __init__(
        self,
        client: httpx.AsyncClient,
        store: Store,
        notify: Notify,
        clock=time.time,
        online=is_online,
    ):
        self.client = client
        self.store = store
        self.notify = notify
        self.clock = clock
        self.online = online
        self.definition: int | None = None
        self.warned: set[int] = set()
        self.arrival: float | None = None

    def request(self, number: int, parameters: dict[str, str]):
        """Store the intent. A delivered or running request is never started again."""
        known = self.store.deployment(number)
        if known and known["status"] not in REOPENED:
            print(f"  → Ticket {number} · déjà pris en charge ({known['status']})")
            return
        now = self.clock()
        # After a final failure, a corrected ticket gets a new number.
        attempt = known["attempt"] + 1 if known else 1
        full = any(r["status"] == "WAITING" for r in self.store.active_deployments())
        # Tickets read together share one arrival time: the smaller number goes first,
        # not the one the AI happened to answer first.
        self.store.save_place(number, self.arrival or now, attempt - 1)
        status = "WAITING" if full else "INTENT"
        self._save(number, attempt, status, None, parameters, now, now)

    def _ahead(self, number: int, *statuses: str) -> int:
        """Count the requests that arrived earlier and are still in these states."""
        rows = self.store.active_deployments()
        place = next(i for i, row in enumerate(rows) if row["ticket_id"] == number)
        return sum(row["status"] in statuses for row in rows[:place])

    def _minutes(self, deployments: int) -> int:
        usual = statistics.median(self.store.last_durations() or [USUAL_DURATION])
        return max(1, math.ceil(deployments * usual / 60))

    async def _left_the_line(self, number: int) -> bool:
        """The author gives the place back by closing the Task."""
        answer = await self._get(f"wit/workitems/{number}", fields="System.State")
        return answer["fields"]["System.State"] in {"Closed", "Removed", "Done"}

    async def _announce_wait(self, row: dict):
        number = row["ticket_id"]
        place = self._ahead(number, "WAITING") + 1
        message = (
            "Votre demande est complète, mais toutes les places autorisées sont "
            f"occupées. Vous êtes numéro {place} dans la file d'attente. Le déploiement "
            "démarrera automatiquement dès qu'une place se libère."
        )
        team = row["parameters"]["teamSlug"]
        for other, url in self.store.delivered():
            if other["teamSlug"] == team and await self.online(
                url, other["instanceId"]
            ):
                message += (
                    f"\n\nL'équipe {team} dispose déjà d'une instance en ligne : {url}\n"
                    "Si elle vous suffit, fermez cette Task : votre place sera rendue."
                )
                break
        await self.notify(number, message)

    def _save(self, number, attempt, status, run_id, parameters, first_at, next_at):
        parameters = parameters | {"deploymentId": f"{number}-{attempt}"}
        self.store.save_deployment(
            {
                "ticket_id": number,
                "attempt": attempt,
                "status": status,
                "run_id": run_id,
                "parameters": parameters,
                "first_at": first_at,
                "next_at": next_at,
            }
        )

    def _update(self, row: dict, **changes):
        self.store.save_deployment(row | changes)

    async def tick(self):
        """Advance every deployment by one step. A failed call is tried next cycle."""
        rows = self.store.active_deployments()
        running = any(row["status"] == "RUNNING" for row in rows)
        first = next((r["ticket_id"] for r in rows if r["status"] == "WAITING"), None)
        for row in rows:
            try:
                if row["status"] == "RUNNING":
                    await self._follow(row)
                elif row["status"] == "INTENT":
                    if row["next_at"] <= self.clock():
                        await self._start(row)
                else:
                    if await self._left_the_line(row["ticket_id"]):
                        self._update(row, status="CANCELLED")
                        print(
                            f"  → Ticket {row['ticket_id']} · fermé, retiré de la file"
                        )
                        if row["ticket_id"] == first:
                            first = None  # the next ticket moves up at the next cycle
                        continue
                    await self._announce_wait(row)
                    # Only the head of the line asks Azure again, and never during a run.
                    due = row["next_at"] <= self.clock()
                    if row["ticket_id"] == first and not running and due:
                        await self._start(row)
            except (httpx.HTTPError, ValueError, KeyError) as error:
                # One blocked request must not stop the others.
                response = getattr(error, "response", None)
                detail = f"HTTP {response.status_code}" if response is not None else ""
                print(
                    f"  → Ticket {row['ticket_id']} · nouvel essai au prochain cycle "
                    f"({type(error).__name__} {detail})",
                    flush=True,
                )

    async def _get(self, path: str, **params) -> dict:
        response = await self.client.get(
            API + path, params={"api-version": "7.1", **params}
        )
        return response.raise_for_status().json()

    async def _definition(self) -> int:
        if self.definition is None:
            found = (await self._get("build/definitions", name=PIPELINE))["value"]
            if len(found) != 1:
                raise ValueError("Deploy pipeline not found")
            self.definition = int(found[0]["id"])
        return self.definition

    async def _start(self, row: dict):
        number, parameters = row["ticket_id"], row["parameters"]
        definition = await self._definition()
        # A previous launch may have succeeded just before a crash or a timeout.
        runs = (
            await self._get(
                "build/builds",
                definitions=definition,
                buildNumber=parameters["deploymentId"],
            )
        )["value"]
        if runs:
            run_id = min(int(run["id"]) for run in runs)
        else:
            response = await self.client.post(
                API + f"pipelines/{definition}/runs?api-version=7.1",
                json={
                    "resources": {"repositories": {"self": {"refName": BRANCH}}},
                    "templateParameters": parameters,
                },
            )
            run_id = int(response.raise_for_status().json()["id"])
        # While a run is active, next_at holds its start time.
        self._update(row, status="RUNNING", run_id=run_id, next_at=self.clock())
        print(
            f"  → Ticket {number} · run {parameters['deploymentId']} lancé", flush=True
        )
        if row["status"] == "WAITING" or row["attempt"] > row["spent"] + 1:
            return  # already informed, the next message is the result
        ahead = self._ahead(number, "INTENT", "RUNNING")
        others = (
            f"{ahead} autre{'s' if ahead > 1 else ''} demande"
            f"{'s' if ahead > 1 else ''} en cours avant la vôtre. "
            if ahead
            else ""
        )
        await self.notify(
            number,
            f"Demande complète. {others}Le déploiement est lancé, l'adresse sera "
            f"publiée ici dans environ {self._minutes(ahead + 1)} minutes.",
        )

    async def _follow(self, row: dict):
        run = await self._get(f"build/builds/{row['run_id']}")
        number = row["ticket_id"]
        if run["status"] != "completed":
            # Runs share one agent: each one takes longer when several advance together.
            share = max(1, self._ahead(number, "RUNNING") + 1)
            if self.clock() - row["next_at"] > BLOCKED_AFTER * share:
                await self._warn(row)
            return
        try:
            result = await self._result(row)
        except httpx.HTTPStatusError as error:
            if error.response.status_code != 404:
                raise
            result = {"status": "failed", "error": {"code": "UNKNOWN"}}
        except (ValueError, KeyError, TypeError, StopIteration, zipfile.BadZipFile):
            result = {"status": "failed", "error": {"code": "UNKNOWN"}}

        if result["status"] == "succeeded":
            cost = monthly_cost(result)
            price = (
                f"\n\nCoût estimé : environ {cost:.2f} € par mois si l'instance reste en "
                "ligne (prix publics Azure, hors trafic réseau).".replace(".", ",", 1)
                if cost
                else ""
            )
            await self.notify(
                number,
                f"Application déployée et vérifiée.\n\nFRONT_URL={result['frontUrl']}\n"
                f"API_URL={result['apiUrl']}{price}",
            )
            if cost:
                self.store.save_cost(number, cost)
            self.store.save_address(number, result["frontUrl"])
            self._update(row, status="DELIVERED")
            self.store.save_duration(self.clock() - row["next_at"])
            print(f"  → Ticket {number} · LIVRÉ", flush=True)
            return
        await self._failed(row, str(result["error"]["code"]))

    async def _warn(self, row: dict):
        """A person must be told when a run waits. The agent never grants itself rights."""
        if row["run_id"] in self.warned:
            return
        records = (await self._get(f"build/builds/{row['run_id']}/timeline"))["records"]
        waiting = {
            record["type"].removeprefix("Checkpoint.")
            for record in records
            if record["type"].startswith("Checkpoint.")
            and record["state"] != "completed"
        }
        reason = ", ".join(sorted(waiting)) or "cause inconnue"
        print(
            f"  → ALERTE · ticket {row['ticket_id']} · run "
            f"{row['parameters']['deploymentId']} trop long ou bloqué ({reason})",
            flush=True,
        )
        await self.notify(
            row["ticket_id"],
            "Le déploiement prend plus de temps que prévu. Il reste suivi et l'adresse "
            "sera publiée ici dès qu'elle sera disponible.",
        )
        self.warned.add(row["run_id"])

    async def _result(self, row: dict) -> dict:
        artifact = await self._get(
            f"build/builds/{row['run_id']}/artifacts", artifactName="deployment-result"
        )
        address = httpx.URL(artifact["resource"]["downloadUrl"])
        # The token is only sent to Azure DevOps.
        if address.scheme != "https" or not (
            address.host == "dev.azure.com"
            or address.host.endswith(".visualstudio.com")
        ):
            raise ValueError("Unexpected download address")
        response = await self.client.get(address, follow_redirects=True)
        return read_result(
            response.raise_for_status().content, row["parameters"]["deploymentId"]
        )

    async def _failed(self, row: dict, code: str):
        number, attempt, now = row["ticket_id"], row["attempt"], self.clock()
        print(f"  → Ticket {number} · échec {code} (essai {attempt})", flush=True)
        if code == "QUOTA_EXCEEDED" and attempt < 99:
            # The pipeline reads the real capacity, so it is simply asked again later.
            self.store.save_place(number, row["arrived"], attempt)
            self._save(
                number,
                attempt + 1,
                "WAITING",
                None,
                row["parameters"],
                now,
                now + CAPACITY_DELAY,
            )
            return
        if (
            code not in FINAL_ERRORS
            and attempt - row["spent"] < MAX_ATTEMPTS
            and now - row["first_at"] < RETRY_WINDOW
        ):
            self._save(
                number,
                attempt + 1,
                "INTENT",
                None,
                row["parameters"],
                row["first_at"],
                now,
            )
            return
        await self.notify(
            number,
            f"Le déploiement {row['parameters']['deploymentId']} a échoué "
            f"(code {code}). Aucune adresse n'est disponible. L'équipe technique doit "
            "intervenir.",
        )
        self._update(row, status="FAILED")
