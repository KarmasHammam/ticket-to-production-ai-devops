#!/usr/bin/env python3
"""Breaks a disposable VM on purpose and measures how long the application is down.

Three failures: the API is killed, the database restarts, the whole VM reboots.
An item created before must still be there at the end.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from verify_app import call

LIMIT = 300

SCENARIOS = [
    ("API arrêtée brutalement", "sudo systemctl kill --signal=SIGKILL inventaire", 20),
    ("Base de données redémarrée", "sudo systemctl restart postgresql@16-main", 20),
    ("VM entière redémarrée", "sudo systemd-run --on-active=2 systemctl reboot", 90),
]


def healthy(base):
    try:
        return call(base, "GET", "/health")[0] == 200
    except OSError:
        return False


def measure(check, notice, limit=LIMIT, clock=time.monotonic, sleep=time.sleep):
    """Seconds between the first failure and the return to 3 good answers in a row.

    Returns 0 when nothing failed during the notice period, None without recovery.
    """
    start, down, good, good_since = clock(), None, 0, None
    while clock() - start < limit:
        now = clock()
        if check():
            good_since = now if good == 0 else good_since
            good += 1
            if down is not None and good >= 3:
                return round(good_since - down, 1)
            if down is None and now - start > notice:
                return 0.0
        else:
            down, good = (now if down is None else down), 0
        sleep(0.3)
    return None


def supervision(instance, base, folder=None):
    """Adds the trial to the local dashboard, or removes it when base is None."""
    folder = Path(folder or os.environ.get("HS_TRIAL_DIR", "/var/lib/hackshield/trial"))
    if not os.access(folder, os.W_OK):
        return  # the dashboard is optional
    target = folder / "targets.json"
    if base is None:
        target.write_text("[]")
        return
    target.write_text(json.dumps([
        {"targets": [f"{base}/{page}"],
         "labels": {"instance_id": instance, "team": "essai de panne", "check": check}}
        for page, check in (("", "front"), ("health", "api"))]))


def ssh(command):
    return subprocess.run(
        ["ssh", "-i", os.environ["KEY_FILE"], "-o", "ConnectTimeout=15",
         "-o", f"UserKnownHostsFile={os.environ['KNOWN_HOSTS']}",
         "-o", "StrictHostKeyChecking=accept-new",
         f"{os.environ['ADMIN_USER']}@{os.environ['PUBLIC_IP']}", command],
        capture_output=True, text=True, timeout=60)


def main(report):
    if not os.environ["HS_INSTANCE_ID"].startswith("inv-e"):
        sys.exit("REFUSED: only a disposable trial instance can be broken")
    base = f"http://{os.environ['PUBLIC_IP']}"
    status, text = call(base, "POST", "/api/items", {"name": "resilience-check", "quantity": 3})
    if status != 201:
        sys.exit("The application is not ready")
    path = f"/api/items/{json.loads(text)['id']}"

    supervision(os.environ["HS_INSTANCE_ID"], base)
    print("The trial is visible in the dashboard, first measures in 40 s", flush=True)
    time.sleep(40)

    results, failed = [], False
    for name, command, notice in SCENARIOS:
        print(f"--- {name}", flush=True)
        outcome = ssh(command)
        if outcome.returncode not in (0, 255):  # 255: the reboot may close the connection
            print(outcome.stderr[-500:])
            sys.exit(f"The failure could not be caused: {name}")
        seconds = measure(lambda: healthy(base), notice)
        failed |= seconds is None
        text = ("pas de retour" if seconds is None
                else "aucune coupure visible" if seconds == 0 else f"{seconds} s")
        results.append({"scenario": name, "seconds": seconds})
        print(f"    {text}", flush=True)
        if seconds is None:
            break
        time.sleep(20)

    kept = False
    if not failed:
        status, text = call(base, "GET", path)
        kept = status == 200 and json.loads(text)["quantity"] == 3
        call(base, "DELETE", path)
    print(f"DATA KEPT: {'yes' if kept else 'NO'}")

    trial = Path(os.environ.get("HS_TRIAL_DIR", "/var/lib/hackshield/trial"))
    if os.access(trial, os.W_OK):
        (trial / "resilience.json").write_text(json.dumps({"results": results, "dataKept": kept}))

    folder = Path(report)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "resilience.json").write_text(
        json.dumps({"results": results, "dataKept": kept}, ensure_ascii=False, indent=2))
    lines = ["## Pannes provoquées", "", "| Panne | Retour du service |", "|---|---|"]
    for item in results:
        value = item["seconds"]
        shown = "pas de retour" if value is None else "aucune coupure visible" if value == 0 else f"{value} s"
        lines.append(f"| {item['scenario']} | {shown} |")
    lines += ["", f"Données conservées : **{'oui' if kept else 'non'}**"]
    summary = folder / "resilience.md"
    summary.write_text("\n".join(lines) + "\n")
    print(f"##vso[task.uploadsummary]{summary.resolve()}")
    print("RESILIENCE VERIFIED" if kept else "RESILIENCE NOT VERIFIED")
    return 0 if kept else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1]))
    finally:
        supervision("", None)
