import unittest

from wapsi.retrieval import Index, cite, corpus

QUESTIONS = [
    ("how long does a bank have to reverse a UPI merchant payment", "T + 5"),
    ("UPI transfer beneficiary not credited auto reversal by beneficiary bank", "T + 1"),
    ("what is the compensation for each day of delay", "100"),
    ("when does the 2026 ombudsman scheme come into force", "July 1, 2026"),
    ("no reply from the bank how long before I can complain to the ombudsman", "30 days"),
    ("how many days do I have to file after the last reply", "90 days"),
    ("is the 2021 ombudsman scheme still used for new complaints", "stand repealed"),
    ("maximum compensation for consequential loss", "30 lakh"),
]


class Retrieval(unittest.TestCase):
    def test_corpus_has_located_passages_from_both_sources(self):
        passages = corpus()
        self.assertGreater(len(passages), 40)
        self.assertEqual({item.source for item in passages}, {"tat-2019.md", "ombudsman-2026.md"})
        self.assertTrue(all(item.locator and item.url.startswith("https://") for item in passages))

    def test_every_question_retrieves_the_answering_passage(self):
        index = Index()
        for question, expected in QUESTIONS:
            with self.subTest(question=question):
                results = index.search(question, 3)
                self.assertTrue(results)
                self.assertIn(expected, " ".join(item.text for item in results))

    def test_citation_returns_locator_and_source(self):
        answer = cite("how many days to file after the last reply")
        self.assertTrue(answer["found"])
        self.assertIn("clause", answer["locator"])
        self.assertTrue(answer["url"].startswith("https://rbidocs.rbi.org.in"))

    def test_empty_question_is_refused(self):
        for bad in ("", "   ", None, 4):
            with self.assertRaises(ValueError):
                Index().search(bad)
