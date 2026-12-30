# Prompt for Claude — JEE Main Chapter Forecast & Mock Drill PDF

Copy the prompt below into Claude Code (or Claude Desktop with the `jee-questions` MCP connected). It reproduces the format, analytics rigor, and visual design of `00000115-Biomolecules_2027_Forecast.pdf` for **any JEE Main chapter/subject**, using the local PYQ database.

Reference output: `00000115-Biomolecules_2027_Forecast.pdf` (6 pages, A4, "JEE Main 2027 — Chemistry: Biomolecules Forecast & Mock Drill").

---

## The prompt

You are to create a **publication-quality, data-verified PDF report** of the type shown in the reference file `00000115-Biomolecules_2027_Forecast.pdf` — a "Data Science Analytics & Exam Forecast" report for one JEE Main chapter, ending with a fresh exam-style mock drill.

**My request:** [Optional — leave blank to be asked, or specify `SUBJECT` → `CHAPTER`, target `TARGET_YEAR`, output `OUTPUT_PATH`.]

### 0. Ask me to specify the chapter(s) first

**Before any audit, analysis, or PDF generation**, ask me to specify what to cover — do not assume a chapter. First call `stats` and `list_chapters` for Physics, Chemistry and Mathematics so you can show exact chapter names and question counts, then ask:
- **Subject & chapter(s)** (single or multiple; show a numbered menu grouped by subject so I can reply with numbers or names; also allow a free-text topic).
- **Target year** (default: 2027) and **output path/filename** (default: `./<Chapter>_<Year>_Forecast.pdf`).
- **One PDF per chapter or one combined PDF** (default: one PDF per chapter; combined = repeat the audit, analytics and mock drill for each chapter).
- **Sample scope:** 27 official MathonGo papers (default) or also include 2026 memory-based/model-test papers.
Wait for my answer before continuing. If I already specified subject + chapter(s) in my request, skip the question and echo back subject, chapter(s), target year and output path in one line to confirm.

### 0a. Data source & scope

- Local DB: `/Users/sandipkumarpatel/Study/JEE AI/jee_database/data/jee_questions.db` (SQLite). MCP server `jee-questions` exposes `stats`, `list_papers`, `list_chapters`, `search_questions`, `get_question`, `get_paper`, `get_repeated_questions`, `chapter_summary`. Use the MCP if available; otherwise query the SQLite DB directly with `python3`/`sqlite3`.
- Supporting assets: faithful question crops in `jee_database/crops/<PAPER_ID>/`, diagram PNGs (`bg`/`nbg`) in `jee_database/diagrams/<PAPER_ID>/`.
- **Default statistical sample = the 27 official MathonGo JEE Main papers** (`source = 'MathonGo'`: 2024 Jan 7 shifts, 2024 Apr 10 shifts, 2025 Jan 10 shifts; 2,280 questions; 75 Qs/paper in 2025, 90 in 2024). The DB also contains 2026 model-test / memory-based papers (`GTM12_MODEL_TEST_2026_01-08`, `*_ALLEN`, etc.); **exclude them from the headline n unless I explicitly ask to include them**, and state the exact `n` (papers, shifts, questions) in the header, subtitle, and every table caption. If I do ask to include 2026, separate "official" vs "memory-based/model-test" in the tables.
- Never hardcode counts from the reference PDF. **Every number in the report must be derived from the DB and reconcile with its tables.**

### 1. Data cleaning & manual audit (do this before any statistics)

Auto-tags in `questions.chapter` are unreliable: they under-count image/table-based questions and sweep in unrelated chapters that merely mention a keyword (e.g. "glucose", "acid"). Perform a full audit of all papers:

1. Pull all candidate rows by `chapter` **and** by keyword/topic search across `question_text`, `options_json`, `chapter`, `topic`, `tags_json`, `concepts_json` (plus `repeats`), so untagged questions are not missed.
2. Inspect every candidate against its **crop PNG** and `bg`/`nbg` diagram PNGs (especially diagram-only tables, match-lists, structures). OCR text garbles fractions, superscripts, roots, and chemical formulas — the crop is the source of truth.
3. Classify each candidate: **pure chapter question** (counted), **cross-chapter mention** (reported separately as a bonus, never added to pure `n`), **false positive** (removed), or **OCR duplicate / merged entry** (removed).
4. Record every removal and rescue with `question_id`, original tag, and one-line reason. Typical audit output: "REMOVED FALSE POSITIVES & DUPLICATES (N ROWS)" grouped by chapter/reason, and "RESCUED VIA CROP INSPECTION (N PURE + N CROSS-CH.)" with QIDs and what the crop revealed.
5. For each verified pure question, extract: QID, year/session/shift, question number & slot, `type` (MCQ/Numerical), format bucket, subtopic, answer, and the core concept tested. Verify any answer that looks inconsistent with the statement/options against its crop before trusting the stored key.

### 2. Analytics to compute and present

- **KPI strip (4 cards)** on page 1, each with a big black value, small uppercase label, and a one-line footnote: (a) shift hit rate `k / n` + 95% Wilson CI, (b) pure questions per shift + marks estimate, (c) compound-MCQ share in the latest session vs earlier session, (d) share of the largest subtopic.
- **95% Wilson score interval** for the hit rate: `p̂ = k/n`, `z = 1.96`; compute both per-session and for the pooled total. Show the formula/caveat in a compact "Statistical Methodology Caveat" callout: the forecast uses observed frequencies, the 2025 structural rule change (10→5 numericals per subject), and NCERT whitespace rotation; treat percentages as **directional probability bands, not exact point predictions**, and note which sessions/papers are absent from the DB.
- **Section 02 — Shift-Level Hit Rate & Paper Slot Pattern**: table with Exam Session | Shifts | Pure Qs | Hit Rate | 95% Wilson CI | Cross-Ch. | Observed Question Slot (e.g. `Q50 (8), Q60 (2)`). Add a bold "Why This Chapter Has High ROI" line and the methodology caveat.
- **Section 03 — Subtopic Breakdown Summary (Pure, n = …)**: Subtopic | Total | Share | per-session counts | Trend & Notes. Trend badges such as `RISING`, `DOUBLED '25`, `STEADY`, `OVERDUE`, `RARE`, `MIXED` with short evidence.
- **Section 04 — Visual Trend Analytics**: three clean inline-SVG/CSS charts, each with a title and a one-sentence takeaway:
  1. Grouped bar chart: subtopic frequency by session.
  2. Structural format shift (earlier sessions vs latest session): buckets = Direct MCQ, Multi-Statement (A–E), Statement I/II & Assertion–Reason, Match List, Structure/Diagram MCQ, Numerical. Show percentage deltas with ▲/▼ and explicitly call out the compound-MCQ jump (Multi-Stmt + Statement I/II + Match List) and the numericals 10→5 rule.
  3. Projected `TARGET_YEAR` subtopic probability **bands** (e.g. `35%–40%`), as horizontal range bars, with short notes on overdue concepts. Bands must be justified from base rates, momentum, and zero-hit NCERT whitespace.
- **Section 05 — Prime NCERT Whitespace (Due for `TARGET_YEAR` Rotation)**: table of under-tested / 0-hit NCERT topics: Under-Tested NCERT Area | 2024–25 Hits | Exact Concepts to Lock Down | Likely `TARGET_YEAR` Format. Follow with a "Predicted `TARGET_YEAR` Paper Profile" line (probability of appearing, dominant format mix, numerical likelihood).
- **Section 06 — High-Yield Cheat Sheet & Exam Traps (Derived from PYQs)**: 5–6 numbered compact blocks with mini-tables, reaction/reagent matrices, master linkage/deficiency/comparison tables, mnemonics, and D/L or structure tricks. Cite relevant QIDs in each heading (e.g. `Tested: 2024_01-31_S1_Q50, 2025_01-28_S1_Q51`). Explicitly label common traps (`TRAP: …`) and include any needed Fischer projection / structure diagram as crisp inline SVG or a text-aligned diagram — never an unreadable ASCII mess.
- **Section 07 — Fresh `TARGET_YEAR`-Level Practice Set (12 Questions)**: `Q1–Q9` single-correct MCQs (+4 / −1), `Q10–Q12` Integer/Numerical (+4 / 0). Mix the formats predicted in Section 05 (Statement I/II, Assertion–Reason, Multi-Statement A–E, Match List, structure diagram, Numerical) and emphasize the overdue NCERT whitespace. All 12 must be **new, original questions** (not verbatim PYQs), NCERT-accurate, with exactly one unambiguous answer and plausible distractors. Tag each question with a small indigo format badge + subtopic (and `OVERDUE TARGET_YEAR` where applicable). Render Match List / comparison data in mini-tables inside the question card. **No answers on the question pages**; include timing instructions ("attempt all 12 timed, ~12 minutes, before flipping").
- **Section 08 — Answer Key & Concise Explanations**: a compact key grid (`Q1 (3) … Q12 4`) followed by one tight paragraph per question justifying the answer *and* the key distractors, with the underlying NCERT fact/formula stated explicitly. Re-solve every question yourself to verify the key.
- **Section 09 — Quick Appendix: All N Verified Pure PYQs (2024–2025 Jan)**: Question ID | Subtopic | Format | Ans | Core Tested Concept. Mark crop-rescued rows with `*` and add a footnote listing the excluded cross-chapter bonuses (with QIDs and what they test).

### 3. Visual design & PDF production spec (match the reference closely)

- **A4 portrait** (595 × 842 pt). Typical length **6 pages** (allow 6–8 if the topic needs it), with no orphaned headings, no split question cards, and no clipped text; running header `JEE Main TARGET_YEAR Forecast · SUBJECT > CHAPTER (Source: jee_questions.db, n=… shifts)` and footer `Page X of N` on pages 2+; `Page 1 of N` + source line on the cover-style page 1.
- **Production method**: write a single self-contained HTML file with `@page { size: A4; margin: ... }` and print CSS (`break-inside: avoid` on cards/tables/rows, `break-after: avoid` on headings), then print to PDF with headless Chrome/Chromium (`--headless=new --no-sandbox --disable-gpu --print-to-pdf=...`) or Playwright. No external fonts, CDN CSS, or network images — everything inline. Use system fallbacks: `Segoe UI, -apple-system, Arial, sans-serif` for body, `Consolas, ui-monospace, monospace` for QIDs, `Cambria Math / serif` for chemical formulas where helpful.
- **Palette** (exact tokens from the reference):
  - Text: `#0f172a` (headings/hero), `#1e293b` (body), `#334155` (bold table cells), `#475569` (labels), `#64748b` (muted/captions), `#ffffff` (on dark fills).
  - Surfaces/borders: `#ffffff` page, `#f8fafc` and `#f0fdfa` zebra rows, `#f1f5f9` soft fills, `#e2e8f0` hairlines, `#cbd5e1` card borders.
  - Brand accents: `#0f766e` teal (section rules, chart bars, rescue headings), `#0f172a` navy (table headers, KPI value, badges), `#f59e0b` / `#fbbf24` amber (hero eyebrow + accent rule, warnings).
  - Status badges (text on tint): rose `#9f1239` on `#ffe4e6` (RISING / trap), indigo `#3730a3` on `#e0e7ff` (DOUBLED / format tags), teal `#115e59` on `#ccfbf1` (STEADY), amber `#92400e` on `#fef3c7` (OVERDUE / caveat), slate `#334155` on `#f1f5f9` (RARE / MIXED).
- **Page 1 header**: dark navy `#0f172a` hero band, letter-spaced amber eyebrow `J E E M A I N 2 0 2 7 · D A T A S C I E N C E A N A L Y T I C S & E X A M F O R E C A S T`, 20pt heavy white title `SUBJECT: CHAPTER`, 1-line subtitle describing the report, source chips (`Source: jee_questions.db (Official PYQs)`, `27 Papers · 2,280 Questions`, session counts, `Prepared: <month year>`), and a thin amber rule below. Then the 4 KPI cards, then numbered sections `01`–`03`.
- **Section headings**: navy square number badge (`01`..`09`, white bold) + 10.6pt heavy `#0f172a` title, followed by a 0.75pt `#0f766e` accent rule. Body ~7.2–7.6pt, table cells ~7.3pt, badges/captions ~6.2–6.6pt — compact, dense, magazine-like, **not** large-slide typography.
- **Tables**: `#0f172a` header with white bold text, zebra `#f8fafc` / `#f0fdfa` body rows, thin `#e2e8f0` cell borders, right/center-align numeric columns, no horizontal overflow.
- **Question cards**: white with 0.75pt `#cbd5e1` border, `Q1.` in 8.3pt heavy `#0f172a`, small uppercase indigo format tag + muted subtopic tag, thin `#e2e8f0` divider, options `(1)…(4)` stacked cleanly, mini-tables for List-I/List-II. Strip any MathonGo banner/watermark if you ever embed a crop; prefer clean vector/text reproduction.
- **Charts**: inline SVG only, crisp horizontal/vertical bars with value labels and a legend; no external assets, no raster screenshots.

### 4. Verification before delivering

1. Open the generated PDF with PyMuPDF (`pymupdf` / `fitz`) and check: page count, that all 9 numbered sections and all 12 questions + explanations + appendix are present, and that no text is clipped, overlapping, or split across a page boundary inside a card/table.
2. Reconcile the arithmetic: sum of subtopic totals = pure Qs; percentages sum to ~100%; session hit rates and Wilson CIs match the counts; format-shift percentages match the verified set; mock-drill answer key matches the explanations.
3. Search the extracted text for `TODO`, `TBD`, `Lorem`, `undefined`, `NaN`, or placeholder strings — none may remain.
4. Report back: output path, page count, audit summary (`removed false positives/duplicates` and `rescued via crop`, with QIDs), and the headline forecast numbers. Do **not** modify the database.

### 5. Guardrails

- Derive all statistics from the DB; if a fact or count cannot be verified, say so rather than guessing.
- When text/options/answers look odd or self-contradictory, inspect the crop PNG before using them.
- Keep the mock drill original and NCERT-faithful; do not copy PYQ wording verbatim.
- Keep the 2027 projections explicitly labelled as forecast bands with the methodology caveat, not certainties.

---

## Short variants

- **Ask me which chapter(s) first (recommended when you haven't picked one):**
  > Use the `PROMPT_FORECAST_PDF.md` workflow. First call `list_chapters` and ask me to pick the subject and chapter(s) (single or multiple), target year, output path, and one-PDF-per-chapter vs combined — then generate the forecast PDF(s).

- **Different chapter:**
  > Use the `PROMPT_FORECAST_PDF.md` full prompt. My request: `Physics` → `Current Electricity`, target exam `2027`, save as `./Current_Electricity_2027_Forecast.pdf`.

- **Include 2026 memory-based papers as a separate column:**
  > Use the `PROMPT_FORECAST_PDF.md` full prompt for `Chemistry` → `Coordination Compounds`, target `2027`. Include the 2026 papers too, but keep `source='MathonGo'` (27 official shifts) as the headline `n` and show 2026 memory-based/model-test counts in a separate clearly-labelled column/sensitivity check.

- **Short version (if Claude has already seen the reference PDF):**
  > Generate a PDF in the exact style, section structure, and visual design of `00000115-Biomolecules_2027_Forecast.pdf` for `SUBJECT` → `CHAPTER`, target `2027`. Audit the local `jee_questions.db` (removing false positives/duplicates and rescuing mis-tagged questions via crop PNGs), compute hit rates with 95% Wilson CIs, subtopic/format trends, NCERT whitespace, a cheat sheet with QID citations, a fresh 12-question mock drill + explanations, and a full verified-PYQ appendix. Output to `./CHAPTER_2027_Forecast.pdf` and verify the rendered PDF with PyMuPDF.
