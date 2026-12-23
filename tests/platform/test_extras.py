import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from chaos import measure  # noqa: E402
from cost import estimate  # noqa: E402


def item(price, unit="1 Hour", **values):
    return {"type": "Consumption", "retailPrice": price, "unitOfMeasure": unit,
            "productName": "Linux", "skuName": "x", "meterName": "", **values}


class CostTest(unittest.TestCase):
    def test_only_the_right_prices_are_added(self):
        def fetch(query):
            if "Standard_D2als_v6" in query:
                return [item(0.1), item(0.02, skuName="D2als v6 Spot"),
                        item(0.2, productName="Windows"), item(50, unit="1 Year")]
            if "E4 LRS" in query:
                return [item(2, "1/Month", meterName="E4 LRS Disk"), item(0.001, "10K")]
            return [item(0.005, armRegionName="italynorth"), item(0.001, armRegionName="usgov")]
        cost = estimate(fetch)
        self.assertEqual(cost["monthly"], round(0.1 * 730 + 2 + 0.005 * 730, 2))
        self.assertEqual(len(cost["included"]), 3)

    def test_no_invented_price(self):
        with self.assertRaises(ValueError):
            estimate(lambda query: [])


class MeasureTest(unittest.TestCase):
    def play(self, answers, notice=2, limit=60):
        now = [0.0]
        steps = iter(answers)

        def sleep(seconds):
            now[0] += 1
        return measure(lambda: next(steps, answers[-1]), notice, limit, lambda: now[0], sleep)

    def test_recovery_time(self):
        self.assertEqual(self.play([True, False, False, False, True, True, True]), 3.0)

    def test_a_relapse_is_included(self):
        self.assertEqual(self.play([False, True, False, True, True, True]), 3.0)

    def test_no_interruption_and_no_recovery(self):
        self.assertEqual(self.play([True]), 0.0)
        self.assertIsNone(self.play([False]))


if __name__ == "__main__":
    unittest.main()
