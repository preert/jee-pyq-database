# JEE PYQ Paper Builder (web)

Local web interface to browse the JEE question database, pick questions by chapter/topic/filters, and generate a printable PDF. Question crops are cleaned to remove the MathonGo banner/footer watermark.

## Run
```bash
# from repo root (uses the venv that has flask + pillow + pymupdf)
python3 jee_database/webapp/app.py
# open http://127.0.0.1:8765
```
Env vars:
- `JEE_DB` — path to `jee_questions.db` (default: `jee_database/data/jee_questions.db`)
- `PORT` — server port (default: 8765)

## What it does
- **Filter** by subject, year, type (MCQ/Numerical), diagram/repeated, and free-text search.
- **Pick by chapter**: tick chapters (with counts) and "Add chapter questions to selection" or "Generate PDF from chapters" (supports per-chapter limit + order).
- **Manual selection**: browse results, tick individual questions, generate PDF from selection.
- **PDF**: uses the (cleaned) question crop image per question + an answer-key page. Title/subtitle/filename configurable.
- **Watermark removal**: crops are auto-trimmed to the ink bounding box and OCR-scrubbed for `mathongo` footer/banner text (`clean=1` default; toggle in UI / `clean` flag in API).

## API
- `GET /api/chapters?subject=Physics`
- `GET /api/questions?subject=&chapter=&type=&year=&has_diagram=&repeated_only=1&q=&limit=&offset=`
- `GET /api/question/<id>`
- `GET /api/crop/<id>?clean=1|0`
- `POST /api/generate-pdf` JSON `{ "question_ids":[...], "title":"", "subtitle":"", "include_answers":true, "clean":true, "filename":"..." }` -> PDF

## Notes
- The PDF renders the question **crop image** (faithful) rather than reconstructed text, so garbled fractions/roots in the text layer don't leak into the paper.
- Watermark cleaning is heuristic (bbox trim + OCR paint-over of "mathongo"/links lines). If any watermark remnant remains on a specific crop, the raw crop is still available via `/api/crop/<id>?clean=0`.
