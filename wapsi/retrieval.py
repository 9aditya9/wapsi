"""Cite passages from the local RBI texts. Retrieval only: no model, no network.

Locators name the place a reader would look: a numbered clause of the Scheme, a
numbered paragraph of the 2019 circular, a row and item of its annex table, or a
numbered paragraph of the Scheme's complaint form. The Scheme text is cited in
preference to the complaint form, which only restates it. The 2019 circular's
annex is not a form: it is the table that holds the T+1 and T+5 timelines, so its
rows are ordinary rule passages.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

CORPUS = Path(__file__).resolve().parents[1] / "rules" / "corpus"
SOURCES = {
    "tat-2019.md": "https://www.rbi.org.in/commonman/Upload/English/Notification/PDFs/NT6720092019.pdf",
    "ombudsman-2026.md": "https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf",
}
TOKEN = re.compile(r"[a-z0-9]+")
STOP = frozenset("""a about after again against all also an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further had has have having he her
here hers him his how i if in into is it its just me more most much my no nor not now of off on once only or other our
out over own same she should so some such than that the their them then there these they this those through to too under
until up very was we were what when where which while who whom why will with within would you your""".split())
MD_HEADING = re.compile(r"^\s*#{1,6}\s+(.+?)\s*$")
BOLD_HEADING = re.compile(r"^\s*\*{2}\s*(\d{1,2})\.\s+(.+?)\s*\*{2}\s*$")
PLAIN_NUMBER = re.compile(r"^\s*(\d{1,2})\.\s+(.+)$")
SUBCLAUSE = re.compile(r"^\s*\((\d{1,2})\)\s")
SUBITEM = re.compile(r"^\s*\(([a-z])\)\s")
ANNEX_ROW = re.compile(r"^\|\s*\*{0,2}\s*(\d{1,2})\s*\*{0,2}\s*\|\s*\*{0,2}\s*(.+?)\s*\*{0,2}\s*\|")
ROW_ITEM = re.compile(r"^\|\s*([a-z])\s*\|")
ANNEX_MARK = re.compile(r"^\s*(?:#{1,6}\s*)?\*{0,2}\s*(?:Complaint Form|Annex)\s*\*{0,2}\s*$", re.IGNORECASE)
TAT_ANNEX = re.compile(r"^\s*\*{2}\s*Annex\s*\*{2}\s*$", re.IGNORECASE)
# A citation below this BM25 score is not evidence of anything.
MIN_SCORE = 3.0
# A passage must answer at least this share of the question's distinct terms.
MIN_COVERAGE_SHARE = 0.3
# The Scheme's complaint form restates the Scheme; a form passage must beat the Scheme clearly to win.
FORM_MARGIN = 1.25


@dataclass(frozen=True)
class Passage:
    source: str
    locator: str
    text: str
    url: str
    form: bool = False


def tokens(value: str) -> list[str]:
    """Content terms, lightly stemmed so reverse and reversal are the same term."""
    words = []
    for word in TOKEN.findall(value.casefold()):
        if word in STOP or len(word) < 2:
            continue
        words.append(word[:6] if len(word) > 5 else word)
    return words


def chunk(name: str, document: str) -> list[Passage]:
    scheme = name == "ombudsman-2026.md"
    passages: list[Passage] = []
    heading = ""
    subhead = ""
    number = ""
    subclause = ""
    subitem = ""
    table_row = ""
    row_title = ""
    in_annex = False
    buffer: list[str] = []

    def where() -> str:
        if table_row:
            return table_row
        if in_annex:
            if number:
                return f"annex form para {number}" + (f": {subhead[:60]}" if subhead else "")
            return f"annex form" + (f": {subhead[:60]}" if subhead else "")
        if not number:
            return f"opening" if not heading else heading
        base = f"clause {number}" if scheme else f"paragraph {number}"
        if scheme and subclause:
            base += f"({subclause})"
            if subitem:
                base += f"({subitem})"
        return base + (f": {heading[:70]}" if heading else "")

    def flush():
        body = " ".join(part.strip() for part in buffer if part.strip())
        buffer.clear()
        if body and row_title and " item " in table_row:
            body = f"{row_title}. {body}"
        if len(tokens(body)) >= 4:
            # Only the Scheme's annex is the complaint form, which restates the Scheme and must
            # not outrank it. The 2019 circular's annex is the rule table: T+1 and T+5 live in
            # its rows, so flagging them as a form to be avoided made a citation skip the
            # passage that answers an annex-row question.
            passages.append(Passage(name, where(), body, SOURCES[name], form=in_annex and scheme))

    for line in document.splitlines():
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped.startswith("|"):
            flush()
            match = ANNEX_ROW.match(stripped)
            if match:
                table_row = f"annex row {match.group(1)} ({match.group(2)[:40]})"
                row_title = match.group(2)
                subitem = ""
            else:
                item = ROW_ITEM.match(stripped)
                if item and table_row:
                    table_row = table_row.split(" item ")[0] + f" item {item.group(1)}"
            buffer.append(stripped.strip("| "))
            continue
        if (TAT_ANNEX.match(stripped) if not scheme else ANNEX_MARK.match(stripped)):
            flush()
            in_annex = True
            heading = subhead = number = subclause = subitem = table_row = ""
            continue
        md = MD_HEADING.match(stripped)
        if md:
            flush()
            title = md.group(1)
            if title.upper().startswith(("CHAPTER", "PART", "ANNEX", "COMPLAINT FORM")) or len(tokens(title)) < 2:
                subhead = ""
            else:
                subhead = title
            if not in_annex:
                heading = title if not heading else heading
            continue
        bold = BOLD_HEADING.match(stripped)
        plain = PLAIN_NUMBER.match(stripped) if not bold else None
        if bold or (plain and not stripped.startswith("|")):
            number = (bold or plain).group(1)
            title = (bold or plain).group(2)
            if not in_annex:
                flush()
                heading = title.rstrip("*").strip()
                subclause = subitem = table_row = ""
                buffer.append(title)
                continue
            flush()
            buffer.append(title)
            continue
        if scheme and not in_annex:
            sub = SUBCLAUSE.match(stripped)
            if sub:
                flush()
                subclause, subitem = sub.group(1), ""
            else:
                item = SUBITEM.match(stripped)
                if item and subclause:
                    flush()
                    subitem = item.group(1)
        buffer.append(stripped)
    flush()
    return passages


def corpus() -> list[Passage]:
    passages: list[Passage] = []
    for name in sorted(SOURCES):
        passages.extend(chunk(name, (CORPUS / name).read_text(encoding="utf-8")))
    return passages


class Index:
    """Small BM25 index over the local corpus; deterministic and offline."""

    def __init__(self, passages: list[Passage] | None = None, k1: float = 1.4, b: float = 0.75):
        self.passages = passages if passages is not None else corpus()
        self.k1, self.b = k1, b
        self.terms = [Counter(tokens(item.text)) for item in self.passages]
        self.lengths = [sum(row.values()) for row in self.terms]
        self.average = sum(self.lengths) / max(1, len(self.lengths))
        self.frequency = Counter(term for row in self.terms for term in row)

    def search_scored(self, query: str, limit: int = 3) -> list[tuple[float, Passage]]:
        """Rank by how much of the question a passage answers, then by BM25 score."""
        if not isinstance(query, str) or not query.strip() or limit < 1:
            raise ValueError("Ask a non-empty question")
        wanted = tokens(query)
        if not wanted:
            raise ValueError("Ask a question with words in it")
        total = len(self.passages)
        distinct = set(wanted)
        def idf_of(term: str) -> float:
            return math.log(1 + (total - self.frequency[term] + 0.5) / (self.frequency[term] + 0.5))
        weight = {term: idf_of(term) for term in distinct}
        asked = sum(weight.values()) or 1.0
        scored = []
        for position, row in enumerate(self.terms):
            matched = distinct & row.keys()
            coverage = sum(weight[term] for term in matched) / asked
            score = 0.0
            for term in wanted:
                if term not in row:
                    continue
                df = self.frequency[term]
                idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
                norm = row[term] + self.k1 * (1 - self.b + self.b * self.lengths[position] / self.average)
                score += idf * row[term] * (self.k1 + 1) / norm
            if score:
                scored.append((coverage, score, position))
        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        return [(score, self.passages[position]) for _, score, position in scored[:limit]]

    def search(self, query: str, limit: int = 3) -> list[Passage]:
        return [item for _, item in self.search_scored(query, limit)]


def coverage_of(question: str, passage: Passage) -> float:
    """Share of the question answered, weighting rare terms above common ones."""
    index = Index()
    wanted = set(tokens(question))
    if not wanted:
        return 0.0
    def idf_of(term: str) -> float:
        df = index.frequency[term]
        return math.log(1 + (len(index.passages) - df + 0.5) / (df + 0.5))
    asked = sum(idf_of(term) for term in wanted)
    matched = wanted & set(tokens(passage.text))
    return round(sum(idf_of(term) for term in matched) / (asked or 1.0), 3)


def best(question: str) -> tuple[float, Passage] | None:
    ranked = Index().search_scored(question, 8)
    if not ranked:
        return None
    top_score, top = ranked[0]
    if not top.form:
        return top_score, top
    for score, item in ranked:
        if not item.form and coverage_of(question, item) >= MIN_COVERAGE_SHARE:
            return score, item
    return top_score, top


POINTER = re.compile(r"as indicated in clause (\d{1,2})(?:\((\d{1,2})\))?")


def follow(item: Passage, index: Index) -> Passage:
    """A passage that only points at another clause is not the citation; follow it once."""
    pointer = POINTER.search(item.text)
    if not pointer:
        return item
    wanted = f"clause {pointer.group(1)}" + (f"({pointer.group(2)})" if pointer.group(2) else "")
    for candidate in index.passages:
        if candidate.locator.split(":")[0] == wanted and not candidate.form:
            return candidate
    return item


def with_neighbours(item: Passage, index: Index) -> Passage:
    """A citation includes the sub-paragraph either side of it, inside the same clause.

    Sub-paragraphs are written as a sequence and an answer often runs across the boundary:
    clause 20(1) repeals the 2021 scheme, clause 20(2) says which complaints stay under it.
    Retrieved alone, 20(2) ranks first on "is the 2021 scheme still used for new complaints"
    and does not contain the words that answer it. Citing the passage with its neighbours
    keeps the locator a person can find and puts the answer in front of them.
    """
    key = item.locator.split(":")[0]
    clause = key.split("(")[0]
    group = [candidate for candidate in index.passages
             if candidate.source == item.source
             and candidate.locator.split(":")[0].split("(")[0] == clause]
    if len(group) <= 1 or item not in group:
        return item
    position = group.index(item)
    window = group[max(0, position - 1):position + 2]
    return Passage(item.source, key, " ".join(part.text for part in window), item.url, item.form)


def cite(question: str, floor: float | None = None) -> dict:
    """Return the single best-supported passage and its locator, or nothing.

    Below MIN_SCORE no clause is returned: no answer is better than the wrong clause.

    `floor` moves the coverage floor for one call and exists so the floor's cost can be
    measured by moving it (see wapsi/agent/floor_sweep.py) instead of by editing a constant.
    Callers that do not pass it get MIN_COVERAGE_SHARE, which is what the product uses.
    """
    floor = MIN_COVERAGE_SHARE if floor is None else floor
    found = best(question)
    if found is None:
        return {"found": False, "reason": "no passage shares terms with the question"}
    score, item = found
    index = Index()
    item = follow(item, index)
    # The coverage gate measures the passage that was ranked and followed, not the window
    # shown to the reader: the neighbours are added for display, and measuring the floor on
    # them lets a weak passage pass on text it never ranked for.
    share = coverage_of(question, item)
    item = with_neighbours(item, index)
    if share < floor:
        return {"found": False, "reason": "the best passage answers too little of the question",
                "score": round(score, 2), "coverage": share}
    if score < MIN_SCORE:
        return {"found": False, "reason": "best passage is below the relevance floor", "score": round(score, 2)}
    return {"found": True, "locator": item.locator, "source": item.source, "url": item.url,
            "text": item.text, "score": round(score, 2)}
