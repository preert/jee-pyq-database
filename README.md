# JEE PYQ Database + MCP Server (for Claude)

A ready-to-query database of **JEE Main previous-year questions** (27 papers, 2024–2025, MathonGo) with an **MCP server** so Claude can search questions by chapter/topic, pull repeats, and get full question data (text, options, answer, diagram images) to summarize chapters and generate formulas & solving tricks.

## What's inside
- `jee_database/data/jee_questions.db` — SQLite (papers, questions, images, repeats, annotations + FTS)
- `jee_database/data/*.jsonl` — questions / mcq / numerical / diagram_based + papers/repeats/summary
- `jee_database/diagrams/` — diagram images, **two variants per diagram**: `*_bg.png` (original) and `*_nbg.png` (background-removed/transparent)
- `jee_database/crops/` — faithful crop of each question
- `jee_database/mcp_server/server.py` — MCP (stdio) server (stdlib only, no deps)
- `jee_database/scripts/` — rebuild pipeline

**Coverage (built):** 27 papers · 2280 questions (all with answers) · 1620 MCQ + 660 Numerical · 760/subject · 598 diagram-based · 90 option-diagram MCQs · 713 diagram images (bg+nbg) · chapter auto-tagged · repeat groups.

## 1-line install for Claude Code (MCP)
```bash
git clone https://github.com/preert/jee-pyq-database.git ~/.jee-pyq-database && \
claude mcp add jee-questions -- python3 ~/.jee-pyq-database/jee_database/mcp_server/server.py
```

Then restart Claude Code / start a new session and ask it to use the `jee-questions` tools.

## Claude Desktop config
Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS):
```json
{
  "mcpServers": {
    "jee-questions": {
      "command": "python3",
      "args": ["/Users/YOU/.jee-pyq-database/jee_database/mcp_server/server.py"],
      "env": {
        "JEE_DB": "/Users/YOU/.jee-pyq-database/jee_database/data/jee_questions.db"
      }
    }
  }
}
```
Replace `/Users/YOU` with your home path (or the clone location). Requires Python 3.10+ (stdlib only).

## MCP tools
| tool | what it does |
|---|---|
| `stats` | overall counts (papers/questions/subject/year/diagram/repeats) |
| `list_papers` | list papers (optional `year`) |
| `list_chapters` | chapters with counts (MCQ/numerical/diagram/repeated) — **call first to get exact names** |
| `search_questions` | filter by subject/chapter/topic/type/year/paper/diagram/repeated or free-text `query` |
| `get_question` | full question (text, options, answer, `bg`/`nbg` diagram paths, crop, repeat members) |
| `get_paper` | a paper and all its questions |
| `get_repeated_questions` | repeat groups (same/similar seen again) with member questions & counts |
| `chapter_summary` | **best for studying**: counts + year spread + repeats + rich sample (text+options+answer+diagram paths) so Claude can summarize a chapter and extract formulas & tricks |

## Easy prompt for Claude (copy-paste)
See [`PROMPT_FOR_CLAUDE.md`](PROMPT_FOR_CLAUDE.md) — a ready prompt that tells Claude to install the MCP (if needed) and then query/summarize chapters, give formulas and tricks.

## Rebuild the database
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install pymupdf pillow pytesseract
# put the source zip in the repo root, then:
python jee_database/scripts/build_database.py --zip "JEE Main 2024 (04 Apr Shift 1) Previous Year Paper with Answer Keys - MathonGo.zip"
# refresh repeats only (no OCR):
python jee_database/scripts/refresh_repeats.py
# re-apply verified manual corrections after any rebuild:
python jee_database/scripts/apply_corrections.py
```
Verified corrections live in `jee_database/data/corrections.json` (e.g. `JEE_MAIN_2024_04-09_SHIFT1_Q16` answer → 4; `JEE_MAIN_2024_01-31_SHIFT2_Q8` chapter → Thermodynamics) and are applied to the DB, JSONL exports and site payload.

## Notes / known extraction limits
- `bg` = original diagram; `nbg` = background-removed (transparent). `crop` = faithful question-region image.
- Chapter/topic are auto-tagged by syllabus keywords (baseline; refinable via `annotations` table).
- Repeats are conservative cross-paper matches on discriminative content (image-only boilerplate filtered).
- Some fractions, superscripts and roots are garbled in the PDF text layer. **If a question's text/options look odd, always inspect its `crop` image** (the faithful page crop) before solving. Claude's MCP tools (`search_questions`, `get_question`, `chapter_summary`) return both `question_text` and `crop`, and image paths for diagrams.
- Answer keys are parsed from the paper's printed key; if a key entry looks inconsistent with the options/statements (e.g. a statement-based MCQ), verify with the `crop` and correct the DB if needed.
