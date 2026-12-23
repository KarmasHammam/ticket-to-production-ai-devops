#!/usr/bin/env python3
"""First stage of a deployment: refuse anything unexpected before Azure is used.

Values are never printed: they may come from a ticket.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

INSTANCE = r"inv-[te][1-9][0-9]{0,8}"
PATTERNS = {
    "DEPLOYMENT_ID": r"e?[1-9][0-9]{0,8}-[1-9][0-9]?",
    "REQUEST_ID": r"[1-9][0-9]{0,8}",
    "INSTANCE_ID": INSTANCE,
    "TEAM_SLUG": r"[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?",
    "REGION": r"[a-z0-9]{4,30}",
    "OPERATION": r"create|update|recreate",
    "CHANNEL": r"approved|candidate",
    "RESERVED_INSTANCES": rf"{INSTANCE}(,{INSTANCE})?",
}


class Refused(Exception):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def check_parameters(params, scope, allowed_region):
    """scope is 'deliver' (real Task) or 'trial' (disposable instance)."""
    for name, pattern in PATTERNS.items():
        if not re.fullmatch(pattern, params.get(name, "")):
            raise Refused("INVALID_PARAMS", f"{name} has an invalid format")

    kind, channel = {"deliver": ("t", "approved"), "trial": ("e", "candidate")}[scope]
    number = params["REQUEST_ID"]
    prefix = "e" if kind == "e" else ""

    if params["INSTANCE_ID"] != f"inv-{kind}{number}":
        raise Refused("INVALID_PARAMS", "INSTANCE_ID does not match REQUEST_ID")
    if params["DEPLOYMENT_ID"].rsplit("-", 1)[0] != f"{prefix}{number}":
        raise Refused("INVALID_PARAMS", "DEPLOYMENT_ID does not match REQUEST_ID")
    if params["CHANNEL"] != channel:
        raise Refused("INVALID_PARAMS", "CHANNEL is not allowed here")
    if params["REGION"] != allowed_region:
        raise Refused("INVALID_PARAMS", "REGION is not the authorised one")

    reserved = params["RESERVED_INSTANCES"].split(",")
    if params["INSTANCE_ID"] not in reserved or len(set(reserved)) != len(reserved):
        raise Refused("RESERVATION_MISMATCH", "reservations are not consistent")


def check_duplicate(builds, current_id):
    """The run number is the deployment ID: only the oldest run may continue."""
    if not any(build["id"] == current_id for build in builds):
        raise Refused("UNKNOWN", "this run was not found in the run history")
    if any(build["id"] < current_id for build in builds):
        raise Refused("DUPLICATE_RUN", "an older run has the same deployment ID")


def fetch_builds(deployment_id):
    query = urllib.parse.urlencode({
        "definitions": os.environ["SYSTEM_DEFINITIONID"],
        "buildNumber": deployment_id,
        "api-version": "7.1",
    })
    url = (f"{os.environ['SYSTEM_COLLECTIONURI']}{os.environ['SYSTEM_TEAMPROJECTID']}"
           f"/_apis/build/builds?{query}")
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {os.environ['SYSTEM_ACCESSTOKEN']}"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)["value"]


def main():
    params = {name: os.environ.get(f"HS_{name}", "") for name in PATTERNS}
    try:
        check_parameters(params, os.environ["HS_SCOPE"], os.environ["HS_ALLOWED_REGION"])
        print("OK: parameters are valid and consistent")
        if os.environ["HS_SCOPE"] == "trial":
            # The number of a trial is its run ID, so it is always unique
            print("GATE PASSED")
            return 0
        try:
            builds = fetch_builds(params["DEPLOYMENT_ID"])
        except (OSError, ValueError, KeyError) as error:
            raise Refused("UNKNOWN", f"run history unavailable ({type(error).__name__})")
        check_duplicate(builds, int(os.environ["BUILD_BUILDID"]))
        print("OK: no older run has the same deployment ID")
    except Refused as refusal:
        print(f"##vso[task.setvariable variable=errorCode;isOutput=true]{refusal.code}")
        print(f"##vso[task.logissue type=error]{refusal.code}: {refusal}")
        return 1
    print("GATE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
