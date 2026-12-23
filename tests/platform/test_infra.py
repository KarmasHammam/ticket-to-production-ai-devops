import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import infra  # noqa: E402
from infra import Refused, check_capacity, check_plan, classify, inventory  # noqa: E402

SIZE = "Standard_D2als_v6"


def vm(name, size=SIZE, tags=None):
    return {"name": name, "size": size, "tags": tags}


def change(kind, actions, before=None, after=None):
    return {"type": kind, "mode": "managed",
            "change": {"actions": actions, "before": before, "after": after}}


TAGS = {"project": "hackshield", "managed_by": "terraform",
        "instance_id": "inv-t42", "disposable": "false"}


def rule(port, source, **values):
    return {"direction": "Inbound", "access": "Allow", "destination_port_range": port,
            "source_address_prefix": source, **values}


def firewall(*rules):
    return machine(name="nsg-inv-t42", security_rule=list(rules))


def machine(**values):
    return {"name": "vm-inv-t42", "size": SIZE, "location": "italynorth",
            "resource_group_name": "rg", "tags": TAGS, **values}


class InfraTest(unittest.TestCase):
    def check(self, changes, mode="deploy"):
        return check_plan({"resource_changes": changes}, "inv-t42", mode, "rg", "italynorth")

    def refused(self, code, function, *args):
        with self.assertRaises(Refused) as caught:
            function(*args)
        self.assertEqual(caught.exception.code, code)

    def test_capacity(self):
        check_capacity([], "inv-t42")
        check_capacity([vm("vm-inv-t7")], "inv-t42")
        check_capacity([vm("vm-inv-t7"), vm("vm-inv-t42")], "inv-t42")
        self.refused("QUOTA_EXCEEDED", check_capacity, [vm("vm-inv-t7"), vm("forgotten")], "inv-t42")
        self.refused("QUOTA_EXCEEDED", check_capacity, [vm("big", "Standard_D8als_v6")], "inv-t42")

    def test_inventory_counts_untagged_vm(self):
        self.assertEqual(
            inventory([vm("vm-inv-t7", tags={"instance_id": "inv-t7"}), vm("forgotten")]),
            {"vcpusUsed": 4, "instances": ["inv-t7"], "unknownVms": 1})

    def test_accepted_plans(self):
        kind = "azurerm_linux_virtual_machine"
        self.assertEqual(self.check([change(kind, ["create"], None, machine())])["add"], 1)
        self.assertEqual(self.check([change(kind, ["delete"], machine(), None)], "destroy")["destroy"], 1)
        marked = change(kind, ["update"], machine(), machine(tags={**TAGS, "verified_at": "x"}))
        self.assertEqual(self.check([marked], "mark")["change"], 1)

    def test_refused_plans(self):
        kind = "azurerm_linux_virtual_machine"
        for mode, item in (
            ("deploy", change("azurerm_key_vault", ["create"], None, {})),
            ("deploy", change(kind, ["delete"], machine(), None)),
            ("deploy", change(kind, ["delete", "create"], machine(), machine())),
            ("deploy", change(kind, ["create", "delete"], machine(), machine())),
            ("deploy", change(kind, ["create"], None, machine(name="vm-inv-t7"))),
            ("deploy", change(kind, ["create"], None, machine(size="Standard_D8als_v6"))),
            ("deploy", change(kind, ["create"], None, machine(zone="1"))),
            ("deploy", change(kind, ["create"], None, machine(location="francecentral"))),
            ("deploy", change(kind, ["create"], None, machine(resource_group_name="other"))),
            ("mark", change(kind, ["create"], None, machine())),
            ("mark", change(kind, ["update"], machine(), machine(admin_username="x"))),
            ("destroy", change("azurerm_storage_account", ["delete"], {}, None)),
        ):
            with self.subTest(mode=mode, item=item):
                self.refused("POLICY_DENIED", self.check, [item], mode)

    def test_ports(self):
        kind = "azurerm_network_security_group"
        http, ssh = rule("80", "Internet"), rule("22", "203.0.113.10/32")
        self.check([change(kind, ["create"], None, firewall(http, ssh))])
        for bad in (rule("22", "Internet"), rule("22", "0.0.0.0/0"), rule("5432", "*"),
                    rule("8000", "203.0.113.10/32"), rule("*", "*"),
                    rule("", "Internet", destination_port_ranges=["80", "22"])):
            with self.subTest(bad=bad):
                self.refused("POLICY_DENIED", self.check,
                             [change(kind, ["create"], None, firewall(http, bad))])

    def test_tags(self):
        kind = "azurerm_linux_virtual_machine"
        for before, after in (
            (None, {}),
            (None, {**TAGS, "instance_id": "inv-t7"}),
            (None, {**TAGS, "disposable": "true"}),
            ({**TAGS, "verified_at": "x"}, TAGS),
        ):
            with self.subTest(after=after):
                item = change(kind, ["update"] if before else ["create"],
                              machine(tags=before) if before else None, machine(tags=after))
                self.refused("POLICY_DENIED", self.check, [item])

    def test_destroy_needs_a_confirmation(self):
        self.assertTrue(infra.may_destroy("inv-e1", ""))
        self.assertTrue(infra.may_destroy("inv-t42", "inv-t42"))
        for confirmation in ("", "yes", "inv-t4", "inv-t43"):
            self.assertFalse(infra.may_destroy("inv-t42", confirmation))

    def test_error_codes(self):
        self.assertEqual(classify("Error acquiring the state lock"), "TERRAFORM_LOCKED")
        self.assertEqual(classify("code SkuNotAvailable"), "AZURE_CAPACITY")
        self.assertEqual(classify("something else"), "TERRAFORM_FAILED")

    def test_only_read_only_commands_are_retried(self):
        crash = Refused("PLUGIN_CRASH", "stopped")
        with mock.patch.object(infra.time, "sleep"):
            with mock.patch.object(infra, "command", side_effect=[crash, "ok"]) as call:
                self.assertEqual(infra.terraform("inv-e1", "plan"), "ok")
                self.assertEqual(call.call_count, 2)
            with mock.patch.object(infra, "command", side_effect=crash) as call:
                self.refused("TERRAFORM_FAILED", infra.terraform, "inv-e1", "apply")
                self.assertEqual(call.call_count, 1)


if __name__ == "__main__":
    unittest.main()
