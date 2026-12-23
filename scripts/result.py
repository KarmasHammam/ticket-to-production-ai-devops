#!/usr/bin/env python3
"""Writes deployment-result.json, the only answer read by the AI agent."""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

from cost import estimate

STAGES = ["gate", "infra", "configure", "verify", "mark"]
DEFAULT_ERROR = {"gate": "UNKNOWN", "infra": "TERRAFORM_FAILED", "configure": "ANSIBLE_FAILED",
                 "verify": "VERIFY_FAILED", "mark": "TERRAFORM_FAILED"}


def parse_time(text):
    return datetime.fromisoformat(text[:19]).replace(tzinfo=timezone.utc)


def read_stages(records):
    found = {r.get("identifier"): r for r in records if r.get("type") == "Stage"}
    stages, canceled = [], False
    for name in STAGES:
        record = found.get(name) or {}
        result = record.get("result")
        seconds = 0
        if record.get("startTime") and record.get("finishTime"):
            delta = parse_time(record["finishTime"]) - parse_time(record["startTime"])
            seconds = max(0, int(delta.total_seconds()))
        if result in ("succeeded", "succeededWithIssues"):
            status = "succeeded"
        elif result in ("failed", "canceled", "abandoned"):
            status, canceled = "failed", canceled or result != "failed"
        else:
            status = "skipped"
        stages.append({"name": name, "status": status, "seconds": seconds})
    return stages, canceled


def build_result(env, records, now):
    stages, canceled = read_stages(records)
    success = all(stage["status"] == "succeeded" for stage in stages)
    result = {
        "schemaVersion": "1",
        "deploymentId": env["HS_DEPLOYMENT_ID"],
        "instanceId": env["HS_INSTANCE_ID"],
        "status": "succeeded" if success else "failed",
        "releaseId": env["RELEASE_ID"],
        "commit": env["BUILD_SOURCEVERSION"],
        "stages": stages,
        "finishedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if env.get("INVENTORY", "").startswith("{"):
        result["inventory"] = json.loads(env["INVENTORY"])
    if success:
        url = f"http://{env['PUBLIC_IP']}"
        result.update(frontUrl=url, apiUrl=url, evidence={
            "planSummary": json.loads(env["PLAN_SUMMARY"]),
            "crudVerified": True,
            "artifactShaVerified": True,
        })
    else:
        stage = next((s["name"] for s in stages if s["status"] == "failed"), "gate")
        reported = env.get(f"ERROR_{stage.upper()}", "")
        code = reported if reported.isupper() else DEFAULT_ERROR[stage]
        result["error"] = {"code": "TIMEOUT" if canceled else code, "stage": stage}
    return result


def add_cost(result):
    """Information for the requester. The deployment never depends on it."""
    if result["status"] == "succeeded":
        try:
            result["cost"] = estimate()
        except Exception as error:  # noqa: BLE001 - a price is never worth a failed delivery
            print(f"Price not available ({type(error).__name__})")
    return result


def fetch_records():
    url = (f"{os.environ['SYSTEM_COLLECTIONURI']}{os.environ['SYSTEM_TEAMPROJECTID']}"
           f"/_apis/build/builds/{os.environ['BUILD_BUILDID']}/timeline?api-version=7.1")
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {os.environ['SYSTEM_ACCESSTOKEN']}"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)["records"]


def main(path):
    # A refused value may come from a ticket: it is neither copied nor printed
    if not (re.fullmatch(r"e?[1-9][0-9]{0,8}-[1-9][0-9]?", os.environ["HS_DEPLOYMENT_ID"])
            and re.fullmatch(r"inv-[te][1-9][0-9]{0,8}", os.environ["HS_INSTANCE_ID"])):
        print("No result: the identifiers were refused by the gate")
        return
    result = add_cost(build_result(os.environ, fetch_records(), datetime.now(timezone.utc)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(result, file, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
