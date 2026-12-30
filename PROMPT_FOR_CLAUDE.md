# Prompt for Claude (copy-paste)

Copy the prompt below into Claude Code (or Claude Desktop with the MCP connected). It tells Claude to install the JEE MCP (if not already installed) and then produce a **data-verified "JEE Main 2027 Forecast & Mock Drill" PDF** in the exact style of `00000115-Biomolecules_2027_Forecast.pdf` (see also [`PROMPT_FORECAST_PDF.md`](PROMPT_FORECAST_PDF.md) for the full design/methodology template).

---

## The prompt

You have access to a local JEE Main previous-year-question database via the MCP server `jee-questions` (repo: https://github.com/preert/jee-pyq-database, local clone: `~/.jee-pyq-database`, DB: `~/.jee-pyq-database/jee_database/data/jee_questions.db`; in this workspace also `/Users/sandipkumarpatel/Study/JEE AI/jee_database/data/jee_questions.db`).

**If the `jee-questions` MCP/tools are NOT available, install it yourself first (then tell me to restart the session) by running:**
```bash
git clone https://github.com/preert/jee-pyq-database.git ~/.jee-pyq-database 2>/dev/null || git -C ~/.jee-pyq-database pull
claude mcp add jee-questions -- python3 ~/.jee-pyq-database/jee_database/mcp_server/server.py
```
(If `claude mcp add` isn't available, add this to `~/Library/Application Support/Claude/claude_desktop_config.json` under `mcpServers` and ask me to restart Claude Desktop:
`"jee-questions": {"command":"python3","args":["$HOME/.jee-pyq-database/jee_database/mcp_server/server.py"],"env":{"JEE_DB":"$HOME/.jee-pyq-database/jee_database/data/jee_questions.db"}}`)

**Once the MCP is available, do this:**

0. **ASK ME TO SPECIFY THE CHAPTER(S) BEFORE DOING ANY AUDIT OR PDF WORK — do not assume a chapter and do not start generating.** First call `stats` and `list_chapters` for Physics, Chemistry and Mathematics so you can offer exact chapter names (with question counts). Then ask me, clearly and concisely:
   - **Subject & chapter(s):** which subject and which chapter(s) to cover? Show the exact chapter names/counts as a numbered list or short menu grouped by subject so I can pick by number or name; allow multiple chapters, and offer "free-text topic" as an option.
   - **Target year** (default: 2027) and **output path / filename** (default: `./<Chapter>_<Year>_Forecast.pdf`).
   - **One PDF per chapter or one combined PDF** (default: one PDF per chapter; if combined, repeat the audit/analytics/mock drill per chapter).
   - **Sample scope:** 27 official MathonGo papers only (default) or also include the 2026 model-test / memory-based papers.
   Wait for my answer before proceeding. **Exception:** if I already named the subject and chapter(s) in my request, skip the question, echo back the subject, chapter(s), target year and output path in one line to confirm, and continue.
1. Confirm the chosen chapter names/counts against `list_chapters(subject)`; query the SQLite DB directly if MCP tools are missing a field.
2. **Scope:** use the 27 official MathonGo JEE Main papers (`source='MathonGo'`: 2024 Jan 7, 2024 Apr 10, 2025 Jan 10 shifts; 2,280 Qs) as the headline sample unless I say otherwise. The DB also has 2026 model-test / memory-based papers — exclude them from `n` unless explicitly requested. State the exact `n` in the header, subtitle, and table captions.
3. **Manual audit before any statistics.** Auto-tags under-count image/table questions and include unrelated chapters that merely mention a keyword. Pull candidates by chapter *and* topic/keyword search, then inspect every candidate against its faithful crop PNG (`jee_database/crops/<PAPER_ID>/`) and `bg`/`nbg` diagram PNGs:
   - remove false positives and OCR duplicates/merged entries,
   - rescue untagged or mis-tagged pure questions (especially diagram/match-list ones),
   - separate **pure questions** from **cross-chapter mentions** (bonuses listed separately, never added to pure `n`),
   - record every removal/rescue with `question_id` and reason.
   - For each pure question record: QID, session/shift, slot, MCQ/Numerical, format, subtopic, answer, core concept. **Watch for extraction errors:** fractions, superscripts, roots and answers are sometimes garbled — verify against the crop rather than blindly trusting the text layer or stored key.
4. **Compute and present these analytics** (every number derived from the DB; none copied from the reference PDF):
   - 4 KPI cards: shift hit rate `k/n` + 95% Wilson CI (`z=1.96`, per session and pooled), pure Qs/shift + marks estimate, compound-MCQ share in latest session vs earlier, largest subtopic share.
   - Shift-level table: Exam Session | Shifts | Pure Qs | Hit Rate | 95% Wilson CI | Cross-Ch. | Observed Question Slot, plus a "Why this chapter has high ROI" line and a **Statistical Methodology Caveat** (2025 10→5 numerical rule, missing sessions, forecast = directional bands, not exact predictions).
   - Subtopic breakdown (counts, share, per-session, trend badges like `RISING`/`STEADY`/`OVERDUE`).
   - 3 inline charts: subtopic frequency by session; structural format shift (Direct MCQ, Multi-Statement A–E, Statement I/II & Assertion–Reason, Match List, Structure/Diagram, Numerical) with ▲/▼ deltas and the 2025 numerical rule change; projected target-year probability **bands** (ranges, not point values).
   - Prime NCERT whitespace: under-tested / 0-hit topics, exact concepts to lock down, likely target-year format, plus a predicted paper profile.
   - High-yield cheat sheet & exam traps: 5–6 numbered blocks (reaction/reagent matrices, master tables, mnemonics, structure/Fischer tricks) with QID citations and explicit `TRAP:` labels.
5. **Fresh 12-question mock drill** (Q1–Q9 single-correct MCQ +4/−1; Q10–Q12 Integer/Numerical +4/0): original, NCERT-accurate, unambiguous questions matching the predicted format mix and overdue whitespace — not verbatim PYQs. Tag each with format + subtopic; no answers on question pages. Final section: compact answer-key grid + one concise explanation per question justifying the answer and key distractors; re-solve all 12 to verify.
6. **Appendix:** table of all verified pure PYQs (Question ID | Subtopic | Format | Ans | Core Tested Concept), `*` for crop-rescued rows, footnote listing excluded cross-chapter bonuses with QIDs.
7. **Build the PDF** matching the reference design: A4 portrait, 6 pages typical (6–8 allowed), no split cards/tables or clipped text; `Page X of N` footer and running header `JEE Main <YEAR> Forecast · <SUBJECT> > <CHAPTER> (Source: jee_questions.db, n=… shifts)`. Write one self-contained HTML file with print CSS (`@page`, `break-inside: avoid`), inline SVG charts, and inline system-font fallbacks (`Segoe UI, Arial`, `Consolas`), then print with headless Chrome/Chromium (`--headless=new --no-sandbox --disable-gpu --print-to-pdf=...`) or Playwright. Palette: `#0f172a` navy hero/table headers, `#1e293b` body, `#475569`/`#64748b` labels, `#0f766e` teal section rules & bars, `#f59e0b`/`#fbbf24` amber accent & eyebrow, `#f8fafc`/`#f0fdfa` zebra rows, `#e2e8f0`/`#cbd5e1` borders, colored status badges (rose `#9f1239` on `#ffe4e6`, indigo `#3730a3` on `#e0e7ff`, teal `#115e59` on `#ccfbf1`, amber `#92400e` on `#fef3c7`). Compact dense typography (~7.2–7.6pt body, ~7.3pt tables, 20pt hero title), numbered badges `01`–`09`, KPI cards, bordered question cards. No external assets or MathonGo watermarks.
8. **Verify before delivering:** open the PDF with PyMuPDF (`pymupdf`/`fitz`) to check page count, presence of all 9 sections / 12 questions / appendix, no overflow or clipping; reconcile all sums and percentages; ensure no `TODO`/placeholder text remains. Report the output path, page count, audit summary (removed/rescued QIDs), and headline forecast numbers. Do **not** modify the database.

**My request:** [OPTIONAL — e.g. "Generate JEE Main 2027 Forecast & Mock Drill PDFs" (leave the chapter unspecified and ask me), or "Chemistry > Coordination Compounds, target 2027, save as ./Coordination_Compounds_2027_Forecast.pdf" (skip the question and confirm).]

---

## Short variants

- **Ask me which chapter(s) first (recommended when I haven't picked one):**
  > Use the jee-questions MCP and the full forecast-PDF workflow above. First call `list_chapters`, show me the exact chapter names/counts grouped by subject, and ask me to specify the subject and chapter(s) (multiple allowed), target year, output path, and one PDF per chapter vs combined. Wait for my answer before auditing or generating anything.

- **Forecast PDF for a chapter:**
  > Use the jee-questions MCP and the full audit → analytics → mock drill → HTML/CSS-to-PDF workflow above for Physics > "Current Electricity", target 2027, save as `./Current_Electricity_2027_Forecast.pdf`.

- **Chapter summary + formulas + tricks (no PDF):**
  > Use the jee-questions MCP. For Mathematics chapter "Matrices & Determinants", call chapter_summary (sample_limit 40) and give: chapter summary, all key formulas, fast-solving tricks, common traps, and the repeated/high-yield questions with answers.

- **Most repeated questions:**
  > Use the jee-questions MCP. Call get_repeated_questions (min_count 2) for Physics and list each repeated question with its years/shifts, the answer, and the concept it tests.

- **Find questions on a topic:**
  > Use the jee-questions MCP. Search questions for subject Chemistry, chapter "Electrochemistry", include diagrams, and explain how to solve the top 10.

- **Paper view:**
  > Use the jee-questions MCP. Get paper JEE_MAIN_2024_04-04_SHIFT1 and list Q1-Q10 with answers.
