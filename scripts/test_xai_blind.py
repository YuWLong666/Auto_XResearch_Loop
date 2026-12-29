import contextlib
import io
import itertools
import json
from pathlib import Path
import tempfile
import unittest

import xai_blind


class BlindReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a, self.b, self.m = [Path(temp.name) / (c + ".csv") for c in "ABM"]

    def test_blank_sheets_are_not_negatives(self):
        for file in (self.a, self.b, self.m):
            file.write_text("case,x,y,other,uncertain,notes\nprivate_id,,,,,private_text\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = xai_blind.main([str(self.a), str(self.b), "--model", str(self.m)])
        self.assertEqual(code, 3)
        self.assertNotIn("private_", buf.getvalue())
        output = json.loads(buf.getvalue())
        self.assertEqual(output["status"], "awaiting_pairs")
        self.assertEqual(output["model_status"], "no_consensus")
        self.assertEqual(output["pooled_cells"]["paired"], 0)
        self.assertIsNone(output["pooled_cells"]["agreement"])
        self.assertIsNone(output["pooled_cells"]["kappa"])
        self.assertIsNone(output["pooled_cells"]["model_vs_consensus"]["precision"])

    def test_reordering_and_agreement(self):
        self.a.write_text("\ufeffcase,x,y,notes\na,1,0,free\nb,1,0,\nc,0,0,\nd,0,0,\n")
        self.b.write_text("case,y,x\nd,0,0\nc,0,0\nb,0,0\na,0,1\n")
        result = xai_blind.analyze(self.a, self.b)
        self.assertEqual(result["status"], "measured")
        row = result["by_label"]["x"]
        self.assertEqual(row["agreement"], .75)
        self.assertEqual(row["expected_agreement"], .5)
        self.assertEqual(row["kappa"], .5)
        self.assertEqual(result["by_label"]["y"]["agreement"], 1)
        self.assertIsNone(result["by_label"]["y"]["kappa"])
        self.assertEqual(result["kappa_undefined_labels"], 1)

    def test_abstentions_and_missing(self):
        self.a.write_text("case,x,y,uncertain\na,1,1,1\nb,1,,\nc,1,0,0\n")
        self.b.write_text("case,x,y,uncertain\na,1,1,\nb,1,0,\nc,1,0,\n")
        self.m.write_text("case,x,y,uncertain\na,1,1,\nb,1,1,1\nc,,1,\n")
        result = xai_blind.analyze(self.a, self.b, self.m)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["model_status"], "partial")
        self.assertEqual(result["coverage"]["reviewer_a"]["abstained_cases"], 1)
        overall = result["pooled_cells"]
        self.assertEqual(overall["paired_coverage"], .5)
        self.assertEqual(overall["abstained_either"], 2)
        self.assertEqual(overall["blank_without_abstention"], 1)
        model = overall["model_vs_consensus"]
        self.assertEqual(model["eligible"], 3)
        self.assertEqual(model["unscored_positives"], 2)
        self.assertEqual(model["abstained"], 1)
        self.assertEqual(model["blank"], 1)
        self.assertEqual(model["scored"], 1)
        self.assertEqual(model["precision"], 0)
        self.assertIsNone(model["recall"])

    def test_disagreements_excluded_from_precision_and_recall(self):
        self.a.write_text("case,x\na,1\nb,0\nc,0\nd,1\ne,1\nf,1\n")
        self.b.write_text("case,x\na,1\nb,0\nc,0\nd,1\ne,1\nf,0\n")
        self.m.write_text("case,x\na,1\nb,1\nc,0\nd,0\ne,0\nf,1\n")
        model = xai_blind.analyze(self.a, self.b, self.m)["by_label"]["x"]["model_vs_consensus"]
        self.assertEqual(model["eligible"], 5)
        self.assertEqual(model["precision_denominator"], 2)
        self.assertEqual(model["recall_denominator"], 3)
        self.assertEqual(model["precision"], .5)
        self.assertAlmostEqual(model["recall"], 1/3)
        self.m.write_text("case,x\na,\nb,\nc,\nd,\ne,\nf,\n")
        result = xai_blind.analyze(self.a, self.b, self.m)
        self.assertEqual(result["model_status"], "no_predictions")

    def test_explicit_fields(self):
        for path in (self.a, self.b):
            path.write_text("case,x,y,meta\na,1,0,comment\n")
        self.assertEqual(xai_blind.analyze(self.a, self.b, ignore=["meta"])["labels"], 2)
        self.assertEqual(xai_blind.analyze(self.a, self.b, fields=["x"])["labels"], 1)

    def test_example_marker_is_identity_even_with_explicit_fields(self):
        for path in (self.a, self.b, self.m):
            path.write_text("case,abc,is_example\na,1,true\nb,0,true\n")
        result = xai_blind.analyze(self.a, self.b, self.m, fields="abc")
        self.assertIs(result["is_example"], True)
        self.assertEqual(result["labels"], 1)
        for content in ("case,abc\na,1\nb,0\n",
                        "case,abc,is_example\na,1,true\nb,0,false\n",
                        "case,abc,is_example\na,1,false\nb,0,false\n",
                        "case,abc,is_example\n a,1,true\nb,0,true\n"):
            self.m.write_text(content)
            with self.subTest(content=content), self.assertRaises(ValueError):
                xai_blind.analyze(self.a, self.b, self.m, fields=["abc"])

    def test_completion_bounds_keep_unscored_consensus_separate_from_disagreements(self):
        self.a.write_text("case,x\na,1\nb,1\nc,0\nd,0\ne,1\n")
        self.b.write_text("case,x\na,1\nb,1\nc,0\nd,0\ne,0\n")
        self.m.write_text("case,x,uncertain\na,1,\nb,1,1\nc,0,\nd,,\ne,1,\n")
        result = xai_blind.analyze(self.a, self.b, self.m)
        self.assertIsNone(result["is_example"])
        m = result["pooled_cells"]["model_vs_consensus"]
        self.assertEqual(m["scored_fraction_of_all_cells"], 2/5)
        self.assertEqual(m["precision"], 1.0)
        self.assertEqual(m["recall"], 1.0)
        self.assertEqual(m["completion_bounds"]["precision_if_defined"], [.5, 1.])
        self.assertEqual(m["completion_bounds"]["recall"], [.5, 1.])

    def test_completion_bounds_match_all_small_completions(self):
        for tp, fp, fn, pos, neg in itertools.product(range(3), repeat=5):
            n = tp + fn + pos
            bounds = xai_blind._completion_bounds(tp, fp, pos, neg, n)
            precisions, recalls = [], []
            for extra_tp, extra_fp in itertools.product(range(pos+1), range(neg+1)):
                predicted = tp + fp + extra_tp + extra_fp
                if predicted:
                    precisions.append((tp + extra_tp) / predicted)
                if n:
                    recalls.append((tp + extra_tp) / n)
            self.assertEqual(bounds["precision_if_defined"],
                             [min(precisions), max(precisions)] if precisions else None)
            self.assertEqual(bounds["precision_may_be_undefined"], tp+fp == 0)
            self.assertEqual(bounds["recall"], [min(recalls), max(recalls)] if recalls else None)

    def test_reject_invalid_input(self):
        self.a.write_text("case,x\na,1\n")
        with self.assertRaises(ValueError):
            xai_blind.analyze(self.a, self.a)
        for content in ["case,x\na,1\na,0\n", "case,y\na,1\n", "case,x\nb,0\n",
                        "case,x\na,2\n", "case,x\na,0,1\n", "case,x,x\na,1,1\n",
                        "case,x\n", "case,x\n,1\n", "case,x,uncertain\na,1,true\n"]:
            self.b.write_text(content)
            with self.subTest(content=content), self.assertRaises(ValueError):
                xai_blind.analyze(self.a, self.b)


if __name__ == "__main__":
    unittest.main()
