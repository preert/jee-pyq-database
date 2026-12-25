#!/usr/bin/env python3
"""Build the complete JEE question database from a ZIP (or folder) of PDFs.

Outputs (inside jee_database/):
  data/jee_questions.db      SQLite (papers/questions/images/repeats/annotations + FTS)
  data/questions.jsonl       every question (full metadata)
  data/mcq.jsonl             MCQ-only          ┐
  data/numerical.jsonl       numerical-only    ├ disjoint split
  data/diagram_based.jsonl   diagram-based     ┘
  data/papers.json, repeat_groups.json, summary.json
  data/site_payload.js       embedded into the browsing website
  crops/<paper>/Q<n>.png     faithful question region
  diagrams/<paper>/*_bg.png / *_nbg.png   with / without background

Usage:
  python build_database.py                       # default zip in workspace
  python build_database.py --zip path.zip
  python build_database.py --dir extracted_dir
  python build_database.py --workers 6
  python build_database.py --site-only           # rebuild website data from DB
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path("/Users/sandipkumarpatel/Study/JEE AI")
OUT = ROOT / "jee_database"
DATA = OUT / "data"
SCRIPTS = OUT / "scripts"
DEFAULT_ZIP = ROOT / "JEE Main 2024 (04 Apr Shift 1) Previous Year Paper with Answer Keys - MathonGo.zip"

sys.path.insert(0, str(SCRIPTS))

import lib_questions as LQ      # noqa: E402
import lib_repeats as LR        # noqa: E402
from build_core import process_pdf  # noqa: E402


# --------------------------------------------------------------- worker

def _job(args):
    pdf_str, meta, workers = args
    return process_pdf(Path(pdf_str), meta, workers=workers)


# --------------------------------------------------------------- site payload

def build_site_payload(papers, questions, groups, syllabus) -> dict:
    slim_qs = []
    for q in questions:
        slim_qs.append({
            "id": q["question_id"], "paper": q["paper_id"], "year": q["year"],
            "date": q["date"], "shift": q["shift"], "session": q["session"],
            "qn": q["question_number"], "local": q["local_number"],
            "subject": q["subject"], "section": q["section"], "type": q["type"],
            "text": q["question_text"], "stem": q.get("question_stem", ""),
            "opts": q["options"], "optsDiag": q["options_are_diagrams"],
            "ans": q["answer"], "diag": q["has_diagram"],
            "diagKw": q["diagram_keywords"],
            "imgs": [{"bg": d["bg"], "nbg": d["nbg"], "opt": d.get("option_label"),
                      "w": d["width"], "h": d["height"]} for d in q["images"]],
            "crop": q["crop"], "chapter": q["chapter"], "topic": q["topic"],
            "diff": q["difficulty"], "rg": q.get("repeat_group"),
            "rc": q.get("repeat_count", 1), "rt": q.get("repeat_type"),
            "sim": [s["question_id"] for s in (q.get("repeat_similar_to") or [])[:6]],
        })
    slim_papers = [{
        "id": p["paper_id"], "year": p["year"], "date": p["date"],
        "shift": p["shift"], "session": p["session"], "n": p["question_count"],
        "pages": p.get("num_pages"),
    } for p in papers]
    return {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "papers": slim_papers,
        "questions": slim_qs,
        "groups": [{k: g[k] for k in ("group_id", "type", "size", "subject",
                                      "representative", "members", "papers", "years")}
                   for g in groups],
        "syllabus": syllabus,
    }


# --------------------------------------------------------------- sqlite

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS papers (
  paper_id TEXT PRIMARY KEY, exam TEXT, year INTEGER, date TEXT, month INTEGER,
  day INTEGER, shift INTEGER, session TEXT, source TEXT, filename TEXT,
  num_pages INTEGER, question_count INTEGER, answer_key_count INTEGER,
  layout TEXT, ocr_avg_conf REAL
);
CREATE TABLE IF NOT EXISTS questions (
  question_id TEXT PRIMARY KEY,
  paper_id TEXT REFERENCES papers(paper_id),
  exam TEXT, year INTEGER, date TEXT, shift INTEGER, session TEXT, source TEXT,
  question_number INTEGER, local_number INTEGER, subject TEXT, section TEXT,
  type TEXT CHECK(type IN ('MCQ','Numerical')),
  question_text TEXT, question_stem TEXT, text_source TEXT,
  options_json TEXT, options_count INTEGER, options_are_diagrams INTEGER,
  answer TEXT, answer_type TEXT, marks INTEGER, negative_marks INTEGER,
  has_diagram INTEGER, diagram_keywords_json TEXT, diagram_count INTEGER,
  crop TEXT, page_start INTEGER, page_end INTEGER,
  chapter TEXT, topic TEXT, tags_json TEXT, difficulty TEXT, concepts_json TEXT,
  repeat_group TEXT, repeat_count INTEGER, repeat_type TEXT,
  repeat_similar_json TEXT, ocr_confidence REAL, extraction_method TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS images (
  image_id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id TEXT REFERENCES questions(question_id),
  paper_id TEXT, kind TEXT, page INTEGER, rect_json TEXT,
  bg TEXT, nbg TEXT, width INTEGER, height INTEGER, xref INTEGER,
  option_label TEXT
);
CREATE TABLE IF NOT EXISTS repeats (
  group_id TEXT PRIMARY KEY, type TEXT, size INTEGER, subject TEXT,
  representative TEXT, members_json TEXT, papers_json TEXT, years_json TEXT,
  sample_text TEXT
);
CREATE TABLE IF NOT EXISTS annotations (
  question_id TEXT PRIMARY KEY REFERENCES questions(question_id),
  chapter TEXT, topic TEXT, difficulty TEXT, tags_json TEXT, notes TEXT,
  updated_at TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS questions_fts USING fts5(
  question_id UNINDEXED, question_text, chapter, subject
);
CREATE INDEX IF NOT EXISTS idx_q_paper ON questions(paper_id);
CREATE INDEX IF NOT EXISTS idx_q_subject ON questions(subject);
CREATE INDEX IF NOT EXISTS idx_q_type ON questions(type);
CREATE INDEX IF NOT EXISTS idx_q_year ON questions(year);
CREATE INDEX IF NOT EXISTS idx_q_diag ON questions(has_diagram);
CREATE INDEX IF NOT EXISTS idx_q_rg ON questions(repeat_group);
CREATE INDEX IF NOT EXISTS idx_q_chapter ON questions(chapter);
"""


def write_db(papers, questions, images, groups, db_path: Path):
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(str(db_path))
    con.executescript(SCHEMA)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    con.executemany(
        "INSERT OR REPLACE INTO papers VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(p["paper_id"], p["exam"], p["year"], p["date"], p["month"], p["day"],
          p["shift"], p["session"], p["source"], p["filename"], p.get("num_pages"),
          p.get("question_count"), p.get("answer_key_count"), p.get("layout"),
          p.get("ocr_avg_conf")) for p in papers])
    con.executemany(
        "INSERT OR REPLACE INTO questions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
        "?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(q["question_id"], q["paper_id"], q["exam"], q["year"], q["date"], q["shift"],
          q["session"], q["source"], q["question_number"], q["local_number"],
          q["subject"], q["section"], q["type"], q["question_text"],
          q.get("question_stem", ""), q["text_source"], json.dumps(q["options"], ensure_ascii=False),
          q["options_count"], int(q["options_are_diagrams"]), q["answer"],
          q["answer_type"], q["marks"], q["negative_marks"], int(q["has_diagram"]),
          json.dumps(q["diagram_keywords"]), q["diagram_count"], q["crop"],
          q["page_start"], q["page_end"], q["chapter"], q["topic"],
          json.dumps(q["tags"]), q["difficulty"], json.dumps(q["concepts"]),
          q.get("repeat_group"), q.get("repeat_count", 1), q.get("repeat_type"),
          json.dumps(q.get("repeat_similar_to") or [], ensure_ascii=False),
          q["ocr_confidence"], q["extraction_method"], now) for q in questions])
    con.executemany(
        "INSERT INTO images (question_id,paper_id,kind,page,rect_json,bg,nbg,width,height,xref,option_label)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(d.get("question_id"), d.get("paper_id"), d["kind"], d["page"],
          json.dumps(d["rect"]), d["bg"], d["nbg"], d["width"], d["height"],
          d.get("xref"), d.get("option_label")) for d in images])
    con.executemany(
        "INSERT OR REPLACE INTO repeats VALUES (?,?,?,?,?,?,?,?,?)",
        [(g["group_id"], g["type"], g["size"], g["subject"], g["representative"],
          json.dumps(g["members"]), json.dumps(g["papers"]), json.dumps(g["years"]),
          g["sample_text"]) for g in groups])
    con.executemany(
        "INSERT OR REPLACE INTO questions_fts (question_id,question_text,chapter,subject)"
        " VALUES (?,?,?,?)",
        [(q["question_id"], q["question_text"], q["chapter"], q["subject"])
         for q in questions])
    con.commit()
    con.close()


def export_jsonl(questions, groups, papers, summary, DATA: Path):
    def wl(path, rows):
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    wl(DATA / "questions.jsonl", questions)
    mcq = [q for q in questions if q["type"] == "MCQ" and not q["options_are_diagrams"]
           and not q["has_diagram"]]
    num = [q for q in questions if q["type"] == "Numerical" and not q["has_diagram"]]
    diag = [q for q in questions if q["has_diagram"] or q["options_are_diagrams"]]
    wl(DATA / "mcq.jsonl", mcq)
    wl(DATA / "numerical.jsonl", num)
    wl(DATA / "diagram_based.jsonl", diag)
    (DATA / "papers.json").write_text(json.dumps(papers, indent=2, ensure_ascii=False))
    (DATA / "repeat_groups.json").write_text(json.dumps(groups, indent=2, ensure_ascii=False))
    (DATA / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    return {"mcq": len(mcq), "numerical": len(num), "diagram_based": len(diag)}


# --------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", type=Path, default=None)
    ap.add_argument("--dir", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=min(5, os.cpu_count() or 3))
    ap.add_argument("--ocr-workers", type=int, default=4)
    ap.add_argument("--site-only", action="store_true")
    args = ap.parse_args()

    DATA.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(SCRIPTS))
    import lib_syllabus as LS

    if args.site_only:
        # rebuild website payload from existing JSONL
        qs = [json.loads(l) for l in (DATA / "questions.jsonl").read_text().splitlines() if l]
        papers = json.loads((DATA / "papers.json").read_text())
        groups = json.loads((DATA / "repeat_groups.json").read_text())
        payload = build_site_payload(papers, qs, groups, LS.SYLLABUS)
        (OUT / "site" / "data.js").parent.mkdir(exist_ok=True)
        (OUT / "site" / "data.js").write_text(
            "window.JEE=" + json.dumps(payload, ensure_ascii=False) + ";")
        print("site/data.js rebuilt:", len(qs), "questions")
        return

    t0 = time.time()

    # ---- gather PDFs
    workdir = None
    if args.dir:
        pdfs = sorted(Path(args.dir).glob("*.pdf"))
    else:
        zpath = args.zip or DEFAULT_ZIP
        if not zpath.exists():
            sys.exit(f"zip not found: {zpath}")
        workdir = Path(tempfile.mkdtemp(prefix="jee_zip_"))
        with zipfile.ZipFile(zpath) as z:
            z.extractall(workdir)
        pdfs = sorted(workdir.rglob("*.pdf"))
    if not pdfs:
        sys.exit("no PDFs found")

    jobs = []
    for p in pdfs:
        meta = LQ.parse_filename(p.name)
        if not meta:
            print("SKIP (unrecognised filename):", p.name)
            continue
        jobs.append((str(p), meta, args.ocr_workers))
    print(f"{len(jobs)} papers to process, {args.workers} parallel workers")

    # ---- process
    papers, questions, images = [], [], []
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(_job, j): j[1]["paper_id"] for j in jobs}
        for fut in as_completed(futs):
            pid = futs[fut]
            try:
                res = fut.result()
            except Exception as e:
                print(f"FAIL {pid}: {e}")
                continue
            papers.append(res["paper"])
            questions.extend(res["questions"])
            images.extend(res["images"])
            print(f"  ok {pid}: {res['paper']['question_count']}Q, "
                  f"{len(res['images'])} diagrams, {time.time()-t0:.0f}s")

    papers.sort(key=lambda p: (p["year"], p["date"], p["shift"]))
    questions.sort(key=lambda q: (q["year"], q["date"], q["shift"],
                                  q["question_number"]))

    missing_ans = [q["question_id"] for q in questions if not q["answer"]]
    if missing_ans:
        print(f"WARN {len(missing_ans)} questions without answer:", missing_ans[:5])

    # ---- repeats
    print("detecting repeats...")
    groups = LR.detect_repeats(questions)
    print(f"  {len(groups)} repeat groups covering "
          f"{sum(g['size'] for g in groups)} questions")

    # ---- summary
    summary = {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "papers": len(papers),
        "total_questions": len(questions),
        "with_answers": sum(1 for q in questions if q["answer"]),
        "by_subject": {}, "by_type": {}, "by_year": {},
        "diagram_based": sum(1 for q in questions if q["has_diagram"] or q["options_are_diagrams"]),
        "options_are_diagrams": sum(1 for q in questions if q["options_are_diagrams"]),
        "diagram_images": len(images),
        "repeat_groups": len(groups),
        "repeated_questions": sum(g["size"] for g in groups),
        "chapters_tagged": sum(1 for q in questions if q["chapter"]),
        "build_seconds": round(time.time() - t0, 1),
    }
    for q in questions:
        summary["by_subject"][q["subject"]] = summary["by_subject"].get(q["subject"], 0) + 1
        summary["by_type"][q["type"]] = summary["by_type"].get(q["type"], 0) + 1
        summary["by_year"][str(q["year"])] = summary["by_year"].get(str(q["year"]), 0) + 1

    # ---- write everything
    write_db(papers, questions, images, groups, DATA / "jee_questions.db")
    split = export_jsonl(questions, groups, papers, summary, DATA)
    payload = build_site_payload(papers, questions, groups, LS.SYLLABUS)
    site = OUT / "site"
    site.mkdir(exist_ok=True)
    (site / "data.js").write_text("window.JEE=" + json.dumps(payload, ensure_ascii=False) + ";")

    summary["exports"] = split
    (DATA / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    if workdir:
        shutil.rmtree(workdir, ignore_errors=True)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
