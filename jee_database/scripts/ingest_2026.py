#!/usr/bin/env python3
"""Incremental ingestion of the 2026 WhatsApp JEE papers into the existing JEE DB.

Merges new papers/questions into data/questions.jsonl + data/papers.json,
generates crops and diagram variants, then refreshes repeats, summary,
SQLite DB and site/data.js using the project's existing scripts.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import pymupdf
from PIL import Image

ROOT = Path("/Users/sandipkumarpatel/Study/JEE AI")
OUT = ROOT / "jee_database"
DATA = OUT / "data"
SCRIPTS = OUT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lib_diagrams as LD      # noqa: E402
import lib_questions as LQ     # noqa: E402
import lib_syllabus as LS      # noqa: E402
from build_database import build_site_payload, write_db, export_jsonl  # noqa: E402

BASE = Path("/Users/sandipkumarpatel/Downloads/WhatsApp Chat - \u200eYou (1)")
DIAG_DIR = OUT / "diagrams"
CROP_DIR = OUT / "crops"

BOILER = re.compile(
    r"(^\s*ALLEN\s*$|Narayana IIT Academy|Page\. No\.|JEE \(Main\)-2026|"
    r"^\s*-\s*\d+\s*-\s*$|MEMORY BASED QUESTIONS|TEST PAPER WITH SOLUTION|"
    r"MAX\.MARKS|Max\. Marks|^\s*SECTION\s*[-–]\s*[AB]|Multiple Choice Questions|Numerical Value Type Questions|Numerical based questions|The answer to each question|should be rounded-off|"
    r"Choose the correct answer|^\s*TIME\s*:|^\s*Sec:|^\s*DT:|GTM\s*[-–]?\s*12|"
    r"KEY SHEET|^\s*HINTS\s*$|^\s*(PHYSICS|CHEMISTRY|MATHEMATICS)\s*$|"
    r"^\s*Maximum Marks|^\s*Time\s*:\s*3)",
    re.I,
)
MARKER = re.compile(r"^\s*(\d{1,2})\.(?!\d)(.*)$")
CUT = re.compile(r"(?m)^\s*(?:Ans\.?|Answer)\b|^\s*Sol\.", re.I)
ANS = re.compile(r"(?:Ans\.|Answer|Ans)\s*[\(\[]?\s*([^\)\]\n]{1,32})", re.I)
OPT1 = re.compile(r"(?m)^\s*([1-4])\)\s*")
NUM = re.compile(r"(-?\d+(?:\.\d+)?)")

# ---------------------------------------------------------------- paper specs
# Each source: (relative path under BASE, subject, key_mode)
# key_mode: 'inline' (Ans. inside PDF), 'key:<n>' (answer from key sheet dict)
SPECS = [
    {
        "paper_id": "JEE_MAIN_2026_01-21_SHIFT1",
        "exam": "JEE Main", "year": 2026, "date": "2026-01-21", "month": 1, "day": 21,
        "shift": 1, "session": "January", "source": "JEE Main 2026 (Answers & Solutions)",
        "filename": "Answers&Solutions_JEE(Main)-2026_Ph-1 (21-01-2026) Morning - PCM",
        "sources": [
            ("cleaned_ink_saver/00000007-Answers&Solutions_JEE(Main)-2026_Ph-1_physics_(21-01-2026)_Mor.pdf", "Physics", "inline"),
            ("cleaned_ink_saver/00000008-Answers&Solutions_JEE(Main)-2026_Ph-1_chemistry_(21-01-2026)_Mor.pdf", "Chemistry", "inline"),
            ("cleaned_ink_saver/00000009-Answers&Solutions_JEE(Main)-2026_Ph-1_math_(21-01-2026)_Mor.pdf", "Mathematics", "inline"),
        ],
        "key_pdf": None, "errata": None,
    },
    {
        "paper_id": "JEE_MAIN_2026_01-21_SHIFT1_ALLEN",
        "exam": "JEE Main", "year": 2026, "date": "2026-01-21", "month": 1, "day": 21,
        "shift": 1, "session": "January", "source": "ALLEN (Memory Based)",
        "filename": "ALLEN Memory Based Questions JEE-Main 21 Jan 2026 Morning - PCM",
        "sources": [
            ("cleaned_allen/00000011-original.pdf", "Physics", "inline"),
            ("cleaned_allen/00000010-original.pdf", "Chemistry", "inline"),
            ("cleaned_allen/00000012-original.pdf", "Mathematics", "inline"),
        ],
        "key_pdf": None, "errata": None,
    },
    {
        "paper_id": "JEE_MAIN_2026_01-22_SHIFT1_ALLEN",
        "exam": "JEE Main", "year": 2026, "date": "2026-01-22", "month": 1, "day": 22,
        "shift": 1, "session": "January", "source": "ALLEN (Memory Based)",
        "filename": "ALLEN Memory Based Questions JEE-Main 22 Jan 2026 Morning - PCM",
        "sources": [
            ("cleaned_allen/00000013-original.pdf", "Physics", "inline"),
            ("cleaned_allen/00000014-original.pdf", "Chemistry", "inline"),
            ("cleaned_allen/00000015-original.pdf", "Mathematics", "inline"),
        ],
        "key_pdf": None, "errata": None,
    },
    {
        "paper_id": "JEE_MAIN_2026_01-23_SHIFT1_ALLEN",
        "exam": "JEE Main", "year": 2026, "date": "2026-01-23", "month": 1, "day": 23,
        "shift": 1, "session": "January", "source": "ALLEN (Memory Based)",
        "filename": "ALLEN Memory Based Questions JEE-Main 23 Jan 2026 Morning - Physics & Maths",
        "sources": [
            ("cleaned_allen/00000029-23-1-2026 Phy Shift 1.pdf", "Physics", "inline"),
            ("cleaned_allen/00000030-23 Jan 2026 Shift 1.pdf", "Mathematics", "inline"),
        ],
        "key_pdf": None, "errata": None,
    },
    {
        "paper_id": "JEE_MAIN_2026_01-23_SHIFT2_ALLEN",
        "exam": "JEE Main", "year": 2026, "date": "2026-01-23", "month": 1, "day": 23,
        "shift": 2, "session": "January", "source": "ALLEN (Memory Based)",
        "filename": "ALLEN Memory Based Questions JEE-Main 23 Jan 2026 Evening - Physics",
        "sources": [
            ("cleaned_allen/00000032-23 Jan Phy Shift 2.pdf", "Physics", "inline"),
        ],
        "key_pdf": None, "errata": None,
    },
    {
        "paper_id": "GTM12_MODEL_TEST_2026_01-08",
        "exam": "GTM-12 Model Test", "year": 2026, "date": "2026-01-08", "month": 1, "day": 8,
        "shift": 0, "session": "January", "source": "Narayana IIT Academy (GTM-12)",
        "filename": "GTM-12 JEE Main Model Test 08-01-2026 PCM with Key & Solutions",
        "sources": [
            ("cleaned_ink_saver/00000004-REVISED _ 08 01 2026__SR STAR - A & APEX, ALL IITS _Jee Main MODEL_GTM-12 _QP FINAL.pdf", "GTM", "key"),
        ],
        "key_pdf": "cleaned_ink_saver/00000006-REVISED _ 08 01 2026__SR STAR - A & APEX, ALL IITS _Jee Main MODEL_GTM-12 __KEY & SOL FINAL.pdf",
        "errata": "cleaned_ink_saver/00000005-ERRATA _ 08 01 2026__SR STAR - A & APEX, ALL IITS _GTM-12.pdf",
    },
]


def clean_text(text: str) -> str:
    lines = []
    for ln in text.splitlines():
        if BOILER.search(ln):
            continue
        lines.append(ln.rstrip())
    return "\n".join(lines)


def parse_key_sheet(pdf_path: Path) -> dict[int, str]:
    """GTM-12 KEY SHEET page 1: alternating rows of question numbers and answers."""
    doc = pymupdf.open(str(pdf_path))
    text = doc[0].get_text("text")
    doc.close()
    nums = re.findall(r"(?m)^\s*(\d{2})\s*$", text)
    # first 75 two-digit numbers: 3 groups of 25 (10+10+5) question numbers, then answers
    ans: dict[int, str] = {}
    # Structure per subject: 10 qnums, 10 answers, 10 qnums, 10 answers, 5 qnums, 5 answers
    tokens = [int(x) for x in re.findall(r"(?m)^\s*(\d{1,4})\s*$", text)]
    # locate blocks around subject headers
    for m in re.finditer(r"(?m)^\s*(PHYSICS|CHEMISTRY|MATHEMATICS)\s*$", text):
        tail = text[m.end():]
        stop = re.search(r"(?m)^\s*(PHYSICS|CHEMISTRY|MATHEMATICS)\s*$", tail)
        block = tail[:stop.start()] if stop else tail
        vals = [int(x) for x in re.findall(r"(?m)^\s*(\d{1,4})\s*$", block)]
        # pairs: 10 qnums + 10 ans, 10 qnums + 10 ans, 5 qnums + 5 ans
        pos = 0
        for cnt in (10, 10, 5):
            if pos + 2 * cnt > len(vals):
                break
            qs, aa = vals[pos:pos + cnt], vals[pos + cnt:pos + 2 * cnt]
            for q, a in zip(qs, aa):
                ans[q] = str(a)
            pos += 2 * cnt
    return ans


def find_marker_y(page: pymupdf.Page, qn: int, min_y: float = 0) -> float | None:
    hits = []
    for pat in (f"{qn}.", f"{qn} ."):
        for r in page.search_for(pat):
            if r.x0 < page.rect.width * 0.65 and r.y0 >= min_y - 2:
                hits.append(r.y0)
    return min(hits) if hits else None


def parse_source(pdf_path: Path, subject: str, expect_max: int):
    """Return list of {local_qn, body, answer_raw, p0, y0, p1, y1}."""
    doc = pymupdf.open(str(pdf_path))
    raw_lines = []  # (page_no, text)
    for p in doc:
        for ln in clean_text(p.get_text("text")).splitlines():
            if ln.strip():
                raw_lines.append((p.number + 1, ln))
    # 2026 answer-key PDFs print blank "17." "18." ... stub markers for
    # diagram-only questions. Drop empty marker lines not followed by question text.
    lines = []
    stub_nums = set()
    for i, (pno, ln) in enumerate(raw_lines):
        m = MARKER.match(ln)
        if m and not m.group(2).strip():
            nxt = raw_lines[i + 1][1] if i + 1 < len(raw_lines) else ""
            if not nxt.strip() or MARKER.match(nxt) or BOILER.search(nxt):
                stub_nums.add(int(m.group(1)))
                continue
        lines.append((pno, ln))
    # sequential markers (jumping over known stub question numbers)
    found = []
    expect = 1
    for idx, (pno, ln) in enumerate(lines):
        m = MARKER.match(ln)
        if not m:
            continue
        qn = int(m.group(1))
        if qn == expect and qn <= expect_max:
            found.append((qn, idx, pno))
            expect = qn + 1
        elif qn > expect and qn <= expect_max and all(k in stub_nums for k in range(expect, qn)):
            found.append((qn, idx, pno))
            expect = qn + 1
    out = []
    for j, (qn, idx, pno) in enumerate(found):
        end_idx = found[j + 1][1] if j + 1 < len(found) else len(lines)
        seg = lines[idx:end_idx]
        # cut at first answer/solution line
        cut_at = len(seg)
        for k, (_, s) in enumerate(seg):
            if k > 0 and CUT.search(s):
                cut_at = k
                break
        body_lines = [s for _, s in seg[:cut_at]]
        first = MARKER.sub("", body_lines[0], count=1).strip() if body_lines else ""
        body = "\n".join([first] + body_lines[1:]).strip()
        # collapse duplicate marker prefix such as "21. 21. A satellite..."
        body = re.sub(r"^(\d{1,2})\.\s+\1\.\s+", "", body)
        tail = "\n".join(s for _, s in seg[cut_at:])
        am = ANS.search(tail)
        ans_raw = am.group(1).strip() if am else None

        # span from marker y to next marker y (or first Sol./Ans. y)
        y0 = find_marker_y(doc[pno - 1], qn)
        if y0 is None:
            y0 = 40.0
        else:
            # stub marker on its own line: take the second (real) occurrence
            for r in doc[pno - 1].search_for(f"{qn}."):
                if r.x0 < doc[pno - 1].rect.width * 0.65 and r.y0 > y0 + 2:
                    y0 = r.y0
                    break
        end_pno = found[j + 1][2] if j + 1 < len(found) else len(doc)
        y1 = None
        if end_pno == pno and j + 1 < len(found):
            y1 = find_marker_y(doc[pno - 1], found[j + 1][0], min_y=y0 + 5)
        if y1 is None:
            sol_hits = doc[pno - 1].search_for("Sol.")
            below = [r.y0 for r in sol_hits if r.y0 > y0 + 5]
            y1 = min(below) if below else doc[pno - 1].rect.height - 10
        out.append({"local_qn": qn, "body": body, "answer_raw": ans_raw,
                    "p0": pno, "y0": y0, "p1": end_pno, "y1": y1})
    doc.close()
    return out


def normalize_answer(ans_raw, qtype: str) -> str | None:
    if not ans_raw:
        return None
    s = ans_raw.strip()
    if qtype == "MCQ":
        m = re.match(r"^([1-4])\b", s)
        if m:
            return m.group(1)
        m = re.match(r"^([A-D])\b", s, re.I)
        return str("ABCD".index(m.group(1).upper()) + 1) if m else None
    if re.search(r"round off|decimals|nearest integer", s, re.I):
        return None
    m = NUM.search(s)
    return m.group(1) if m else None


def make_crop(doc, sp, paper_id: str, qn: int) -> str | None:
    try:
        parts = []
        for p in range(sp["p0"], sp["p1"] + 1):
            page = doc[p - 1]
            y0 = sp["y0"] - 5 if p == sp["p0"] else 4
            y1 = (sp["y1"] - 5 if sp["y1"] < 1e8 else page.rect.height - 8) \
                if p == sp["p1"] else page.rect.height - 8
            if y1 - y0 < 10:
                continue
            clip = pymupdf.Rect(30, max(y0, 0), page.rect.width - 30, min(y1, page.rect.height))
            pix = page.get_pixmap(clip=clip, dpi=170)
            tmp = CROP_DIR / paper_id / f"_{paper_id}_Q{qn}_p{p}.png"
            pix.save(str(tmp))
            parts.append(tmp)
        if not parts:
            return None
        imgs = [Image.open(pp) for pp in parts]
        w = max(i.width for i in imgs)
        h = sum(i.height for i in imgs)
        canvas = Image.new("RGB", (w, h), "white")
        yy = 0
        for im in imgs:
            canvas.paste(im, (0, yy))
            yy += im.height
        final = CROP_DIR / paper_id / f"{paper_id}_Q{qn}.png"
        canvas.save(final, optimize=True)
        for pp in parts:
            pp.unlink(missing_ok=True)
        for im in imgs:
            im.close()
        return LD.rel(final)
    except Exception:
        return None


def collect_page_diagrams(doc, paper_id: str) -> dict[int, list[dict]]:
    DIAG = DIAG_DIR / paper_id
    DIAG.mkdir(parents=True, exist_ok=True)
    out = {}
    for page in doc:
        pno = page.number + 1
        recs = LD.extract_page_diagrams(page, doc, DIAG, paper_id)
        words = page.get_text("words")
        kept = []
        for rec in recs:
            r = rec["rect"]
            cov = sum((pymupdf.Rect(w[0], w[1], w[2], w[3]) & r).get_area()
                      for w in words if (pymupdf.Rect(w[0], w[1], w[2], w[3]) & r).get_area() > 0)
            if rec["kind"] == "vector" and cov > 0.30 * r.get_area():
                continue
            kept.append(rec)
        fin = []
        for rec in kept:
            f = LD.finalize_diagram(page, rec, DIAG)
            if f:
                fin.append(f)
        out[pno] = fin
    return out


def diagrams_for_span(page_diagrams, sp) -> list[dict]:
    res = []
    for p in range(sp["p0"], sp["p1"] + 1):
        for d in page_diagrams.get(p, []):
            cx = (d["rect"][0] + d["rect"][2]) / 2
            cy = (d["rect"][1] + d["rect"][3]) / 2
            if p == sp["p0"] and cy < sp["y0"] - 6:
                continue
            if p == sp["p1"] and sp["y1"] < 1e8 and cy > sp["y1"] - 6:
                continue
            res.append(d)
    return res


def process_spec(spec: dict, now: str):
    pid = spec["paper_id"]
    (CROP_DIR / pid).mkdir(parents=True, exist_ok=True)
    key_answers = parse_key_sheet(BASE / spec["key_pdf"]) if spec["key_pdf"] else {}

    errata_q = None
    if spec["errata"]:
        edoc = pymupdf.open(str(BASE / spec["errata"]))
        etext = clean_text(edoc[1].get_text("text"))  # page 2 = corrected questions
        edoc.close()
        m = re.search(r"(?ms)^\s*27\.\s*(.*?)(?=^\s*\d{1,2}\.\s*|\Z)", etext)
        if m:
            errata_q = "27.\n" + m.group(1).strip()

    questions, images = [], []
    qn_global = 0
    page_counts = []

    for rel, subject, key_mode in spec["sources"]:
        path = BASE / rel
        doc = pymupdf.open(str(path))
        page_counts.append(len(doc))
        page_diagrams = collect_page_diagrams(doc, pid)
        expect_max = 75 if subject == "GTM" else 25
        parsed = parse_source(path, subject, expect_max)
        for item in parsed:
            qn_global += 1
            local = item["local_qn"]
            body = item["body"]
            if subject == "GTM" and qn_global == 27 and errata_q:
                body = clean_text(errata_q)
            body = OPT1.sub(r"(\1) ", body)
            stem, opts, n_opt = LQ.parse_options(body)
            subj = subject
            if subject == "GTM":
                subj = "Physics" if qn_global <= 25 else "Chemistry" if qn_global <= 50 else "Mathematics"
                local = qn_global - (0 if qn_global <= 25 else 25 if qn_global <= 50 else 50)
            section = "A" if local <= 20 else "B"
            qtype = "MCQ" if n_opt >= 4 or section == "A" else "Numerical"
            if n_opt < 2 and qtype == "MCQ":
                qtype = "Numerical"
                section = "B"
            if key_mode == "key":
                ans = normalize_answer(key_answers.get(qn_global), qtype)
            else:
                ans = normalize_answer(item["answer_raw"], qtype)
            keywords = LD.has_diagram_keyword(body)
            diags = diagrams_for_span(page_diagrams, item)
            chapter, _ = LS.guess_chapter(subj, body)
            crop = make_crop(doc, item, pid, qn_global)
            qrec = {
                "question_id": f"{pid}_Q{qn_global}", "paper_id": pid,
                "exam": spec["exam"], "year": spec["year"], "date": spec["date"],
                "shift": spec["shift"], "session": spec["session"], "source": spec["source"],
                "question_number": qn_global, "local_number": local,
                "subject": subj, "section": section, "type": qtype,
                "question_text": body, "question_stem": stem, "text_source": "text_layer",
                "options": opts, "options_count": n_opt,
                "options_are_diagrams": bool(qtype == "MCQ" and n_opt >= 4 and all(not v for v in opts.values())),
                "answer": ans, "answer_type": "option" if qtype == "MCQ" else "value",
                "marks": 4, "negative_marks": 1,
                "has_diagram": bool(diags or keywords),
                "diagram_keywords": keywords, "diagram_count": len(diags),
                "images": diags,
                "crop": crop, "page_start": item["p0"], "page_end": item["p1"],
                "chapter": chapter, "chapter_hits": [],
                "topic": None, "tags": [], "difficulty": None, "concepts": [],
                "repeat_group": None, "repeat_count": 1, "repeat_type": None,
                "repeat_similar_to": [], "ocr_confidence": 0.0,
                "extraction_method": "text_layer",
            }
            if not ans:
                continue  # skip stub/diagram-only questions with no answer in source
            img_recs = []
            for d in diags:
                d2 = dict(d)
                d2["question_id"] = qrec["question_id"]
                d2["paper_id"] = pid
                img_recs.append(d2)
                images.append(d2)
            qrec["images"] = img_recs
            questions.append(qrec)
        doc.close()

    paper = dict(spec)
    paper.update(num_pages=sum(page_counts), question_count=len(questions),
                 answer_key_count=sum(1 for q in questions if q["answer"]),
                 layout="75Q/PCM", ocr_avg_conf=0.0)
    for k in ("sources", "key_pdf", "errata"):
        paper.pop(k, None)
    print(f"  {pid}: {len(questions)}Q, {sum(1 for q in questions if q['answer'])} answers, "
          f"{len(images)} diagrams")
    return paper, questions, images


def main():
    t0 = time.time()
    papers_new, qs_new, imgs_new = [], [], []
    for spec in SPECS:
        p, qs, ims = process_spec(spec, time.strftime("%Y-%m-%d %H:%M:%S"))
        papers_new.append(p)
        qs_new.extend(qs)
        imgs_new.extend(ims)

    # merge with existing JSONL / papers.json
    qs_old = [json.loads(l) for l in (DATA / "questions.jsonl").read_text().splitlines() if l]
    papers_old = json.loads((DATA / "papers.json").read_text())
    old_ids = {q["question_id"] for q in qs_old}
    qs_add = [q for q in qs_new if q["question_id"] not in old_ids]
    old_pids = {p["paper_id"] for p in papers_old}
    papers_add = [p for p in papers_new if p["paper_id"] not in old_pids]
    all_qs = qs_old + qs_add
    all_papers = papers_old + papers_add
    all_papers.sort(key=lambda p: (p["year"], p["date"], p["shift"]))

    print(f"\nMerging {len(papers_add)} new papers / {len(qs_add)} new questions "
          f"(total {len(all_papers)} papers, {len(all_qs)} questions)")

    # write merged raw files
    with (DATA / "questions.jsonl").open("w", encoding="utf-8") as f:
        for q in all_qs:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    (DATA / "papers.json").write_text(json.dumps(all_papers, indent=2, ensure_ascii=False))

    # recompute summary (before repeats, refreshed next)
    summary = {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "papers": len(all_papers), "total_questions": len(all_qs),
        "with_answers": sum(1 for q in all_qs if q["answer"]),
        "by_subject": {}, "by_type": {}, "by_year": {},
        "diagram_based": sum(1 for q in all_qs if q["has_diagram"] or q["options_are_diagrams"]),
        "options_are_diagrams": sum(1 for q in all_qs if q["options_are_diagrams"]),
        "diagram_images": len(imgs_new) + sum(1 for _ in []),
        "repeat_groups": 0, "repeated_questions": 0,
        "chapters_tagged": sum(1 for q in all_qs if q["chapter"]),
        "build_seconds": round(time.time() - t0, 1),
    }
    # preserve accurate diagram image count from existing images table
    import sqlite3
    con = sqlite3.connect(str(DATA / "jee_questions.db"))
    summary["diagram_images"] = con.execute("SELECT COUNT(*) FROM images").fetchone()[0] + len(imgs_new)
    con.close()
    for q in all_qs:
        summary["by_subject"][q["subject"]] = summary["by_subject"].get(q["subject"], 0) + 1
        summary["by_type"][q["type"]] = summary["by_type"].get(q["type"], 0) + 1
        summary["by_year"][str(q["year"])] = summary["by_year"].get(str(q["year"]), 0) + 1
    split = export_jsonl(all_qs, [], all_papers, summary, DATA)
    summary["exports"] = split

    # rebuild DB with all existing images + new images
    con = sqlite3.connect(str(DATA / "jee_questions.db"))
    old_imgs = [dict(zip(["question_id", "paper_id", "kind", "page", "rect_json", "bg", "nbg",
                          "width", "height", "xref", "option_label"], row))
                for row in con.execute("SELECT question_id,paper_id,kind,page,rect_json,bg,nbg,width,height,xref,option_label FROM images")]
    con.close()
    for d in imgs_new:
        old_imgs.append({"question_id": d.get("question_id"), "paper_id": d.get("paper_id"),
                         "kind": d["kind"], "page": d["page"], "rect_json": json.dumps(d["rect"]),
                         "bg": d["bg"], "nbg": d["nbg"], "width": d["width"],
                         "height": d["height"], "xref": d.get("xref"),
                         "option_label": d.get("option_label")})
    for d in old_imgs:
        if "rect" not in d:
            d["rect"] = json.loads(d.pop("rect_json"))
    groups = __import__("lib_repeats").detect_repeats(all_qs)
    summary["repeat_groups"] = len(groups)
    summary["repeated_questions"] = sum(g["size"] for g in groups)
    write_db(all_papers, all_qs, old_imgs, groups, DATA / "jee_questions.db")
    (DATA / "repeat_groups.json").write_text(json.dumps(groups, indent=2, ensure_ascii=False))
    (DATA / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    img_by_q = defaultdict(list)
    for d in old_imgs:
        if d.get("question_id"):
            img_by_q[d["question_id"]].append(d)
    for q in all_qs:
        if not q.get("images"):
            q["images"] = img_by_q.get(q["question_id"], [])
        q["repeat_similar_to"] = [
            s if isinstance(s, dict) else {"question_id": s}
            for s in (q.get("repeat_similar_to") or [])
        ]
    with (DATA / "questions.jsonl").open("w", encoding="utf-8") as f:
        for q in all_qs:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    payload = build_site_payload(all_papers, all_qs, groups, LS.SYLLABUS)
    (OUT / "site").mkdir(exist_ok=True)
    (OUT / "site" / "data.js").write_text("window.JEE=" + json.dumps(payload, ensure_ascii=False) + ";")

    # reapply verified manual corrections
    subprocess.run([sys.executable, str(SCRIPTS / "apply_corrections.py")], check=True)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
