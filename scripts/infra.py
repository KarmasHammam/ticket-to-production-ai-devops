#!/usr/bin/env python3
"""Creates, marks or destroys ONE instance, after checking the real Azure state.

Usage: infra.py deploy | mark | destroy
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "infra" / "instance" / "run.sh"
VM_SIZE = "Standard_D2als_v6"
VCPUS = {VM_SIZE: 2}
MAX_VCPUS = 4
NAMED = {
    "azurerm_virtual_network": "vnet-",
    "azurerm_network_security_group": "nsg-",
    "azurerm_public_ip": "pip-",
    "azurerm_network_interface": "nic-",
    "azurerm_linux_virtual_machine": "vm-",
}
ALLOWED_TYPES = {*NAMED, "azurerm_subnet", "azurerm_subnet_network_security_group_association"}
INSTANCE = re.compile(r"inv-[te][1-9][0-9]{0,8}")

ERRORS = [
    ("PLUGIN_CRASH", r"Plugin did not respond"),
    ("NETWORK", r"HTTP response was nil|connection reset|no such host|[Cc]ould not resolve|"
                r"i/o timeout|TLS handshake timeout|public address not found|"
                r"NameResolutionError|Failed to establish a new connection|Max retries exceeded"),
    ("TERRAFORM_LOCKED", r"Error acquiring the state lock|state blob is already locked"),
    ("QUOTA_EXCEEDED", r"QuotaExceeded|exceeding approved .* quota"),
    ("AZURE_CAPACITY", r"SkuNotAvailable|AllocationFailed|OverconstrainedAllocation"),
    ("AZURE_AUTH", r"AADSTS|AuthorizationFailed|AuthorizationPermissionMismatch"),
]


class Refused(Exception):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def classify(text):
    return next((code for code, pattern in ERRORS if re.search(pattern, text)), "TERRAFORM_FAILED")


def command(arguments, **options):
    result = subprocess.run([str(a) for a in arguments], text=True, capture_output=True, **options)
    if result.returncode:
        print(result.stderr[-4000:], file=sys.stderr)
        raise Refused(classify(result.stderr), f"a command failed, see the log")
    return result.stdout


def terraform(instance, *arguments, **extra_env):
    """Only read-only commands are retried: an apply may already have changed Azure."""
    attempts = 1 if arguments[0] == "apply" else 3
    for attempt in range(1, attempts + 1):
        try:
            return command(["bash", RUN, instance, *arguments], env={**os.environ, **extra_env})
        except Refused as refusal:
            temporary = refusal.code in ("PLUGIN_CRASH", "NETWORK")
            if not temporary or attempt == attempts:
                raise Refused("TERRAFORM_FAILED" if temporary else refusal.code,
                              str(refusal)) from None
            print(f"RETRY {attempt}: {refusal.code}, nothing was changed", flush=True)
            time.sleep(10)


# --- Decisions: pure functions, tested without Azure ---------------------------

def inventory(vms):
    """Every real VM counts, even without a tag."""
    total, instances, unknown = 0, [], 0
    for vm in vms:
        size = vm["size"]
        if size not in VCPUS:
            raise Refused("QUOTA_EXCEEDED", "a VM has an unexpected size, capacity is unknown")
        total += VCPUS[size]
        name = (vm.get("tags") or {}).get("instance_id") or ""
        if INSTANCE.fullmatch(name):
            instances.append(name)
        else:
            unknown += 1
    return {"vcpusUsed": total, "instances": sorted(set(instances)), "unknownVms": unknown}


def check_capacity(vms, instance):
    others = [vm for vm in vms if vm["name"].lower() != f"vm-{instance}"]
    if inventory(others)["vcpusUsed"] + VCPUS[VM_SIZE] > MAX_VCPUS:
        raise Refused("QUOTA_EXCEEDED", "no free capacity for this VM")


def check_ports(rules):
    """Only port 80 is public. SSH is limited to one address."""
    for rule in rules or []:
        if rule.get("direction") != "Inbound" or rule.get("access") != "Allow":
            continue
        port, source = rule.get("destination_port_range"), rule.get("source_address_prefix") or ""
        lists = rule.get("destination_port_ranges") or rule.get("source_address_prefixes")
        public = port == "80"
        limited = port == "22" and re.fullmatch(r"[0-9.]+/32", source) and source != "0.0.0.0/32"
        if lists or not (public or limited):
            raise Refused("POLICY_DENIED", "a firewall rule opens a forbidden port")


def check_tags(before, after, instance):
    old, new = before.get("tags") or {}, after.get("tags") or {}
    expected = {"project": "hackshield", "managed_by": "terraform", "instance_id": instance,
                "disposable": str(instance.startswith("inv-e")).lower()}
    if any(new.get(key) != value for key, value in expected.items()):
        raise Refused("POLICY_DENIED", "a mandatory tag is missing or wrong")
    if old.get("verified_at") and not new.get("verified_at"):
        raise Refused("POLICY_DENIED", "the verification date would be removed")


def check_plan(plan, instance, mode, resource_group, region):
    """Returns the plan summary, or refuses the plan."""
    summary = {"add": 0, "change": 0, "destroy": 0}
    allowed = {"deploy": (["create"], ["update"]), "mark": (["update"],),
               "destroy": (["delete"],)}[mode]

    for change in plan.get("resource_changes", []):
        actions = change["change"]["actions"]
        if change.get("mode") != "managed" or actions == ["no-op"]:
            continue
        kind = change["type"]
        before, after = change["change"].get("before") or {}, change["change"].get("after") or {}
        state = after or before

        if kind not in ALLOWED_TYPES:
            raise Refused("POLICY_DENIED", f"resource type not allowed: {kind}")
        if actions not in allowed:
            raise Refused("POLICY_DENIED", f"action not allowed on {kind}: {'+'.join(actions)}")
        if kind in NAMED and state.get("name") != NAMED[kind] + instance:
            raise Refused("POLICY_DENIED", f"{kind} belongs to another instance")
        if state.get("resource_group_name", resource_group) != resource_group:
            raise Refused("POLICY_DENIED", f"{kind} is in another resource group")
        if state.get("location", region) != region:
            raise Refused("POLICY_DENIED", f"{kind} is in another region")
        if kind == "azurerm_linux_virtual_machine" and (
                state.get("size") != VM_SIZE or state.get("zone")):
            raise Refused("POLICY_DENIED", "VM size or zone not allowed")
        if after and kind in NAMED:
            check_tags(before, after, instance)
        if kind == "azurerm_network_security_group":
            check_ports(after.get("security_rule"))
        if mode == "mark":
            changed = {key for key in after if after.get(key) != before.get(key)}
            if not changed <= {"tags", "tags_all", "security_rule"}:
                raise Refused("POLICY_DENIED", f"only tags may change on {kind}")

        summary["add"] += actions == ["create"]
        summary["change"] += actions == ["update"]
        summary["destroy"] += actions == ["delete"]
    return summary


def may_destroy(instance, confirmation):
    """A trial is disposable. A delivered instance needs its name typed by a person."""
    return instance.startswith("inv-e") or confirmation == instance


# --- Azure ---------------------------------------------------------------------

def list_vms(resource_group):
    query = "[].{name:name, size:hardwareProfile.vmSize, tags:tags}"
    return json.loads(command(["az", "vm", "list", "-g", resource_group, "--query", query, "-o", "json"]))


def output_variable(name, value):
    print(f"##vso[task.setvariable variable={name};isOutput=true]{value}")


def plan_and_apply(instance, mode, resource_group, region, **extra_env):
    with tempfile.TemporaryDirectory() as folder:
        saved = Path(folder) / "plan.tfplan"
        options = ["-destroy"] if mode == "destroy" else []
        terraform(instance, "plan", "-input=false", "-no-color", *options, f"-out={saved}", **extra_env)
        plan = json.loads(terraform(instance, "show", "-json", saved, **extra_env))
        summary = check_plan(plan, instance, mode, resource_group, region)
        print("PLAN ACCEPTED: {add} to add, {change} to change, {destroy} to destroy".format(**summary))
        terraform(instance, "apply", "-input=false", "-no-color", saved, **extra_env)
        print("APPLY COMPLETE")
        return summary


def read_outputs(instance):
    outputs = json.loads(terraform(instance, "output", "-json") or "{}")
    return {name: item["value"] for name, item in outputs.items()}


def main(mode):
    instance, region = os.environ["HS_INSTANCE_ID"], os.environ["HS_REGION"]
    resource_group = os.environ["HS_RESOURCE_GROUP"]
    try:
        if not INSTANCE.fullmatch(instance):
            raise Refused("INVALID_PARAMS", "invalid instance name")
        if mode == "destroy" and not may_destroy(instance, os.environ.get("HS_CONFIRM_DESTROY", "")):
            raise Refused("POLICY_DENIED", "a delivered instance needs its exact name as confirmation")
        if os.environ.get("HS_OPERATION") == "recreate":
            raise Refused("POLICY_DENIED", "recreate is not available yet")

        group = json.loads(command(["az", "group", "show", "-n", resource_group, "-o", "json"]))
        if group["location"] != region:
            raise Refused("INVALID_PARAMS", "region differs from the resource group")

        if mode == "deploy":
            check_capacity(list_vms(resource_group), instance)
            print("OK: capacity is available")
            # A verified instance keeps its date
            verified = read_outputs(instance).get("verified_at")
            extra = {"TF_VAR_verified_at": verified} if verified else {}
            summary = plan_and_apply(instance, mode, resource_group, region, **extra)
            outputs = read_outputs(instance)
            output_variable("publicIp", outputs["public_ip"])
            output_variable("adminUser", outputs["admin_username"])
            output_variable("planSummary", json.dumps(summary, separators=(",", ":")))
        elif mode == "mark":
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            plan_and_apply(instance, mode, resource_group, region, TF_VAR_verified_at=now)
        else:
            # The firewall disappears too, so the current public address is not needed
            plan_and_apply(instance, mode, resource_group, region, ADMIN_CIDR="192.0.2.1/32")

        real = inventory(list_vms(resource_group))
        output_variable("inventory", json.dumps(real, separators=(",", ":")))
        print(f"INVENTORY: {real['vcpusUsed']} vCPU used, {real['unknownVms']} unknown VM")
        if mode == "destroy":
            found = json.loads(command(["az", "resource", "list", "-g", resource_group, "-o", "json"]))
            left = [r for r in found if (r.get("tags") or {}).get("instance_id") == instance
                    or r["name"].lower().endswith(f"-{instance}")]
            if left:
                raise Refused("TERRAFORM_FAILED", f"{len(left)} resources remain in Azure")
            print("OK: nothing remains in Azure")
    except Refused as refusal:
        output_variable("errorCode", "TERRAFORM_FAILED" if refusal.code in ("PLUGIN_CRASH", "NETWORK") else refusal.code)
        print(f"##vso[task.logissue type=error]{refusal.code}: {refusal}")
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("deploy", "mark", "destroy"):
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
