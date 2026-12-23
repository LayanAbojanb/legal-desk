"""BM25 retrieval with case isolation, a relevance threshold and document precedence."""
import math
import re
from dataclasses import dataclass
from typing import Literal

import numpy as np
from rank_bm25 import BM25Okapi

from backend.hebrew import expand, stem, tokenize
from backend.indexer import CaseChunk, KnowledgeBase, PublicChunk

MAX_CHUNKS = 4
# Share of the question's meaning (IDF-weighted) that a chunk must contain to count as evidence
MIN_COVERAGE = 0.4
# Contract boilerplate: present everywhere, so it says little about what is being asked
GENERIC = frozenset(stem(w) for w in ("הסכם", "חוזה", "לקוח", "צד", "צדדים", "שירות", "שירותים", "סעיף"))
GENERIC_WEIGHT = 0.3

MEETING = re.compile(r"פגיש|נפגש|יפגש|\bmeeting\b", re.IGNORECASE)
MEETING_WORDS = frozenset(stem(w) for w in (
    "מועד", "תאריך", "שעה", "קרובה", "הבאה", "לקוח", "קבועה", "מתוכננת", "נפגשים", "meeting"))
CASE_ID = re.compile(r"\b[A-Za-z]-\d+\b")
CLAUSE = re.compile(
    r"[?!;\n]+|\.(?!\d)|,?\s+ו(?=(?:מה|מהי|מהו|מתי|מי|כמה|האם|איך|איזה|איזו|אילו|היכן|איפה)\s)")

Status = Literal["binding", "superseded", "unsigned_draft", "public"]
RANK = {"binding": 0, "public": 0, "superseded": 1, "unsigned_draft": 2}


@dataclass(frozen=True)
class Evidence:
    chunk: CaseChunk | PublicChunk
    status: Status
    governed_by: CaseChunk | None = None  # the signed chunk that prevails over this one


def asks_about_meeting(question: str) -> bool:
    return bool(MEETING.search(question))


def split_clauses(question: str) -> list[list[str]]:
    """Search terms per sub-question, so an unrelated part does not hide a relevant one."""
    clauses = []
    for clause in CLAUSE.split(CASE_ID.sub(" ", question)):
        terms = tokenize(clause)
        if asks_about_meeting(clause):
            # Meeting details come only from the MCP tool, so they are not searched for
            terms = [t for t in terms if t not in MEETING_WORDS and not MEETING.search(t)]
        if terms:
            clauses.append(list(dict.fromkeys(terms)))
    return clauses


def amended_sections(chunk: CaseChunk) -> set[str]:
    """Sections of the earlier agreement that an amendment chunk says it changes."""
    if chunk.doc_type != "amendment":
        return set()
    in_title = re.findall(r"תיקון\s+ל?סעיף\s+(\d+(?:\.\d+)*)", chunk.title)
    in_text = re.findall(r"סעיף\s+(\d+(?:\.\d+)*)\s+(?:להסכם|לחוזה|בהסכם|בחוזה)", chunk.text)
    return set(in_title + in_text)


def supersedes(newer: CaseChunk, older: CaseChunk) -> bool:
    if not (newer.signed and older.signed and newer.case_id == older.case_id
            and newer.version > older.version):
        return False
    same_section = newer.doc_type == older.doc_type and newer.section == older.section
    return same_section or older.section in amended_sections(newer)


def classify(chunk: CaseChunk, case_chunks: list[CaseChunk]) -> Evidence:
    """Signed beats unsigned; among signed documents the latest version prevails (F3)."""
    if chunk.signed:
        newer = [c for c in case_chunks if supersedes(c, chunk)]
        if not newer:
            return Evidence(chunk, "binding")
        return Evidence(chunk, "superseded", max(newer, key=lambda c: c.version))
    signed = [c for c in case_chunks
              if c.signed and c.doc_type != "amendment" and c.section == chunk.section]
    if not signed:
        return Evidence(chunk, "unsigned_draft")
    base = classify(max(signed, key=lambda c: c.version), case_chunks)
    return Evidence(chunk, "unsigned_draft", base.governed_by or base.chunk)


class Collection:
    """BM25 index over one case in one scope. It never holds chunks of another case."""

    def __init__(self, chunks: list):
        self.chunks = chunks
        self._tokens = [tokenize(c.search_text) for c in chunks]
        self._sets = [set(t) for t in self._tokens]
        self._bm25 = BM25Okapi(self._tokens)

    def _weight(self, term: str) -> float:
        # An unknown word weighs as much as the rarest known one: it counts against a match,
        # but one unusual word cannot cancel an otherwise good match
        n = max(1, sum(1 for s in self._sets if s & expand(term)))
        idf = math.log(1 + (len(self._sets) - n + 0.5) / (n + 0.5))
        return idf * (GENERIC_WEIGHT if term in GENERIC else 1)

    def _known(self, term: str) -> bool:
        return any(s & expand(term) for s in self._sets)

    def search(self, terms: list[str]) -> list:
        # A number that is not in the documents is a premise of the question, not its topic
        terms = [t for t in terms if not t.isdigit() or self._known(t)]
        weights = {t: self._weight(t) for t in terms}
        total = sum(weights.values())
        if not total or all(t.isdigit() for t in terms):
            return []
        scores = self._bm25.get_scores(sorted(set().union(*(expand(t) for t in terms))))
        hits = []
        for i in np.argsort(-scores, kind="stable"):
            coverage = sum(w for t, w in weights.items() if self._sets[i] & expand(t)) / total
            if coverage >= MIN_COVERAGE:
                hits.append(self.chunks[i])
        return hits


class Retriever:
    def __init__(self, kb: KnowledgeBase):
        self._case = {cid: Collection([c for c in kb.case_chunks if c.case_id == cid])
                      for cid in kb.case_ids}
        self._public = {}
        for cid in kb.case_ids:
            chunks = [c for c in kb.public_chunks if c.case_id == cid]
            if chunks:
                self._public[cid] = Collection(chunks)

    def retrieve(self, case_id: str, scope: str, question: str) -> list[Evidence]:
        # Filtering by case happens here, before anything is scored (F2)
        collection = (self._case if scope == "case" else self._public).get(case_id)
        if collection is None:
            return []
        rankings = [collection.search(terms) for terms in split_clauses(question)]
        if scope == "public":
            return [Evidence(c, "public") for c in _interleave(rankings)[:MAX_CHUNKS]]

        selected: dict[str, Evidence] = {}
        for chunk in _interleave(rankings):
            evidence = classify(chunk, collection.chunks)
            # An outdated chunk is only sent together with the one that prevails over it
            group = [evidence]
            if evidence.governed_by:
                group.append(classify(evidence.governed_by, collection.chunks))
            new = {e.chunk.key: e for e in group if e.chunk.key not in selected}
            if len(selected) + len(new) <= MAX_CHUNKS:
                selected.update(new)
        return sorted(selected.values(), key=lambda e: (RANK[e.status], -e.chunk.version))


def _interleave(rankings: list[list]) -> list:
    """Takes the best hit of every sub-question first, then the second best, and so on."""
    merged = {}
    for position in range(max(map(len, rankings), default=0)):
        for ranking in rankings:
            if position < len(ranking):
                merged.setdefault(ranking[position].key, ranking[position])
    return list(merged.values())
