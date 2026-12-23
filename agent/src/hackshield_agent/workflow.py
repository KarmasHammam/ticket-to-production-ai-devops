"""Offline workflow for structured requests. No Azure credentials or network access."""

import re
import unicodedata
from collections.abc import Callable
from typing import Literal

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field


class Request(BaseModel):
    """Accept business fields only. The listener supplies the trusted Boards ID."""

    model_config = ConfigDict(strict=True, extra="forbid")
    ticket_id: int = Field(ge=1, le=999_999_999)
    application: str | None = None
    team: str | None = None
    region: str | None = None


class State(BaseModel):
    """Keep each ticket independent and leave parameters unset until validation passes."""

    request: Request
    status: Literal[
        "RECEIVED", "WAITING_FOR_INFO", "REJECTED", "READY", "SIMULATED"
    ] = "RECEIVED"
    message: str = ""
    parameters: dict[str, str] | None = None


LABELS = {"application": "application", "team": "équipe", "region": "région"}


# One application only, with the names people use for it on a ticket.
APPLICATION_NAMES = {"inventaire", "crud", "crudapp", "crup", "crupapp"}
FILLER_WORDS = {"l", "la", "le", "application", "appli", "app"}
REGION = "italynorth"
REGION_NAMES = {"italynorth", "northitaly", "italienord", "italiedunord"}
# A filled field that says nothing is a missing field.
PLACEHOLDERS = {
    "",
    "na",
    "nc",
    "tbd",
    "todo",
    "none",
    "null",
    "inconnu",
    "inconnue",
    "unknown",
    "a-definir",
    "a-preciser",
    "a-confirmer",
    "a-venir",
}


def slug(value: str | None) -> str:
    """Lower case, without accents, words joined by a hyphen."""
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[\s_'\u2019-]+", "-", text.strip()).strip("-")


def team_slug(value: str | None) -> str:
    return re.sub(r"^(l-)?(equipe|team|service)-", "", slug(value))


def known_application(name: str) -> bool:
    """Every word must be known: "crud-app" passes, "crud-app-rh" does not."""
    words = set(name.split("-"))
    return bool(words & APPLICATION_NAMES) and words <= APPLICATION_NAMES | FILLER_WORDS


async def validate(state: State) -> dict:
    """Decide with code only. Never infer an absent field from the allowed values."""
    request = state.request
    application = re.sub(
        r"^(l-)?(application|appli|app)-", "", slug(request.application)
    )
    team = team_slug(request.team)
    region = slug(request.region)
    missing, refused = [], []

    if application in PLACEHOLDERS:
        missing.append("application")
    elif not known_application(application):
        refused.append("seule l'application Inventaire (CRUD app) peut être déployée")

    if team in PLACEHOLDERS:
        missing.append("équipe")
    elif not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?", team):
        refused.append(
            "le nom de l'équipe doit contenir seulement des lettres et des chiffres"
        )

    if region in PLACEHOLDERS:
        missing.append("région")
    elif region.replace("-", "") not in REGION_NAMES:
        refused.append("la seule région autorisée est Italy North")

    message = ""
    if missing:
        message = "Merci de préciser les champs suivants : " + ", ".join(missing) + "."
    if refused:
        text = " ; ".join(refused)
        message = (message + " À corriger : " + text + ".").strip()
    if message:
        return {
            "status": "REJECTED" if refused else "WAITING_FOR_INFO",
            "message": message,
        }
    return {"status": "READY"}


async def simulate(state: State) -> dict:
    # Only model a first creation in an empty sandbox. No pipeline is queued.
    number = str(state.request.ticket_id)
    instance = f"inv-t{number}"
    return {
        "status": "SIMULATED",
        "message": "Demande complète, paramètres prêts.",
        "parameters": {
            "deploymentId": f"{number}-1",
            "requestId": number,
            "instanceId": instance,
            "teamSlug": team_slug(state.request.team),
            "region": REGION,
            "operation": "create",
            "channel": "approved",
            "reservedInstances": instance,
        },
    }


async def route(state: State) -> str:
    # Stop immediately on refusal or missing information.
    return "simulate" if state.status == "READY" else END


builder = StateGraph(State)
builder.add_node("validate", validate)
builder.add_node("simulate", simulate)
builder.add_edge(START, "validate")
builder.add_conditional_edges("validate", route)
builder.add_edge("simulate", END)
graph = builder.compile()


Trace = Callable[[str], None]


async def process(request: Request, *, trace: Trace | None = None) -> State:
    # Stream actual graph transitions instead of guessing which branch ran.
    state = State(request=request)
    async for snapshot in graph.astream(
        state,
        config={"configurable": {"thread_id": str(request.ticket_id)}},
        stream_mode="values",
    ):
        state = State.model_validate(snapshot)
        if trace:
            trace(f"LangGraph · ticket {request.ticket_id} → {state.status}")
    return state


async def clarify(previous: State, **fields: str) -> State:
    # Keep earlier answers and validate the merged request from scratch.
    if previous.status != "WAITING_FOR_INFO" or not fields.keys() <= LABELS.keys():
        raise ValueError("Invalid clarification")
    merged = previous.request.model_dump() | fields
    return await process(Request.model_validate(merged))
