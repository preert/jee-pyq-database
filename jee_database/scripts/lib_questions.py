"""Question segmentation, option parsing, typing, answer keys, subject maps."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

QMARK = re.compile(r"\bQ\s?(\d{1,3})\s*[.:]?\s*")

# JEE Main 2024: 90 Q -> Physics 1-30, Chemistry 31-60, Maths 61-90
# JEE Main 2025: 75 Q -> Maths 1-25, Physics 26-50, Chemistry 51-75
LAYOUTS = {
    90: [("Physics", 1, 30), ("Chemistry", 31, 60), ("Mathematics", 61, 90)],
    75: [("Mathematics", 1, 25), ("Physics", 26, 50), ("Chemistry", 51, 75)],
}


def expected_questions(year: int) -> int:
    return 90 if year <= 2024 else 75


def subject_for(qn: int, total: int) -> tuple[str, int, str]:
    """Return (subject, local_number, section) for a global question number."""
    layout = LAYOUTS.get(total)
    if not layout:
        return "Unknown", qn, "?"
    for subj, lo, hi in layout:
        if lo <= qn <= hi:
            local = qn - lo + 1
            # Section A = first 20 (MCQ), Section B = rest (numerical)
            section = "A" if local <= 20 else "B"
            return subj, local, section
    return "Unknown", qn, "?"


def type_for(section: str) -> str:
    return "MCQ" if section == "A" else "Numerical"


# ---------------------------------------------------------------- markers

def _unpack(line: tuple) -> tuple[float, str, float]:
    """Accept (yc, text, x0) or (page, yc, text, x0)."""
    if len(line) == 4:
        return line[1], line[2], line[3]
    return line[0], line[1], line[2]


def find_markers(lines: list[tuple], x_max: float = 120) -> list[dict]:
    """Find Q<n>. markers that start a question (left margin only).

    lines: [(yc, text, x0)] or [(page, yc, text, x0)]
    Returns [{qn, yc, x0, index}] in reading order.
    """
    markers = []
    seen: set[int] = set()
    for i, line in enumerate(lines):
        yc, text, x0 = _unpack(line)
        m = QMARK.match(text.strip())
        if not m:
            # tolerate a few stray artifact chars before the marker ("−−Q89.Let")
            m = re.match(r"[^\w]{0,4}Q\s?(\d{1,3})\s*[.:]", text.strip())
            if not m:
                continue
        if x0 > x_max:
            continue
        qn = int(m.group(1))
        if qn in seen:
            continue
        # must look like a real question start: marker near start of line
        if m.start() > 4:
            continue
        seen.add(qn)
        markers.append({"qn": qn, "yc": yc, "x0": x0, "index": i})
    return markers


def split_questions(lines, markers) -> dict[int, str]:
    """Split lines into {qn: question_text} using marker positions."""
    out: dict[int, str] = {}
    texts_all = [_unpack(l)[1] for l in lines]
    for j, mk in enumerate(markers):
        start = mk["index"]
        end = markers[j + 1]["index"] if j + 1 < len(markers) else len(lines)
        chunk = texts_all[start:end]
        # first line: strip the "Q12." prefix
        first = chunk[0]
        first = QMARK.sub("", first, count=1).strip() if QMARK.match(first.strip()) else first
        texts = [first] + list(chunk[1:])
        body = "\n".join(t for t in texts if t.strip())
        out[mk["qn"]] = body.strip()
    return out


# ---------------------------------------------------------------- options

OPT = re.compile(r"\((\d)\)\s*")


def parse_options(text: str) -> tuple[str, dict[str, str], int]:
    """Split a question body into (stem, {label: option_text}, n_options_found).

    Handles both MCQ with textual options and MCQ whose option text is empty
    (diagram options rendered as images) - those come back as ''.
    """
    matches = [m for m in OPT.finditer(text)]
    # keep only a clean ascending run 1..4 (or 1..n)
    runs: list[list] = []
    cur: list = []
    expect = 1
    for m in matches:
        n = int(m.group(1))
        if n == expect:
            cur.append(m)
            expect += 1
        elif n == 1:
            if cur:
                runs.append(cur)
            cur = [m]
            expect = 2
    if cur:
        runs.append(cur)
    if not runs:
        return text.strip(), {}, 0
    run = max(runs, key=len)
    if len(run) < 2:
        return text.strip(), {}, 0
    stem = text[: run[0].start()].strip()
    opts: dict[str, str] = {}
    for i, m in enumerate(run):
        label = str(i + 1)
        end = run[i + 1].start() if i + 1 < len(run) else len(text)
        opts[label] = text[m.end():end].strip()
    return stem, opts, len(run)


BLANK = re.compile(r"_{3,}|is\s*_{2,}|:\s*_{2,}|____")


def looks_numerical(text: str) -> bool:
    """Heuristic: fill-in-the-blank style (no (1)..(4) option run)."""
    _, opts, n = parse_options(text)
    if n >= 2:
        return False
    return bool(BLANK.search(text)) or n < 2


# ---------------------------------------------------------------- answers

def parse_answer_key(text: str) -> dict[int, str]:
    """Strict sequential parse of the ANSWER KEYS block. Verified 27/27 papers."""
    m = re.search(r"ANSWER\s+KEYS?\s*", text, re.I)
    if not m:
        return {}
    tail = text[m.end():]
    answers: dict[int, str] = {}
    expect = 1
    for mm in re.finditer(r"(\d+)\s*\.\s*\(([^)]{1,20})\)", tail):
        n = int(mm.group(1))
        if n == expect:
            answers[n] = mm.group(2).strip()
            expect += 1
        elif n < expect:
            continue
        else:
            break
    return answers


# ---------------------------------------------------------------- filenames

MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
          "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}


def parse_filename(name: str) -> dict | None:
    """'JEE Main 2024 (04 Apr Shift 1) ... - MathonGo.pdf' -> metadata dict."""
    m = re.search(r"JEE\s+Main\s+(\d{4})\s*\((\d{2})\s+([A-Za-z]{3})\s+Shift\s+(\d)\)", name)
    if not m:
        return None
    year = int(m.group(1))
    day = int(m.group(2))
    mon = MONTHS.get(m.group(3).title(), 0)
    shift = int(m.group(4))
    date = f"{year:04d}-{mon:02d}-{day:02d}"
    return {
        "paper_id": f"JEE_MAIN_{year}_{mon:02d}-{day:02d}_SHIFT{shift}",
        "exam": "JEE Main",
        "year": year,
        "date": date,
        "month": mon,
        "day": day,
        "shift": shift,
        "session": "January" if mon == 1 else "April",
        "source": "MathonGo",
        "filename": name,
    }
