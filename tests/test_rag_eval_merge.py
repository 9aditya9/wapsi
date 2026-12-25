"""evals/rag_eval.json records every retriever measured so far, not just this run's."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wapsi.agent import rag_eval


def stub_block(name, fn, cases=None):
    return {"retriever": name, "top1": 1, "top5": 1, "total": 1, "rows": []}


class MergeInsteadOfOverwrite(unittest.TestCase):
    def run_main(self, seeded, argv=("rag_eval",)):
        tmp = tempfile.mkdtemp()
        evals = Path(tmp, "evals")
        evals.mkdir()
        out = evals / "rag_eval.json"
        out.write_text(json.dumps(seeded))
        cwd = os.getcwd()
        os.chdir(tmp)
        try:
            with mock.patch.object(rag_eval, "score", side_effect=stub_block), \
                 mock.patch.object(sys, "argv", list(argv)), \
                 mock.patch("sys.stdout", new_callable=lambda: open(os.devnull, "w")):
                rag_eval.main()
        finally:
            os.chdir(cwd)
        return json.loads(out.read_text())

    def test_a_run_that_cannot_measure_every_row_refuses_to_write(self):
        seeded = {"bm25": {"retriever": "bm25", "top1": 0, "top5": 0, "total": 1, "rows": []},
                  "bm25_expanded": {"retriever": "bm25_expanded", "top1": 6, "top5": 6, "total": 6, "rows": []}}
        with self.assertRaises(SystemExit) as raised:
            self.run_main(seeded)
        self.assertEqual(raised.exception.code, 1)

    def test_drop_missing_removes_the_row_on_purpose(self):
        seeded = {"bm25": {"retriever": "bm25", "top1": 0, "top5": 0, "total": 1, "rows": []},
                  "bm25_expanded": {"retriever": "bm25_expanded", "top1": 6, "top5": 6, "total": 6, "rows": []}}
        written = self.run_main(seeded, argv=("rag_eval", "--drop-missing"))
        self.assertNotIn("bm25_expanded", written)
        self.assertEqual(written["bm25"]["top1"], 1)

    def test_rows_this_run_measured_are_updated_in_place(self):
        seeded = {"bm25": {"retriever": "bm25", "top1": 0, "top5": 0, "total": 1, "rows": []}}
        written = self.run_main(seeded)
        self.assertEqual(written["bm25"]["top1"], 1)
        # Every retriever the run can measure on any machine is present, and the seeded row
        # was replaced rather than kept. The model-backed rows are the ones it cannot measure.
        self.assertEqual(set(written), {
            "bm25", "bm25_paraphrase", "bm25_fine", "bm25_fine_paraphrase",
            "char_ngram", "char_ngram_paraphrase",
            "corpus_expansion", "corpus_expansion_paraphrase"})
