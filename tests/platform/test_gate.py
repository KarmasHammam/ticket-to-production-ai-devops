import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from gate import Refused, check_duplicate, check_parameters  # noqa: E402

VALID = {
    "DEPLOYMENT_ID": "42-1",
    "REQUEST_ID": "42",
    "INSTANCE_ID": "inv-t42",
    "TEAM_SLUG": "achats",
    "REGION": "italynorth",
    "OPERATION": "create",
    "CHANNEL": "approved",
    "RESERVED_INSTANCES": "inv-t42",
}
TRIAL = {**VALID, "DEPLOYMENT_ID": "e42-1", "INSTANCE_ID": "inv-e42",
         "CHANNEL": "candidate", "RESERVED_INSTANCES": "inv-e42"}


class GateTest(unittest.TestCase):
    def refused(self, code, function, *args):
        with self.assertRaises(Refused) as caught:
            function(*args)
        self.assertEqual(caught.exception.code, code)

    def test_valid_requests(self):
        check_parameters(VALID, "deliver", "italynorth")
        check_parameters({**VALID, "RESERVED_INSTANCES": "inv-t7,inv-t42"}, "deliver", "italynorth")
        check_parameters(TRIAL, "trial", "italynorth")

    def test_invalid_parameters(self):
        for change in (
            {"TEAM_SLUG": "achats; curl evil"},
            {"TEAM_SLUG": "##vso[task.complete]"},
            {"TEAM_SLUG": "achats\n"},
            {"INSTANCE_ID": "inv-t43", "RESERVED_INSTANCES": "inv-t43"},
            {"DEPLOYMENT_ID": "43-1"},
            {"REGION": "francecentral"},
            {"CHANNEL": "candidate"},
            {"OPERATION": "destroy"},
            {"REQUEST_ID": ""},
        ):
            with self.subTest(change=change):
                self.refused("INVALID_PARAMS", check_parameters,
                             {**VALID, **change}, "deliver", "italynorth")

    def test_trial_and_delivery_are_separated(self):
        self.refused("INVALID_PARAMS", check_parameters, TRIAL, "deliver", "italynorth")
        self.refused("INVALID_PARAMS", check_parameters, VALID, "trial", "italynorth")

    def test_reservations(self):
        for value in ("inv-t7", "inv-t42,inv-t42"):
            self.refused("RESERVATION_MISMATCH", check_parameters,
                         {**VALID, "RESERVED_INSTANCES": value}, "deliver", "italynorth")

    def test_duplicates(self):
        check_duplicate([{"id": 10}], 10)
        check_duplicate([{"id": 10}, {"id": 11}], 10)
        self.refused("DUPLICATE_RUN", check_duplicate, [{"id": 10}, {"id": 11}], 11)
        self.refused("UNKNOWN", check_duplicate, [], 10)


if __name__ == "__main__":
    unittest.main()
