#!/usr/bin/env python3
"""Shows the memory of the AI agent to Prometheus. Read only, local machine only.

/targets   addresses to supervise (Prometheus HTTP discovery)
/metrics   tickets, waiting queue, deployment time and cost
"""
import json
import os
import sqlite3
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATABASE = os.environ.get("HS_AGENT_DB", "/var/lib/hackshield-agent/boards.db")
RESILIENCE = os.environ.get("HS_RESILIENCE", "/var/lib/hackshield/trial/resilience.json")
STATES = {"RUNNING": "En cours", "WAITING": "En attente", "DELIVERED": "Livrés",
          "FAILED": "En échec", "CANCELLED": "Annulés"}


def read(query):
    connection = sqlite3.connect(f"file:{DATABASE}?mode=ro", uri=True, timeout=5)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def instances():
    """Delivered instances whose Task is still open."""
    rows = read("""SELECT d.parameters, a.url, c.monthly FROM deployments d
        JOIN addresses a USING (ticket_id) JOIN open_tasks USING (ticket_id)
        LEFT JOIN costs c USING (ticket_id) WHERE d.status='DELIVERED'""")
    return [(json.loads(parameters), url, monthly) for parameters, url, monthly in rows]


def targets():
    return [{"targets": [f"{url}/{page}"],
             "labels": {"instance_id": p["instanceId"], "team": p["teamSlug"], "check": check}}
            for p, url, _ in instances()
            for page, check in (("", "front"), ("health", "api"))]


def metrics():
    states = Counter(dict(read("SELECT status, count(*) FROM deployments GROUP BY status")))
    lines = ["# TYPE hackshield_tickets gauge"]
    states["RUNNING"] += states["INTENT"]
    lines += [f'hackshield_tickets{{state="{state}",label="{label}"}} {states[state]}'
              for state, label in STATES.items()]
    durations = [row[0] for row in read("SELECT seconds FROM durations ORDER BY rowid DESC LIMIT 20")]
    if durations:
        lines += ["# TYPE hackshield_delivery_seconds gauge",
                  f'hackshield_delivery_seconds{{value="last"}} {durations[0]:.0f}',
                  f'hackshield_delivery_seconds{{value="worst"}} {max(durations):.0f}']
    lines.append("# TYPE hackshield_cost_monthly_eur gauge")
    lines += [f'hackshield_cost_monthly_eur{{instance_id="{p["instanceId"]}",team="{p["teamSlug"]}"}} {cost}'
              for p, _, cost in instances() if cost]
    try:
        with open(RESILIENCE, encoding="utf-8") as file:
            report = json.load(file)
        lines.append("# TYPE hackshield_recovery_seconds gauge")
        lines += [f'hackshield_recovery_seconds{{scenario="{item["scenario"]}"}} {item["seconds"]}'
                  for item in report["results"] if item["seconds"] is not None]
        lines += ["# TYPE hackshield_data_kept gauge", f"hackshield_data_kept {int(report['dataKept'])}"]
    except (OSError, ValueError, KeyError):
        pass  # no failure test yet
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        pages = {"/metrics": (metrics, "text/plain; version=0.0.4"),
                 "/targets": (lambda: json.dumps(targets()), "application/json")}
        if self.path not in pages:
            self.send_error(404)
            return
        build, kind = pages[self.path]
        try:
            body, status = build().encode(), 200
        except sqlite3.Error as error:
            body, status = f"database: {type(error).__name__}\n".encode(), 503
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 9105), Handler).serve_forever()
