import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from mode import parse_mode  # noqa: E402
from preflight import check_capacity, check_clock, check_permission, check_resources  # noqa: E402

FOUNDATION = {"name": "kv-team", "tags": {"component": "foundation"}}


def vm(instance, tags=True):
    return {"name": f"vm-{instance}", "size": "Standard_D2als_v6",
            "tags": {"instance_id": instance} if tags else None}


def worst(lines):
    order = ["OK", "WARN", "FAIL"]
    return max((status for status, _ in lines), key=order.index)


class PreflightTest(unittest.TestCase):
    def test_mode_is_jury_by_default(self):
        self.assertEqual(parse_mode("mode: development   # note"), "development")
        for text in ("", "mode: jury", "mode: Development", "# mode: development",
                     "mode: development\nmode: jury"):
            self.assertEqual(parse_mode(text), "jury")

    def test_resources(self):
        disk = {"name": "disk-inv-t42", "tags": None}
        leftover = {"name": "nic-inv-t7", "tags": {"instance_id": "inv-t7"}}
        self.assertEqual(worst(check_resources([FOUNDATION], [], "jury")), "OK")
        self.assertEqual(worst(check_resources([FOUNDATION, disk], [vm("inv-t42")], "jury")), "OK")
        self.assertEqual(worst(check_resources([leftover], [], "jury")), "FAIL")
        self.assertEqual(worst(check_resources([{"name": "other"}], [], "jury")), "FAIL")

    def test_forgotten_trial(self):
        self.assertEqual(worst(check_resources([], [vm("inv-e1")], "development")), "WARN")
        self.assertEqual(worst(check_resources([], [vm("inv-e1")], "jury")), "FAIL")

    def test_capacity(self):
        self.assertEqual(worst(check_capacity([])), "OK")
        self.assertEqual(worst(check_capacity([vm("inv-t1")])), "WARN")
        self.assertEqual(worst(check_capacity([vm("inv-t1"), vm("inv-t2")])), "FAIL")
        self.assertEqual(worst(check_capacity([vm("forgotten", tags=False)])), "FAIL")

    def test_permission(self):
        for answer, status in (
            ({"pipelines": [{"id": 7, "authorized": True}]}, "OK"),
            ({"allPipelines": {"authorized": True}, "pipelines": []}, "OK"),
            ({"pipelines": [{"id": 8, "authorized": True}]}, "FAIL"),
            ({"pipelines": []}, "FAIL"),
        ):
            self.assertEqual(check_permission("hs-deploy", answer, 7)[0][0], status)

    def test_clock(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(worst(check_clock(now, now)), "OK")
        self.assertEqual(worst(check_clock(now, now + timedelta(seconds=74))), "FAIL")


if __name__ == "__main__":
    unittest.main()
