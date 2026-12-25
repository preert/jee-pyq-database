"""Text layer reconstruction + OCR helpers for JEE PDFs."""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

import pymupdf

BOILERPLATE = [
    re.compile(r"JEEMain\d{4}", re.I),
    re.compile(r"JEEMainPreviousYearPaper", re.I),
    re.compile(r"^QuestionPaper\s*MathonGo$", re.I),
    re.compile(r"JointheMostRelevantTestSeries", re.I),
    re.compile(r"links\.mathongo\.com", re.I),
    re.compile(r"^ANSWERKEYS?$", re.I),
]


def strip_boilerplate(line: str) -> bool:
    """True if the line should be dropped (header/footer/ad)."""
    s = re.sub(r"\s+", "", line)
    return any(p.search(s) for p in BOILERPLATE)


def _join_words(words: list[tuple]) -> str:
    """Join (x0,y0,x1,y1,text) sorted by x into a line with gap-based spaces."""
    out = ""
    prev_x1 = None
    for w in words:
        if prev_x1 is not None:
            gap = w[0] - prev_x1
            if gap >= 1.6:
                out += " "
        out += w[4]
        prev_x1 = w[2]
    # attach punctuation that got a stray leading space
    out = re.sub(r"\s+([,.;:!?)\]%])", r"\1", out)
    out = re.sub(r"([(\[])\s+", r"\1", out)
    return out


def reading_order_lines(page: pymupdf.Page) -> list[tuple[float, str, float]]:
    """Reconstruct reading-order lines from the PDF text layer.

    Returns list of (y_center, line_text, x0). Words are grouped into visual
    rows with a FIXED tolerance so sub/superscripts and tall math glyphs join
    their base line without ever inflating the tolerance (which previously
    collapsed whole pages into one line). Rows sorted top-to-bottom. This
    fixes the broken span order of page.get_text('text') where trailing math
    spans are dumped at the end of the page.
    """
    words = page.get_text("words")
    # drop giant artifact boxes (full-page spans) and far off-canvas glyph
    # duplicates (e.g. stray minus signs at x=-1866) that wreck row grouping
    words = [w for w in words if (w[3] - w[1]) <= 60 and w[0] >= -5]
    ROW_TOL = 9.5   # sub/superscripts sit <=9pt off base line; real lines >=15pt apart
    rows: list[dict] = []
    for w in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        yc = (w[1] + w[3]) / 2
        target = None
        for row in rows:
            if abs(row["yc"] - yc) <= ROW_TOL:
                target = row
                break
        if target is None:
            rows.append({"yc": yc, "words": [w]})
        else:
            target["words"].append(w)
            n = len(target["words"])
            target["yc"] = (target["yc"] * (n - 1) + yc) / n
    lines: list[tuple[float, str, float]] = []
    for row in sorted(rows, key=lambda r: r["yc"]):
        ws = sorted(row["words"], key=lambda w: w[0])
        text = _join_words(ws)
        if text.strip():
            lines.append((row["yc"], text, ws[0][0]))
    return lines


def strip_page_boilerplate(lines: list[tuple[float, str, float]]):
    return [l for l in lines if not strip_boilerplate(l[1])]


# ---------------------------------------------------------------- OCR

def ocr_page(pix: pymupdf.Pixmap, psm: str = "6") -> tuple[str, float, list[tuple]]:
    """OCR a rendered page. Returns (text, avg_confidence, words[(x0,y0,x1,y1,text,conf)])."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        tmp = Path(f.name)
    try:
        pix.save(str(tmp))
        r = subprocess.run(
            ["tesseract", str(tmp), "stdout", "--psm", psm, "-l", "eng", "tsv"],
            capture_output=True, text=True, timeout=120,
        )
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    words: list[tuple] = []
    lines: dict[tuple, list] = {}
    confs: list[float] = []
    for i, row in enumerate(r.stdout.splitlines()):
        if i == 0:
            continue
        parts = row.split("\t")
        if len(parts) < 12:
            continue
        text = parts[11].strip()
        try:
            conf = float(parts[10])
        except ValueError:
            continue
        if not text or conf < 0:
            continue
        left, top, w, h = (int(parts[6]), int(parts[7]), int(parts[8]), int(parts[9]))
        words.append((left, top, left + w, top + h, text, conf))
        lines.setdefault((parts[0], parts[1], parts[2]), []).append(
            (left, top, left + w, top + h, text)
        )
        confs.append(conf)
    # rebuild text in reading order (tesseract psm 6 is already ordered)
    ordered: list[str] = []
    for key in sorted(lines.keys(), key=lambda k: (int(k[0]), int(k[1]), int(k[2]))):
        ordered.append(_join_words(sorted(lines[key], key=lambda w: w[0])))
    avg = sum(confs) / len(confs) if confs else 0.0
    return "\n".join(ordered), avg, words


def ocr_words_to_lines(ocr_words: list[tuple], dpi: int, page_height_pt: float):
    """Convert OCR pixel-space words to page-point rows: [(yc_pt, text, x0_pt)]."""
    scale = 72.0 / dpi
    rows: list[dict] = []
    for w in sorted(ocr_words, key=lambda w: (w[1] + w[3]) / 2):
        yc = (w[1] + w[3]) / 2 * scale
        target = None
        for row in rows:
            if abs(row["yc"] - yc) <= 5:
                target = row
                break
        if target is None:
            rows.append({"yc": yc, "words": [w]})
        else:
            target["words"].append(w)
            n = len(target["words"])
            target["yc"] = (target["yc"] * (n - 1) + yc) / n
    out = []
    for row in sorted(rows, key=lambda r: r["yc"]):
        ws = sorted(row["words"], key=lambda w: w[0])
        text = _join_words([(w[0] * scale, w[1] * scale, w[2] * scale, w[3] * scale, w[4]) for w in ws])
        if text.strip():
            out.append((row["yc"], text, ws[0][0] * scale))
    return out
