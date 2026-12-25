#!/usr/bin/env python3
"""MCP (stdio) server for the JEE question database.

Exposes tools so Claude can query questions by chapter/topic/subject/text,
inspect repeated questions, and pull full question data (text, options,
answer, diagram image paths) to summarize chapters or derive formulas/tricks.

Protocol: JSON-RPC 2.0 over stdio with Content-Length framing (MCP/LSP style).
No external MCP SDK required.

Run:
  /path/to/venv/bin/python server.py
  # or
  JEE_DB=/abs/path/to/jee_questions.db python server.py
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import traceback
from pathlib import Path
from typing import Any

# Resolve DB: env JEE_DB > <clone>/jee_database/data/jee_questions.db > next to server
_HERE = Path(__file__).resolve().parent
# parents[2] == repo root when server lives at <root>/jee_database/mcp_server/server.py
ROOT = _HERE.parents[1].parent if len(_HERE.parents) >= 2 else _HERE
_CANDIDATES = [
    os.environ.get("JEE_DB"),
    str(_HERE.parents[1] / "data" / "jee_questions.db"),          # <root>/jee_database/data/...
    str(ROOT / "jee_database" / "data" / "jee_questions.db"),     # <root>/jee_database/data/...
    str(_HERE / "jee_questions.db"),
]
DB_PATH = None
for _c in _CANDIDATES:
    if not _c:
        continue
    _p = Path(_c).expanduser().resolve()
    if _p.exists():
        DB_PATH = _p
        break
if DB_PATH is None:
    # fall back to the canonical expected location (will error nicely in db())
    DB_PATH = Path(os.environ.get("JEE_DB") or str(_HERE.parents[1] / "data" / "jee_questions.db")).expanduser().resolve()

SERVER_NAME = "jee-questions"
SERVER_VERSION = "1.0.0"


# ------------------------------------------------------------------ db helpers

def db() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found at {DB_PATH}. Build it first with "
            f"jee_database/scripts/build_database.py")
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def rows(q: str, args: tuple = ()) -> list[dict]:
    con = db()
    try:
        return [dict(r) for r in con.execute(q, args).fetchall()]
    finally:
        con.close()


def one(q: str, args: tuple = ()) -> dict | None:
    con = db()
    try:
        r = con.execute(q, args).fetchone()
        return dict(r) if r else None
    finally:
        con.close()


def _json_load(v: Any, default: Any):
    if v is None or v == "":
        return default
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v)
    except Exception:
        return default


def _abs_path(p: str | None) -> str | None:
    if not p:
        return None
    pp = Path(p)
    if not pp.is_absolute():
        pp = ROOT / pp
    return str(pp)


def hydrate_question(r: dict, include_images: bool = True) -> dict:
    """Expand JSON fields and attach image records."""
    q = dict(r)
    q["options"] = _json_load(q.pop("options_json", None), {})
    q["diagram_keywords"] = _json_load(q.pop("diagram_keywords_json", None), [])
    q["tags"] = _json_load(q.pop("tags_json", None), [])
    q["concepts"] = _json_load(q.pop("concepts_json", None), [])
    q["repeat_similar_to"] = _json_load(q.pop("repeat_similar_json", None), [])
    for k in ("options_are_diagrams", "has_diagram"):
        if k in q:
            q[k] = bool(q[k])
    q["crop"] = _abs_path(q.get("crop"))
    if include_images:
        imgs = rows(
            "SELECT kind,page,rect_json,bg,nbg,width,height,xref,option_label "
            "FROM images WHERE question_id=? ORDER BY page, image_id",
            (q["question_id"],),
        )
        for im in imgs:
            im["rect"] = _json_load(im.pop("rect_json", None), None)
            im["bg"] = _abs_path(im.get("bg"))
            im["nbg"] = _abs_path(im.get("nbg"))
        q["images"] = imgs
    return q


# ------------------------------------------------------------------ tool impls

def tool_stats() -> dict:
    con = db()
    try:
        total = con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        papers = con.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        by_subj = {r[0]: r[1] for r in con.execute(
            "SELECT subject, COUNT(*) FROM questions GROUP BY subject ORDER BY subject")}
        by_type = {r[0]: r[1] for r in con.execute(
            "SELECT type, COUNT(*) FROM questions GROUP BY type ORDER BY type")}
        by_year = {str(r[0]): r[1] for r in con.execute(
            "SELECT year, COUNT(*) FROM questions GROUP BY year ORDER BY year")}
        diag = con.execute(
            "SELECT COUNT(*) FROM questions WHERE has_diagram=1 OR options_are_diagrams=1").fetchone()[0]
        opt_diag = con.execute(
            "SELECT COUNT(*) FROM questions WHERE options_are_diagrams=1").fetchone()[0]
        repeated = con.execute(
            "SELECT COUNT(*) FROM questions WHERE repeat_count>1").fetchone()[0]
        groups = con.execute("SELECT COUNT(*) FROM repeats").fetchone()[0]
        chapters_tagged = con.execute(
            "SELECT COUNT(*) FROM questions WHERE chapter IS NOT NULL AND chapter!=''").fetchone()[0]
        return {
            "db_path": str(DB_PATH),
            "papers": papers,
            "total_questions": total,
            "by_subject": by_subj,
            "by_type": by_type,
            "by_year": by_year,
            "diagram_based_questions": diag,
            "option_diagram_questions": opt_diag,
            "repeated_questions": repeated,
            "repeat_groups": groups,
            "chapters_tagged": chapters_tagged,
        }
    finally:
        con.close()


def tool_list_papers(year: int | None = None) -> dict:
    q = ("SELECT paper_id, exam, year, date, shift, session, num_pages, "
         "question_count, answer_key_count FROM papers")
    args: list = []
    if year is not None:
        q += " WHERE year=?"
        args.append(int(year))
    q += " ORDER BY year, date, shift"
    return {"papers": rows(q, tuple(args))}


def tool_list_chapters(subject: str | None = None) -> dict:
    """List chapters/topics with question counts (and repeat counts)."""
    con = db()
    try:
        where = "WHERE chapter IS NOT NULL AND chapter != ''"
        args: list = []
        if subject:
            where += " AND subject=?"
            args.append(subject)
        chapters = [dict(r) for r in con.execute(
            f"""SELECT subject, chapter, COUNT(*) AS question_count,
                       SUM(CASE WHEN type='MCQ' THEN 1 ELSE 0 END) AS mcq,
                       SUM(CASE WHEN type='Numerical' THEN 1 ELSE 0 END) AS numerical,
                       SUM(CASE WHEN has_diagram=1 OR options_are_diagrams=1 THEN 1 ELSE 0 END) AS diagram_based,
                       SUM(CASE WHEN repeat_count>1 THEN 1 ELSE 0 END) AS repeated
                FROM questions {where}
                GROUP BY subject, chapter
                ORDER BY subject, question_count DESC, chapter""",
            tuple(args)).fetchall()]

        # also topics if present
        topics = [dict(r) for r in con.execute(
            f"""SELECT subject, chapter, topic, COUNT(*) AS question_count
                FROM questions {where} AND topic IS NOT NULL AND topic!=''
                GROUP BY subject, chapter, topic
                ORDER BY subject, chapter, question_count DESC""",
            tuple(args)).fetchall()]
        return {"chapters": chapters, "topics": topics}
    finally:
        con.close()


def tool_search_questions(
    subject: str | None = None,
    chapter: str | None = None,
    topic: str | None = None,
    qtype: str | None = None,
    year: int | None = None,
    paper_id: str | None = None,
    has_diagram: bool | None = None,
    repeated_only: bool = False,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
    include_images: bool = False,
) -> dict:
    """Filter questions by metadata and/or full-text query."""
    clauses: list[str] = []
    args: list[Any] = []

    if subject:
        clauses.append("q.subject=?")
        args.append(subject)
    if chapter:
        clauses.append("q.chapter=?")
        args.append(chapter)
    if topic:
        clauses.append("q.topic=?")
        args.append(topic)
    if qtype:
        clauses.append("q.type=?")
        args.append(qtype)
    if year is not None:
        clauses.append("q.year=?")
        args.append(int(year))
    if paper_id:
        clauses.append("q.paper_id=?")
        args.append(paper_id)
    if has_diagram is True:
        clauses.append("(q.has_diagram=1 OR q.options_are_diagrams=1)")
    elif has_diagram is False:
        clauses.append("(q.has_diagram=0 AND q.options_are_diagrams=0)")
    if repeated_only:
        clauses.append("q.repeat_count>1")
    if query:
        # use FTS when possible
        fts_ids = [r["question_id"] for r in rows(
            "SELECT question_id FROM questions_fts WHERE questions_fts MATCH ? LIMIT 500",
            (query,))]
        if fts_ids:
            ph = ",".join("?" for _ in fts_ids)
            clauses.append(f"q.question_id IN ({ph})")
            args.extend(fts_ids)
        else:
            clauses.append("q.question_text LIKE ?")
            args.append(f"%{query}%")

    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    total = one(f"SELECT COUNT(*) AS n FROM questions q {where}", tuple(args))["n"]

    sql = (f"SELECT q.* FROM questions q {where} "
           f"ORDER BY q.year, q.date, q.shift, q.question_number "
           f"LIMIT ? OFFSET ?")
    rs = rows(sql, tuple(args + [max(1, min(int(limit), 200)), max(0, int(offset))]))
    items = [hydrate_question(r, include_images=include_images) for r in rs]
    return {"total": total, "count": len(items), "offset": int(offset), "questions": items}


def tool_get_question(question_id: str) -> dict:
    r = one("SELECT * FROM questions WHERE question_id=?", (question_id,))
    if not r:
        # try fuzzy by suffix like Q12
        r = one("SELECT * FROM questions WHERE question_id LIKE ? LIMIT 1",
                (f"%{question_id}%",))
    if not r:
        return {"error": f"question not found: {question_id}"}
    q = hydrate_question(r, include_images=True)

    # attach repeat-group members summary
    if q.get("repeat_group"):
        members = rows(
            "SELECT question_id, paper_id, year, date, shift, subject, chapter, answer "
            "FROM questions WHERE repeat_group=? ORDER BY year, date, shift, question_number",
            (q["repeat_group"],))
        q["repeat_group_members"] = members
    return {"question": q}


def tool_get_paper(paper_id: str, include_images: bool = False) -> dict:
    p = one("SELECT * FROM papers WHERE paper_id=?", (paper_id,))
    if not p:
        # allow partial match
        p = one("SELECT * FROM papers WHERE paper_id LIKE ? LIMIT 1", (f"%{paper_id}%",))
    if not p:
        return {"error": f"paper not found: {paper_id}"}
    qs = rows(
        "SELECT * FROM questions WHERE paper_id=? ORDER BY question_number",
        (p["paper_id"],))
    return {
        "paper": dict(p),
        "questions": [hydrate_question(r, include_images=include_images) for r in qs],
    }


def tool_get_repeated_questions(
    subject: str | None = None,
    chapter: str | None = None,
    min_count: int = 2,
    limit: int = 100,
) -> dict:
    """Return repeat groups (questions that appeared more than once)."""
    clauses = ["size >= ?"]
    args: list[Any] = [max(2, int(min_count))]
    if subject:
        clauses.append("subject=?")
        args.append(subject)
    where = "WHERE " + " AND ".join(clauses)
    groups = rows(
        f"SELECT * FROM repeats {where} ORDER BY size DESC, group_id LIMIT ?",
        tuple(args + [max(1, min(int(limit), 500))]))
    out = []
    for g in groups:
        members = _json_load(g.pop("members_json", None), [])
        g["papers"] = _json_load(g.pop("papers_json", None), [])
        g["years"] = _json_load(g.pop("years_json", None), [])
        # fetch full member questions (compact)
        if members:
            ph = ",".join("?" for _ in members)
            qrows = rows(
                f"SELECT question_id,paper_id,year,date,shift,subject,chapter,type,"
                f"question_text,options_json,answer,has_diagram,options_are_diagrams,crop,repeat_count "
                f"FROM questions WHERE question_id IN ({ph}) ORDER BY year,date,shift,question_number",
                tuple(members))
            hydrated = []
            for r in qrows:
                r["options"] = _json_load(r.pop("options_json", None), {})
                r["has_diagram"] = bool(r["has_diagram"])
                r["options_are_diagrams"] = bool(r["options_are_diagrams"])
                r["crop"] = _abs_path(r.get("crop"))
                hydrated.append(r)
            g["member_questions"] = hydrated
        else:
            g["member_questions"] = []
        # optional chapter filter (post-filter on member chapters)
        if chapter and not any(m.get("chapter") == chapter for m in g["member_questions"]):
            continue
        out.append(g)
    return {"repeat_groups": out, "count": len(out)}


def tool_chapter_summary(
    subject: str,
    chapter: str | None = None,
    topic: str | None = None,
    sample_limit: int = 25,
) -> dict:
    """Rich chapter/topic bundle for summarization (formulas/tricks).

    Returns: counts, year distribution, repeated questions in this chapter,
    and a sample of questions (with answers + diagram paths) so Claude can
    infer patterns, formulas and solving tricks.
    """
    clauses = ["subject=?"]
    args: list[Any] = [subject]
    if chapter:
        clauses.append("chapter=?")
        args.append(chapter)
    if topic:
        clauses.append("topic=?")
        args.append(topic)
    where = "WHERE " + " AND ".join(clauses)

    con = db()
    try:
        total = con.execute(f"SELECT COUNT(*) FROM questions {where}", tuple(args)).fetchone()[0]
        by_type = {r[0]: r[1] for r in con.execute(
            f"SELECT type, COUNT(*) FROM questions {where} GROUP BY type", tuple(args)).fetchall()}
        by_year = {str(r[0]): r[1] for r in con.execute(
            f"SELECT year, COUNT(*) FROM questions {where} GROUP BY year ORDER BY year", tuple(args)).fetchall()}
        by_paper = [dict(r) for r in con.execute(
            f"SELECT paper_id, year, date, shift, COUNT(*) as n FROM questions {where} "
            f"GROUP BY paper_id, year, date, shift ORDER BY year,date,shift", tuple(args)).fetchall()]
        repeated = con.execute(
            f"SELECT COUNT(*) FROM questions {where} AND repeat_count>1", tuple(args)).fetchone()[0]
        diag = con.execute(
            f"SELECT COUNT(*) FROM questions {where} AND (has_diagram=1 OR options_are_diagrams=1)",
            tuple(args)).fetchone()[0]

        # top keywords from diagram_keywords + common words (lightweight)
        kw_rows = con.execute(
            f"SELECT diagram_keywords_json FROM questions {where} AND diagram_keywords_json IS NOT NULL",
            tuple(args)).fetchall()
        kw_counts: dict[str, int] = {}
        for (kj,) in kw_rows:
            for k in _json_load(kj, []):
                kw_counts[k] = kw_counts.get(k, 0) + 1
        top_keywords = sorted(kw_counts.items(), key=lambda x: -x[1])[:20]

        # repeated questions in this scope
        rep_members = [dict(r) for r in con.execute(
            f"""SELECT question_id, paper_id, year, date, shift, type, question_text, answer,
                       repeat_group, repeat_count, repeat_type
                FROM questions {where} AND repeat_count>1
                ORDER BY repeat_count DESC, year, date, shift LIMIT 60""", tuple(args)).fetchall()]

        # representative sample (spread across years/types, prefer repeated & varied)
        sample = [dict(r) for r in con.execute(
            f"""SELECT * FROM questions {where}
                ORDER BY repeat_count DESC, year DESC, date, shift, question_number
                LIMIT ?""", tuple(args + [max(1, min(int(sample_limit), 80))])).fetchall()]
    finally:
        con.close()

    sample_qs = [hydrate_question(r, include_images=True) for r in sample]
    # compact the sample a bit for token budget
    compact = []
    for q in sample_qs:
        compact.append({
            "question_id": q["question_id"],
            "year": q["year"], "date": q["date"], "shift": q["shift"],
            "paper_id": q["paper_id"],
            "type": q["type"], "subject": q["subject"],
            "chapter": q.get("chapter"), "topic": q.get("topic"),
            "question_text": q["question_text"],
            "options": q["options"],
            "options_are_diagrams": q["options_are_diagrams"],
            "answer": q["answer"],
            "has_diagram": q["has_diagram"],
            "images": [{"bg": im["bg"], "nbg": im["nbg"], "option_label": im.get("option_label")}
                       for im in q.get("images", [])],
            "crop": q.get("crop"),
            "repeat_group": q.get("repeat_group"),
            "repeat_count": q.get("repeat_count", 1),
            "repeat_type": q.get("repeat_type"),
        })

    return {
        "scope": {"subject": subject, "chapter": chapter, "topic": topic},
        "total_questions": total,
        "by_type": by_type,
        "by_year": by_year,
        "by_paper": by_paper,
        "repeated_questions": repeated,
        "diagram_based_questions": diag,
        "top_diagram_keywords": [{"keyword": k, "count": c} for k, c in top_keywords],
        "repeated_question_refs": rep_members,
        "sample_questions": compact,
        "note": (
            "Use sample_questions (text+options+answer+diagrams) to identify common "
            "patterns, derive formulas/facts, and write solving tricks for this chapter. "
            "Check repeat_count/repeat_group to prioritize frequently-asked concepts."
        ),
    }


# ------------------------------------------------------------------ tool registry

TOOLS: list[dict[str, Any]] = [
    {
        "name": "stats",
        "description": "Overall database stats: paper/question counts, by subject/type/year, diagram and repeat totals.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_papers",
        "description": "List available JEE papers (optionally filter by year).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "year": {"type": "integer", "description": "Filter by year, e.g. 2024 or 2025"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "list_chapters",
        "description": "List chapters with question counts (MCQ/numerical/diagram/repeated) for a subject or all subjects. Use this to discover valid chapter names.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "Physics | Chemistry | Mathematics (omit for all)"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "search_questions",
        "description": "Search/filter questions by subject, chapter, topic, type, year, paper, diagram/repeated flags, or free-text query. Returns question text, options, answer, and metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "Physics | Chemistry | Mathematics"},
                "chapter": {"type": "string", "description": "Chapter name (use list_chapters to see valid names)"},
                "topic": {"type": "string"},
                "qtype": {"type": "string", "enum": ["MCQ", "Numerical"], "description": "Question type"},
                "year": {"type": "integer"},
                "paper_id": {"type": "string"},
                "has_diagram": {"type": "boolean", "description": "true = diagram-based only, false = no-diagram only"},
                "repeated_only": {"type": "boolean", "description": "Only questions that appeared more than once"},
                "query": {"type": "string", "description": "Free-text search over question text (FTS)"},
                "limit": {"type": "integer", "default": 50, "description": "Max results (<=200)"},
                "offset": {"type": "integer", "default": 0},
                "include_images": {"type": "boolean", "default": False, "description": "Include diagram image paths per question"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_question",
        "description": "Get one question by question_id (full record: text, options, answer, diagrams bg/nbg, crop, chapter/topic, repeat group members).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question_id": {"type": "string", "description": "e.g. JEE_MAIN_2024_04-04_SHIFT1_Q5 (partial match accepted)"},
            },
            "required": ["question_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_paper",
        "description": "Get a paper and all its questions (ordered).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paper_id": {"type": "string"},
                "include_images": {"type": "boolean", "default": False},
            },
            "required": ["paper_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_repeated_questions",
        "description": "List repeat groups: questions that appeared again (same/similar) across papers, with member questions, years, and repeat counts. Use this to find high-yield repeated questions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string"},
                "chapter": {"type": "string", "description": "Filter groups that include a member in this chapter"},
                "min_count": {"type": "integer", "default": 2},
                "limit": {"type": "integer", "default": 100},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "chapter_summary",
        "description": "Best tool for studying a chapter: returns counts, year spread, repeated questions, and a rich sample of questions (with answers + diagram image paths). Use the sample to summarize the chapter, extract formulas/facts, and write solving tricks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "Physics | Chemistry | Mathematics"},
                "chapter": {"type": "string", "description": "Chapter name (use list_chapters). Omit to summarize whole subject."},
                "topic": {"type": "string"},
                "sample_limit": {"type": "integer", "default": 25, "description": "How many sample questions to return (<=80)"},
            },
            "required": ["subject"],
            "additionalProperties": False,
        },
    },
]


def call_tool(name: str, arguments: dict[str, Any]) -> dict:
    arguments = arguments or {}
    if name == "stats":
        return tool_stats()
    if name == "list_papers":
        return tool_list_papers(arguments.get("year"))
    if name == "list_chapters":
        return tool_list_chapters(arguments.get("subject"))
    if name == "search_questions":
        return tool_search_questions(
            subject=arguments.get("subject"),
            chapter=arguments.get("chapter"),
            topic=arguments.get("topic"),
            qtype=arguments.get("qtype") or arguments.get("type"),
            year=arguments.get("year"),
            paper_id=arguments.get("paper_id"),
            has_diagram=arguments.get("has_diagram"),
            repeated_only=bool(arguments.get("repeated_only", False)),
            query=arguments.get("query"),
            limit=int(arguments.get("limit", 50)),
            offset=int(arguments.get("offset", 0)),
            include_images=bool(arguments.get("include_images", False)),
        )
    if name == "get_question":
        return tool_get_question(arguments["question_id"])
    if name == "get_paper":
        return tool_get_paper(arguments["paper_id"], bool(arguments.get("include_images", False)))
    if name == "get_repeated_questions":
        return tool_get_repeated_questions(
            subject=arguments.get("subject"),
            chapter=arguments.get("chapter"),
            min_count=int(arguments.get("min_count", 2)),
            limit=int(arguments.get("limit", 100)),
        )
    if name == "chapter_summary":
        return tool_chapter_summary(
            subject=arguments["subject"],
            chapter=arguments.get("chapter"),
            topic=arguments.get("topic"),
            sample_limit=int(arguments.get("sample_limit", 25)),
        )
    raise ValueError(f"Unknown tool: {name}")


# ------------------------------------------------------------------ MCP stdio

def _read_message() -> dict | None:
    # Content-Length framing (MCP stdio transport)
    headers: dict[str, str] = {}
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        line = line.replace(b"\r\n", b"\n")
        if line == b"\n":
            break
        if b":" in line:
            k, v = line.decode("utf-8", errors="replace").split(":", 1)
            headers[k.strip().lower()] = v.strip()
    n = int(headers.get("content-length", "0"))
    if n <= 0:
        return None
    body = sys.stdin.buffer.read(n)
    if not body:
        return None
    return json.loads(body.decode("utf-8"))


def _send(msg: dict) -> None:
    body = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii"))
    sys.stdout.buffer.write(body)
    sys.stdout.buffer.flush()


def _result(req_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # notifications (no id) -> no response
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return _result(req_id, {})

    if method == "initialize":
        return _result(req_id, {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })

    if method == "tools/list":
        return _result(req_id, {"tools": TOOLS})

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            out = call_tool(name, arguments)
            text = json.dumps(out, ensure_ascii=False, indent=2)
            # MCP tool result shape
            return _result(req_id, {
                "content": [{"type": "text", "text": text}],
                "isError": False,
            })
        except Exception as e:
            tb = traceback.format_exc(limit=5)
            return _result(req_id, {
                "content": [{"type": "text", "text": f"Error: {e}\n{tb}"}],
                "isError": True,
            })

    if req_id is None:
        return None
    return _error(req_id, -32601, f"Method not found: {method}")


def main() -> None:
    # log to stderr (stdout is protocol)
    print(f"[{SERVER_NAME}] db={DB_PATH}", file=sys.stderr, flush=True)
    while True:
        try:
            msg = _read_message()
        except Exception:
            break
        if msg is None:
            break
        try:
            resp = handle(msg)
        except Exception as e:
            resp = _error(msg.get("id"), -32603, str(e))
        if resp is not None:
            _send(resp)


if __name__ == "__main__":
    main()
