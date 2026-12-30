# JEE PYQ Database + MCP Server (for Claude)

A ready-to-query database of **JEE Main previous-year questions** (33 papers, 2024–2026 — MathonGo solved papers, ALLEN memory-based papers, 2026 Answers & Solutions, and GTM-12 model test) with an **MCP server** so Claude can search questions by chapter/topic, pull repeats, and get full question data (text, options, answer, diagram images) to summarize chapters and generate formulas & solving tricks.

## What's inside
- `jee_database/data/jee_questions.db` — SQLite (papers, questions, images, repeats, annotations + FTS)
- `jee_database/data/*.jsonl` — questions / mcq / numerical / diagram_based + papers/repeats/summary
- `jee_database/diagrams/` — diagram images, **two variants per diagram**: `*_bg.png` (original) and `*_nbg.png` (background-removed/transparent)
- `jee_database/crops/` — faithful crop of each question
- `jee_database/mcp_server/server.py` — MCP (stdio) server (stdlib only, no deps)
- `jee_database/scripts/` — rebuild pipeline

**Coverage (built):** 33 papers · 2623 questions (all with answers) · 1910 MCQ + 713 Numerical · 905 Physics / 852 Chemistry / 866 Mathematics · 807 diagram-based · 95 option-diagram MCQs · 1075 diagram images (bg+nbg) · chapter auto-tagged · 11 repeat groups (22 questions).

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
See [`PROMPT_FOR_CLAUDE.md`](PROMPT_FOR_CLAUDE.md) — the main copy-paste prompt: installs the MCP (if needed), then audits a chapter's PYQs and generates a data-verified "JEE Main 2027 Forecast & Mock Drill" PDF like `Biomolecules_2027_Forecast.pdf` (analytics, cheat sheet, 12-question mock drill, verified-PYQ appendix). Short variants for quick chapter summaries, repeats, topic search and paper view are included. Full design/methodology template: [`PROMPT_FORECAST_PDF.md`](PROMPT_FORECAST_PDF.md).

## Rebuild the database
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install pymupdf pillow pytesseract
# put the source zip in the repo root, then:
python jee_database/scripts/build_database.py --zip "JEE Main 2024 (04 Apr Shift 1) Previous Year Paper with Answer Keys - MathonGo.zip"
# refresh repeats only (no OCR):
python jee_database/scripts/refresh_repeats.py
# add the 2026 WhatsApp papers incrementally (keeps existing 2024/2025 data):
python jee_database/scripts/ingest_2026.py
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
- For the 21 Jan 2026 official paper, 15 diagram-only question numbers appear as blank stubs in the source PDF (no text or printed answer); only the 60 questions with printed answers are included. ALLEN memory-based papers contain only the questions recalled in each subject file.
