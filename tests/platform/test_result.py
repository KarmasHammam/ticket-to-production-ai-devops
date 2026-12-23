import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from result import STAGES, build_result  # noqa: E402

NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
ENV = {
    "HS_DEPLOYMENT_ID": "42-1", "HS_INSTANCE_ID": "inv-t42", "RELEASE_ID": "dev-1",
    "BUILD_SOURCEVERSION": "a" * 40, "PUBLIC_IP": "203.0.113.10",
    "PLAN_SUMMARY": '{"add":7,"change":0,"destroy":0}',
    "INVENTORY": '{"vcpusUsed":2,"instances":["inv-t42"],"unknownVms":0}',
}


def records(**results):
    return [{"type": "Stage", "identifier": name, "result": results.get(name, "succeeded"),
             "startTime": "2026-01-01T09:00:00.1234567Z", "finishTime": "2026-01-01T09:01:30Z"}
            for name in STAGES]


class ResultTest(unittest.TestCase):
    def test_success(self):
        result = build_result(ENV, records(), NOW)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["frontUrl"], "http://203.0.113.10")
        self.assertEqual(result["stages"][0]["seconds"], 90)

    def test_failure_has_no_address(self):
        result = build_result(ENV, records(configure="failed", verify="skipped", mark="skipped"), NOW)
        self.assertEqual(result["error"], {"code": "ANSIBLE_FAILED", "stage": "configure"})
        self.assertNotIn("frontUrl", result)

    def test_reported_error_is_kept(self):
        env = {**ENV, "ERROR_INFRA": "QUOTA_EXCEEDED", "INVENTORY": "$(inventory)"}
        result = build_result(env, records(infra="failed", configure="skipped",
                                           verify="skipped", mark="skipped"), NOW)
        self.assertEqual(result["error"]["code"], "QUOTA_EXCEEDED")
        self.assertNotIn("inventory", result)

    def test_canceled_is_a_timeout(self):
        result = build_result(ENV, records(verify="canceled", mark="skipped"), NOW)
        self.assertEqual(result["error"], {"code": "TIMEOUT", "stage": "verify"})


if __name__ == "__main__":
    unittest.main()
