# JEE Questions MCP Server

MCP (stdio) server that lets Claude query the JEE question database:
search by chapter/topic/subject/text, get full question records (text, options,
answer, diagram image paths bg+nbg), and fetch repeat/high-yield questions.
Use it to summarize chapters and derive formulas & solving tricks.

## Database
- SQLite: `jee_database/data/jee_questions.db` (default)
- Source build: `python jee_database/scripts/build_database.py --zip "<zip>"`

## Tools
- `stats` — overall counts (papers/questions/subjects/years/diagram/repeats)
- `list_papers` — papers (optional `year`)
- `list_chapters` — chapter list with counts (MCQ/numerical/diagram/repeated). **Call this first to discover exact chapter names.**
- `search_questions` — filter by `subject`, `chapter`, `topic`, `qtype` (MCQ|Numerical), `year`, `paper_id`, `has_diagram`, `repeated_only`, or free-text `query` (FTS). Returns questions with text/options/answer/metadata.
- `get_question` — one question by `question_id` (full record + diagram image paths + repeat-group members)
- `get_paper` — a paper and all its questions
- `get_repeated_questions` — repeat groups (same/similar question seen again) with member questions and repeat counts
- `chapter_summary` — **best for studying**: counts + year spread + repeated questions + a rich sample (text+options+answer+diagram paths) for a subject/chapter/topic. Feed the sample to Claude to summarize the chapter and extract formulas & tricks.

## Run (stdio)
```bash
/Users/sandipkumarpatel/Study/JEE\ AI/.venv/bin/python \
  /Users/sandipkumarpatel/Study/JEE\ AI/jee_database/mcp_server/server.py
# or with explicit DB:
JEE_DB="/Users/sandipkumarpatel/Study/JEE AI/jee_database/data/jee_questions.db" python server.py
```

## Claude Desktop config
Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "jee-questions": {
      "command": "/private/var/folders/71/2rd90h256tv_bt_rk5841wcm0000gn/T/opencode/venv/bin/python",
      "args": ["/Users/sandipkumarpatel/Study/JEE AI/jee_database/mcp_server/server.py"],
      "env": {
        "JEE_DB": "/Users/sandipkumarpatel/Study/JEE AI/jee_database/data/jee_questions.db"
      }
    }
  }
}
```
(Use your preferred Python venv; it only needs the stdlib + sqlite3.)

## Claude Code (CLI)
```bash
claude mcp add jee-questions -- \
  /private/var/folders/71/2rd90h256tv_bt_rk5841wcm0000gn/T/opencode/venv/bin/python \
  "/Users/sandipkumarpatel/Study/JEE AI/jee_database/mcp_server/server.py"
```

## Example prompts (once connected)
- "List Physics chapters and which have the most repeated questions."
- "Use chapter_summary for Physics > Electrostatics and give me a formula sheet + tricks to solve fast."
- "Show repeated Mathematics questions (min_count 2) and the concepts they test."
- "Search questions for chapter 'Current Electricity' year 2024, include diagrams."
- "Get question JEE_MAIN_2024_04-04_SHIFT1_Q5 and show its diagram images."

## Notes / known extraction limits
- `bg` = original diagram image; `nbg` = background-removed (transparent) variant. Both paths are absolute.
- `crop` is a faithful page-region image of the whole question (best for viewing).
- Some fractions, superscripts and roots are garbled in the PDF text layer — if text/options look odd, inspect `crop`. Similarly, if a printed answer key looks inconsistent with the options/statements, verify with `crop` (e.g. `JEE_MAIN_2024_04-09_SHIFT1_Q16` was corrected from option 3 to 4).
- Chapter/topic are auto-tagged by syllabus keywords (good baseline); refine via `annotations` table if needed. Example manual fix: `JEE_MAIN_2024_01-31_SHIFT2_Q8` (gas internal energy) corrected from `Ray Optics` to `Thermodynamics`.
- Repeats are cross-paper exact/template/fuzzy matches on discriminative question content (generic boilerplate like "Match List I/II" is ignored).
