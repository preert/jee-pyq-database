#!/usr/bin/env python3
"""Re-run repeat detection on existing questions.jsonl and refresh all outputs
(DB repeat columns, repeat_groups.json, summary.json, site/data.js) without
re-processing the PDFs."""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path("/Users/sandipkumarpatel/Study/JEE AI")
OUT = ROOT / "jee_database"
DATA = OUT / "data"
SCRIPTS = OUT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import lib_repeats as LR          # noqa: E402
import lib_syllabus as LS         # noqa: E402
from build_database import build_site_payload  # noqa: E402


def main():
    t0 = time.time()
    qs = [json.loads(l) for l in (DATA / "questions.jsonl").read_text().splitlines() if l]
    papers = json.loads((DATA / "papers.json").read_text())

    groups = LR.detect_repeats(qs)
    print(f"repeat groups: {len(groups)} covering "
          f"{sum(g['size'] for g in groups)} questions ({time.time()-t0:.1f}s)")

    # rewrite questions.jsonl
    with (DATA / "questions.jsonl").open("w", encoding="utf-8") as f:
        for q in qs:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    (DATA / "repeat_groups.json").write_text(
        json.dumps(groups, indent=2, ensure_ascii=False))

    # refresh DB
    con = sqlite3.connect(str(DATA / "jee_questions.db"))
    con.executemany(
        "UPDATE questions SET repeat_group=?, repeat_count=?, repeat_type=?, "
        "repeat_similar_json=? WHERE question_id=?",
        [(q.get("repeat_group"), q.get("repeat_count", 1), q.get("repeat_type"),
          json.dumps(q.get("repeat_similar_to") or [], ensure_ascii=False),
          q["question_id"]) for q in qs])
    con.execute("DELETE FROM repeats")
    con.executemany(
        "INSERT INTO repeats VALUES (?,?,?,?,?,?,?,?,?)",
        [(g["group_id"], g["type"], g["size"], g["subject"], g["representative"],
          json.dumps(g["members"]), json.dumps(g["papers"]), json.dumps(g["years"]),
          g["sample_text"]) for g in groups])
    con.commit()
    con.close()

    # refresh summary
    summary = json.loads((DATA / "summary.json").read_text())
    summary["repeat_groups"] = len(groups)
    summary["repeated_questions"] = sum(g["size"] for g in groups)
    (DATA / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))

    # refresh site payload
    payload = build_site_payload(papers, qs, groups, LS.SYLLABUS)
    site = OUT / "site"
    site.mkdir(exist_ok=True)
    (site / "data.js").write_text(
        "window.JEE=" + json.dumps(payload, ensure_ascii=False) + ";")
    print(f"refreshed DB, repeat_groups.json, summary.json, site/data.js "
          f"({time.time()-t0:.1f}s total)")
    for g in groups[:10]:
        print(f"  {g['group_id']} {g['type']:8s} size {g['size']:2d} "
              f"{g['subject']:11s} years {g['years']} | {g['sample_text'][:70]}")


if __name__ == "__main__":
    main()
