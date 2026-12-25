"""Repeat / near-duplicate question detection across all papers.

Three levels:
  exact   - identical normalized text (same question reprinted verbatim)
  template- same wording with different numbers (digits -> '#')
  fuzzy   - similarity >= threshold via difflib (paraphrased reprints)
Union-find clusters them; every question gets repeat_group / repeat_count /
repeat_type so the AI can query "how many times has this appeared".
"""
from __future__ import annotations

import difflib
import hashlib
import re
import string
from collections import defaultdict, Counter

PUNCT = string.punctuation + "\u2018\u2019\u201c\u201d\u2013\u2014"


def normalize(text: str) -> str:
    t = text.lower()
    t = re.sub(r"\s+", " ", t)
    t = "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in t)
    return re.sub(r" +", " ", t).strip()


def template_key(text: str) -> str:
    t = normalize(text)
    t = re.sub(r"\d+", "#", t)
    return t


# Generic JEE boilerplate that appears in hundreds of unrelated questions
# (esp. "Match List I with List II" whose real content lives in an image).
_BOILER = [
    re.compile(r"match\s*[-\u2010-\u2015]?\s*i\s*with\s*list\s*[-\u2010-\u2015]?\s*ii\.?", re.I),
    re.compile(r"choose the correct answer from the options given below", re.I),
    re.compile(r"choose the (correct|most appropriate) option", re.I),
    re.compile(r"select the correct answer", re.I),
    re.compile(r"the correct option is", re.I),
    re.compile(r"pick the (correct|best) option", re.I),
]
_OPTION_LINE = re.compile(r"^\s*\(\d\)[^\n]*$", re.M)
MIN_CONTENT = 40   # chars of real (discriminative) content required for repeats

# Base English/exam stopwords — always excluded from "content".
_STOP_BASE = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being", "of", "to",
    "in", "on", "and", "or", "which", "that", "this", "these", "those", "from", "with",
    "for", "by", "as", "at", "it", "its", "if", "then", "than", "not", "no", "can",
    "will", "would", "should", "may", "might", "do", "does", "did", "has", "have", "had",
    "choose", "correct", "option", "options", "answer", "answers", "given", "below",
    "following", "consider", "select", "pick", "best", "most", "appropriate", "true",
    "false", "statement", "statements", "correctly", "respectively", "equal", "value",
    "find", "finds", "finding", "calculate", "determine", "what", "when", "where",
    "how", "many", "much", "number", "total", "figure", "shown", "figure.show",
}


def build_stop(questions: list[dict]) -> set[str]:
    """Tokens appearing in >= max(30, 4%) of a subject's questions are boilerplate
    ('reaction', 'match', 'list', 'velocity'...) and carry no repeat signal."""
    stop = set(_STOP_BASE)
    by_subj: dict[str, Counter] = defaultdict(Counter)
    for q in questions:
        subj = q.get("subject", "?")
        for t in set(normalize(q.get("question_text") or "").split()):
            by_subj[subj][t] += 1
    for subj, df in by_subj.items():
        thresh = max(30, int(0.04 * sum(1 for q in questions if q.get("subject") == subj)))
        stop |= {t for t, c in df.items() if c >= thresh}
    return stop


def filter_tokens(text: str, stop: set[str]) -> str:
    """Keep only discriminative (rare) tokens, in order."""
    return " ".join(t for t in normalize(text or "").split() if t not in stop)


def content_text(text: str) -> str:
    """Strip universal boilerplate + option lines; what remains is real content."""
    t = text or ""
    for rx in _BOILER:
        t = rx.sub(" ", t)
    t = _OPTION_LINE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _same_paper(questions, a: int, b: int) -> bool:
    return questions[a].get("paper_id") == questions[b].get("paper_id")


def _hash(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]


class UnionFind:
    def __init__(self):
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def detect_repeats(questions: list[dict], fuzzy_threshold: float = 0.86,
                   max_candidates: int = 40) -> list[dict]:
    """Annotate questions in place with repeat_* fields; return group records."""
    stop = build_stop(questions)

    # ---- pass 1: exact + template hashes
    exact_map: dict[str, list[int]] = defaultdict(list)
    tmpl_map: dict[str, list[int]] = defaultdict(list)
    for i, q in enumerate(questions):
        n = normalize(q.get("question_text") or "")
        ct = content_text(q.get("question_text") or "")
        ftext = filter_tokens(ct, stop)       # discriminative words only
        q["_norm"] = n
        q["_ct"] = ct
        q["_f"] = ftext
        q["_tmpl"] = template_key(n)
        q["_ok"] = len(ftext) >= MIN_CONTENT
        if len(n) < 25:
            continue
        exact_map[_hash(n)].append(i)
        if q["_ok"]:
            tmpl_map[_hash(template_key(ftext))].append(i)  # template of discriminative content

    uf = UnionFind()
    pair_score: dict[tuple[int, int], float] = {}
    for idxs in exact_map.values():
        for a in idxs[1:]:
            uf.union(str(idxs[0]), str(a))
            pair_score[(min(idxs[0], a), max(idxs[0], a))] = 1.0
    for idxs in tmpl_map.values():
        for j in range(len(idxs)):
            for k in range(j + 1, len(idxs)):
                a, b = idxs[j], idxs[k]
                if _same_paper(questions, a, b):
                    continue
                # require the discriminative content to actually be similar
                fa, fb = questions[a]["_f"], questions[b]["_f"]
                if difflib.SequenceMatcher(None, fa, fb).ratio() < 0.72:
                    continue
                uf.union(str(a), str(b))
                pair_score.setdefault((min(a, b), max(a, b)), 0.97)

    # ---- pass 2: fuzzy within subject, comparing discriminative content
    by_subject: dict[str, list[int]] = defaultdict(list)
    for i, q in enumerate(questions):
        if len(q["_norm"]) >= 25 and q["_ok"]:
            by_subject[q.get("subject", "?")].append(i)

    for subj, idxs in by_subject.items():
        idxs.sort(key=lambda i: len(questions[i]["_f"]))
        for a_pos in range(len(idxs)):
            a = idxs[a_pos]
            na = questions[a]["_f"]            # compare discriminative content, not boilerplate
            la = len(na)
            if la < MIN_CONTENT:
                continue
            for b_pos in range(a_pos + 1, len(idxs)):
                b = idxs[b_pos]
                nb = questions[b]["_f"]
                lb = len(nb)
                if lb > la * 1.55:
                    break
                if lb < la * 0.65:
                    continue
                if uf.find(str(a)) == uf.find(str(b)):
                    continue
                if _same_paper(questions, a, b):
                    continue
                if difflib.SequenceMatcher(None, na, nb).quick_ratio() < fuzzy_threshold - 0.04:
                    continue
                r = difflib.SequenceMatcher(None, na, nb).ratio()
                if r >= fuzzy_threshold:
                    uf.union(str(a), str(b))
                    pair_score[(min(a, b), max(a, b))] = round(r, 3)

    # ---- build clusters
    clusters: dict[str, list[int]] = defaultdict(list)
    for i in range(len(questions)):
        clusters[uf.find(str(i))].append(i)

    groups: list[dict] = []
    gid = 0
    for root, members in clusters.items():
        if len(members) < 2:
            for i in members:
                questions[i].update(repeat_group=None, repeat_count=1,
                                    repeat_type=None, repeat_similar_to=[])
            continue
        gid += 1
        members.sort()
        rep = members[0]
        # type: exact if all identical, template if all same template, else fuzzy
        norms = {questions[i]["_norm"] for i in members}
        tmpls = {questions[i]["_tmpl"] for i in members}
        rtype = "exact" if len(norms) == 1 else ("template" if len(tmpls) == 1 else "fuzzy")
        sims = []
        for i in members:
            if i == rep:
                continue
            key = (min(i, rep), max(i, rep))
            sims.append({"question_id": questions[i].get("question_id"),
                         "score": pair_score.get(key, 0.9)})
        for i in members:
            questions[i].update(
                repeat_group=f"RG{gid:04d}",
                repeat_count=len(members),
                repeat_type=rtype,
                repeat_similar_to=[s for s in sims if s["question_id"] != questions[i].get("question_id")][:8],
            )
        groups.append({
            "group_id": f"RG{gid:04d}",
            "type": rtype,
            "size": len(members),
            "subject": questions[rep].get("subject"),
            "representative": questions[rep].get("question_id"),
            "members": [questions[i].get("question_id") for i in members],
            "papers": sorted({questions[i].get("paper_id") for i in members}),
            "years": sorted({questions[i].get("year") for i in members}),
            "sample_text": (questions[rep].get("question_text") or "")[:300],
        })
    groups.sort(key=lambda g: (-g["size"], g["group_id"]))
    for q in questions:
        for k in ("_norm", "_tmpl", "_ok", "_ct", "_f"):
            q.pop(k, None)
    return groups
