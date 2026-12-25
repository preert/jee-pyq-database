#!/usr/bin/env python3
"""Apply verified manual corrections (data/corrections.json) to DB + JSONL + site payload.
Run this after build_database.py / refresh_repeats.py so curated fixes persist across rebuilds.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # .../jee_database
DATA = ROOT / "data"


def main():
    cfg = json.loads((DATA / "corrections.json").read_text())
    fixes = {c["question_id"]: c["fields"] for c in cfg["corrections"]}
    db_cols = {"answer": "answer", "chapter": "chapter", "topic": "topic",
               "difficulty": "difficulty", "type": "type", "question_text": "question_text"}
    site_cols = {"answer": "ans", "chapter": "chapter", "topic": "topic",
                 "difficulty": "diff", "type": "type", "text": "text"}

    con = sqlite3.connect(str(DATA / "jee_questions.db"))
    for qid, fields in fixes.items():
        sets = ", ".join(f"{db_cols[k]}=?" for k in fields if k in db_cols)
        if not sets:
            continue
        con.execute(f"UPDATE questions SET {sets} WHERE question_id=?",
                    tuple(fields[k] for k in fields if k in db_cols) + (qid,))
    con.commit()
    con.close()
    print(f"DB: applied {len(fixes)} corrections")

    # JSONL files
    for name in ("questions.jsonl", "mcq.jsonl", "numerical.jsonl", "diagram_based.jsonl"):
        p = DATA / name
        if not p.exists():
            continue
        out, n = [], 0
        for line in p.read_text().splitlines():
            if not line.strip():
                continue
            q = json.loads(line)
            if q.get("question_id") in fixes:
                q.update(fixes[q["question_id"]])
                n += 1
            out.append(json.dumps(q, ensure_ascii=False))
        p.write_text("\n".join(out) + "\n")
        print(f"  {name}: {n} patched")

    # site payload
    p = ROOT / "site" / "data.js"
    if p.exists():
        s = p.read_text()
        prefix, suffix = "window.JEE=", ";"
        assert s.startswith(prefix) and s.endswith(suffix)
        payload = json.loads(s[len(prefix):-len(suffix)])
        n = 0
        for q in payload["questions"]:
            if q.get("id") in fixes:
                for k, v in fixes[q["id"]].items():
                    q[site_cols.get(k, k)] = v
                n += 1
        p.write_text(prefix + json.dumps(payload, ensure_ascii=False) + suffix)
        print(f"  site/data.js: {n} patched")


if __name__ == "__main__":
    main()
