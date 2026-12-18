"""The adversarial set must stay clean, and the scorer must be able to fail."""
import unittest
from datetime import date
from pathlib import Path

from wapsi.adversarial_eval import adversarial, planted, score
from wapsi.detectors import detect
from wapsi.lookalikes import RULES, render, variants
from wapsi.statement import parse_text


def policy(variant):
    return {"tariffs": tuple(__import__("wapsi.detectors", fromlist=["Tariff"]).Tariff(
                t["code"], date.fromisoformat(t["start"]), date.fromisoformat(t["end"]), t["allowed_paise"])
                for t in variant["tariffs"]),
            "unwanted": {key: date.fromisoformat(day) for key, day in variant["unwanted"].items()}}


class AdversarialSet(unittest.TestCase):
    def test_each_lookalike_produces_exactly_the_leads_it_should(self):
        for variant in variants():
            with self.subTest(variant=variant["name"]):
                leads = detect(parse_text(render(variant)), variant["as_of"], **policy(variant))
                self.assertEqual(len(leads), variant["expect"], [lead.kind for lead in leads])

    def test_the_set_covers_every_detector(self):
        targets = {variant["targets"] for variant in variants()}
        for kind in ("duplicate_debit", "fee_mismatch", "delayed_upi", "unwanted_autopay"):
            self.assertIn(kind, targets)
        self.assertGreaterEqual(len(variants()), 12)

    def test_the_set_is_written_without_the_detectors(self):
        source = Path("wapsi/lookalikes.py").read_text(encoding="utf-8")
        imports = [line.strip() for line in source.splitlines()
                   if line.strip().startswith(("import ", "from "))]
        self.assertFalse([line for line in imports if "detectors" in line or "fixtures" in line], imports)
        self.assertTrue([line for line in imports if line.startswith("from .statement import")], imports)
        self.assertTrue(RULES.exists())

    def test_the_scorer_can_fail(self):
        self.assertEqual(adversarial()["false_positives"], 0)
        broken = [dict(variant) for variant in variants()]
        target = next(item for item in broken if item["name"] == "fee_exactly_at_tariff")
        rows = [list(row) for row in target["rows"]]
        rows[0][5] = "9999"
        target["rows"] = rows
        from wapsi.adversarial_eval import _policy
        leads = detect(parse_text(render(target)), target["as_of"], **_policy(target["tariffs"], target["unwanted"]))
        self.assertEqual([lead.kind for lead in leads], ["fee_mismatch"])

    def test_both_numbers_are_reported_together(self):
        result = score()
        self.assertEqual(result["planted"]["expected"], 24)
        self.assertEqual(result["planted"]["found"], 24)
        self.assertEqual(result["adversarial"]["false_positives"], 0)
        self.assertIn("false_positive_rate", result["adversarial"])


if __name__ == "__main__":
    unittest.main()
