"""Citations are checked by where they point, not by whether the answer words appear."""
import unittest

from wapsi.retrieval import Index, cite, corpus


class CorpusLocators(unittest.TestCase):
    def test_both_sources_are_chunked_with_urls(self):
        passages = corpus()
        self.assertGreater(len(passages), 40)
        self.assertEqual({item.source for item in passages}, {"tat-2019.md", "ombudsman-2026.md"})
        self.assertTrue(all(item.locator and item.url.startswith("https://") for item in passages))

    def test_almost_no_passage_is_unlocated(self):
        passages = corpus()
        unlocated = [item for item in passages if item.locator == "opening"]
        self.assertLess(len(unlocated), 6, [item.text[:60] for item in unlocated])

    def test_scheme_passages_point_at_clauses_and_circular_at_paragraphs(self):
        passages = corpus()
        scheme = [item for item in passages if item.source == "ombudsman-2026.md"]
        circular = [item for item in passages if item.source == "tat-2019.md"]
        self.assertTrue(scheme and circular)
        self.assertGreaterEqual(sum(item.locator.startswith("clause ") for item in scheme), 0.5 * len(scheme))
        self.assertGreaterEqual(sum(item.locator.startswith("paragraph ") for item in circular), 8)
        # The circular's annex is its rule table, not a form to be avoided: only the Scheme's
        # complaint form is flagged, so an annex row can be cited when it answers the question.
        self.assertTrue(all(not item.form for item in circular))
        self.assertTrue(any(item.form for item in scheme))

    def test_annex_rows_and_items_are_distinguishable(self):
        rows = [item.locator for item in corpus() if item.locator.startswith("annex row ")]
        self.assertTrue(any("item b" in locator for locator in rows))
        self.assertGreaterEqual(len({locator.split(":")[0] for locator in rows}), 8)


class Citations(unittest.TestCase):
    def test_circular_annex_row_is_cited_over_the_paragraph_that_names_it(self):
        # The T+1 reversal timeline lives in the circular's annex table. The table used to be
        # flagged as a form, so cite() skipped it and answered with paragraph 2, which only
        # describes that failed transactions draw complaints and states no timeline at all:
        # a citation to the place that names the rule instead of the rule.
        answer = cite(
            "How long does a bank have to reverse a failed UPI transfer when the "
            "beneficiary account was not credited?"
        )
        self.assertTrue(answer["found"], answer)
        self.assertIn("annex row 4", answer["locator"])
        self.assertIn("item a", answer["locator"])
        self.assertIn("T + 1", answer["text"])

    def test_upi_merchant_deadline_cites_its_own_annex_row_item(self):
        answer = cite("how long does a bank have to reverse a UPI merchant payment")
        self.assertTrue(answer["found"], answer)
        self.assertIn("annex row 4", answer["locator"])
        self.assertIn("item b", answer["locator"])
        self.assertIn("T + 5", answer["text"])

    def test_upi_transfer_deadline_cites_row_4_item_a(self):
        answer = cite("UPI transfer beneficiary not credited auto reversal by beneficiary bank")
        self.assertTrue(answer["found"], answer)
        self.assertIn("annex row 4", answer["locator"])
        self.assertIn("item a", answer["locator"])
        self.assertIn("T + 1", answer["text"])

    def test_no_reply_ground_cites_clause_10_1_f(self):
        answer = cite("no reply from the bank how long before I can complain to the ombudsman")
        self.assertTrue(answer["found"], answer)
        self.assertEqual(answer["locator"].split(":")[0], "clause 10(1)(f)")
        self.assertIn("30 days", answer["text"])

    def test_filing_window_cites_clause_10_1_g(self):
        answer = cite("how many days do I have to file after the last reply")
        self.assertTrue(answer["found"], answer)
        self.assertEqual(answer["locator"].split(":")[0], "clause 10(1)(g)")
        self.assertIn("90 days", answer["text"])

    def test_consequential_loss_cites_the_scheme_not_the_complaint_form(self):
        answer = cite("maximum compensation for consequential loss")
        self.assertTrue(answer["found"], answer)
        self.assertEqual(answer["locator"].split(":")[0], "clause 8(3)")
        self.assertIn("30 lakh", answer["text"])

    def test_citation_carries_its_source_url(self):
        answer = cite("when does the 2026 ombudsman scheme come into force")
        self.assertTrue(answer["found"], answer)
        self.assertTrue(answer["url"].startswith("https://rbidocs.rbi.org.in"))
        self.assertIn("July 1, 2026", answer["text"])

    def test_questions_the_corpus_cannot_answer_are_refused(self):
        for question in ("what is the weather in Delhi", "who won the cricket match yesterday",
                         "best laptop under 50000", "how do I reset my phone", "recipe for biryani"):
            with self.subTest(question=question):
                answer = cite(question)
                self.assertFalse(answer["found"], answer)
                self.assertNotIn("locator", answer)

    def test_empty_question_is_refused(self):
        for bad in ("", "   ", None, 4):
            with self.assertRaises(ValueError):
                Index().search(bad)


if __name__ == "__main__":
    unittest.main()
