#!/usr/bin/env python3
"""Read-only check of the platform before the final test."""
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from infra import INSTANCE, MAX_VCPUS, Refused, command, inventory, list_vms
from mode import current_mode


def check_resources(resources, vms, mode):
    """Every resource must belong to the Foundation or to an instance with a VM."""
    lines = []
    with_vm = {vm["name"].lower().removeprefix("vm-") for vm in vms}
    for resource in resources:
        tags = resource.get("tags") or {}
        owner = tags.get("instance_id", "")
        name = resource["name"]
        if tags.get("component") == "foundation":
            continue
        if not INSTANCE.fullmatch(owner):
            owner = next((i for i in with_vm if name.lower().endswith("-" + i)), "")
        if not owner:
            lines.append(("FAIL", f"unknown resource: {name}"))
        elif owner not in with_vm:
            lines.append(("FAIL", f"leftover without VM: {name}"))
    for trial in sorted(i for i in with_vm if i.startswith("inv-e")):
        lines.append(("FAIL" if mode == "jury" else "WARN", f"trial VM still running: {trial}"))
    return lines or [("OK", "no unknown or forgotten resource")]


def check_capacity(vms):
    try:
        real = inventory(vms)
    except Refused as refusal:
        return [("FAIL", str(refusal))]
    free = (MAX_VCPUS - real["vcpusUsed"]) // 2
    lines = [("OK" if free == 2 else "WARN" if free == 1 else "FAIL", f"{free} of 2 VM available")]
    if real["unknownVms"]:
        lines.append(("FAIL", f"{real['unknownVms']} VM without a valid tag"))
    return lines


def check_clock(server, local):
    gap = abs((server - local).total_seconds())
    return [("OK" if gap <= 5 else "WARN" if gap <= 60 else "FAIL", f"clock differs by {gap:.0f} s")]


def check_permission(group, answer, pipeline):
    """Deploy must already have access, or the first ticket waits for a person."""
    allowed = (answer.get("allPipelines") or {}).get("authorized") or any(
        item["id"] == pipeline and item.get("authorized") for item in answer.get("pipelines", []))
    return [("OK", f"Deploy may use {group}") if allowed
            else ("FAIL", f"Deploy is not authorised on {group}")]


def devops(path):
    url = f"{os.environ['SYSTEM_COLLECTIONURI']}{os.environ['SYSTEM_TEAMPROJECTID']}/_apis/{path}"
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {os.environ['SYSTEM_ACCESSTOKEN']}", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def check_permissions():
    lines = []
    for group in ("hs-deploy", "hs-infra-lock"):
        try:
            pipeline = devops("build/definitions?name=Deploy&api-version=7.1")["value"][0]["id"]
            found = devops(f"distributedtask/variablegroups?groupName={group}&api-version=7.1")
            answer = devops("pipelines/pipelinepermissions/variablegroup/"
                            f"{found['value'][0]['id']}?api-version=7.1-preview.1")
            lines += check_permission(group, answer, pipeline)
        except (OSError, ValueError, KeyError, IndexError) as error:
            detail = getattr(error, "code", type(error).__name__)
            lines.append(("WARN", f"permission on {group} not readable ({detail}): check it by hand"))
    return lines


def server_time():
    request = urllib.request.Request("https://dev.azure.com", method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            date = response.headers["Date"]
    except urllib.error.HTTPError as error:
        date = error.headers["Date"]  # any HTTP answer gives the time
    return parsedate_to_datetime(date)


def main():
    mode = current_mode()
    print(f"MODE: {mode}")
    group = os.environ["HS_RESOURCE_GROUP"]
    lines = []
    try:
        vms = list_vms(group)
        resources = json.loads(command(["az", "resource", "list", "-g", group, "-o", "json"]))
        lines += check_capacity(vms) + check_resources(resources, vms, mode)
    except Refused as refusal:
        lines.append(("FAIL", f"Azure not readable: {refusal}"))
    try:
        lines += check_clock(server_time(), datetime.now(timezone.utc))
    except (OSError, TypeError, ValueError) as error:
        lines.append(("FAIL", f"Azure DevOps not reachable ({type(error).__name__})"))
    lines += check_permissions()
    free_disk = shutil.disk_usage("/").free // 10**9
    lines.append(("OK" if free_disk >= 10 else "FAIL", f"{free_disk} GB of free disk"))

    for status, text in lines:
        print(f"{status:4}  {text}")
        if status != "OK":
            print(f"##vso[task.logissue type={'error' if status == 'FAIL' else 'warning'}]{text}")
    ready = all(status != "FAIL" for status, _ in lines)
    print("PREFLIGHT: GO" if ready else "PREFLIGHT: NO GO")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
