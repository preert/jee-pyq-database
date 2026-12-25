#!/usr/bin/env python3
"""Local web app to browse JEE PYQ DB and generate practice-paper PDFs.

- Browse/filter questions by year/subject/chapter/type/diagram/repeated/text
- Select questions and generate a printable/downloadable PDF
- Removes MathonGo watermark/banner from question crops by repainting the
  detected footer/header bands onto a clean canvas.

Run:
  python3 jee_database/webapp/app.py
  # then open http://127.0.0.1:8765
"""
from __future__ import annotations

import io
import json
import os
import sqlite3
import textwrap
import time
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]        # .../JEE AI
DB_PATH = Path(os.environ.get("JEE_DB", ROOT / "jee_database" / "data" / "jee_questions.db"))
SITE_DIR = ROOT / "jee_database" / "site"
DATA_DIR = ROOT / "jee_database" / "data"

app = Flask(__name__, static_folder="static", static_url_path="/static")


# ------------------------------------------------------------------ DB
def db():
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def _json(v, default):
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except Exception:
        return default


# ------------------------------------------------------------------ watermark removal / crop cleaning
# MathonGo prints: a top banner "JEE Main 20xx ..." + "Question Paper MathonGo"
# and a bottom promo footer. Our crops are per-question page slices (white bg,
# black text). We clean by:
#  1) locate the actual ink bounding box (non-near-white pixels)
#  2) drop ink rows very near the top/bottom margins that are clearly banner/footer
#     bands (isolated, small height) OR simply crop to the content bbox with a
#     small margin — which removes the stray footer text that sits at the very
#     bottom of some crops. The banner is rarely inside a per-question crop; the
#     footer promo line sometimes leaks in.
#  3) additionally inpaint any remaining "mathongo"/"mathon go"/"links.mathongo"
#     text regions detected by OCR (best-effort).

FOOTER_PATTERNS = ("mathongo", "mathon go", "links.mathongo", "most relevant test",
                   "question paper", "jee main 2024", "jee main 2025")


def _clean_crop_bytes(abs_path: Path) -> bytes:
    im = Image.open(abs_path).convert("RGB")
    w, h = im.size
    px = im.load()

    # ink bounding box (anything not near-white)
    minx, miny, maxx, maxy = w, h, 0, 0
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if r < 248 or g < 248 or b < 248:
                if x < minx: minx = x
                if y < miny: miny = y
                if x > maxx: maxx = x
                if y > maxy: maxy = y
    if maxx <= minx or maxy <= miny:
        out = io.BytesIO(); im.save(out, format="PNG"); return out.getvalue()

    # margin
    pad = 10
    top = max(0, miny - pad)
    bottom = min(h, maxy + pad)
    left = max(0, minx - pad)
    right = min(w, maxx + pad)

    # Trim a tiny bottom band if it contains only faint/isolated pixels (footer leak)
    # Heuristic: if the lowest ink row is within 18px of bottom and the band above
    # it has a clear >=6px white gap, drop the bottom band.
    band = 18
    if bottom > band + 20:
        # check for a white separator row just above the last ink cluster
        # scan upward from bottom ink
        last_ink = maxy
        # find gap
        gap_start = None
        for y in range(last_ink, max(0, last_ink - 40), -1):
            row_ink = any((px[x, y][0] < 245 or px[x, y][1] < 245 or px[x, y][2] < 245)
                          for x in range(minx, maxx + 1))
            if not row_ink:
                gap_start = y
                break
        if gap_start is not None:
            # if there's a small ink cluster below the gap near very bottom, drop it
            below_ink = any(any((px[x, y][0] < 245 or px[x, y][1] < 245 or px[x, y][2] < 245)
                                 for x in range(minx, maxx + 1))
                             for y in range(gap_start + 1, min(h, last_ink + 2)))
            above_ink_rows = sum(1 for y in range(max(0, gap_start - 30), gap_start)
                                 if any((px[x, y][0] < 245 or px[x, y][1] < 245 or px[x, y][2] < 245)
                                        for x in range(minx, maxx + 1)))
            # if below-gap content is short and separated, it's likely footer junk
            if below_ink and above_ink_rows > 5 and (last_ink - gap_start) < 35:
                bottom = min(bottom, gap_start + 2)

    # Also trim a top stray banner band (rare inside question crop)
    if top < miny + 2 and miny < 40:
        # look for a white gap below a small top band
        first_ink = miny
        gap = None
        for y in range(first_ink, min(h, first_ink + 50)):
            row_ink = any((px[x, y][0] < 245 or px[x, y][1] < 245 or px[x, y][2] < 245)
                          for x in range(minx, maxx + 1))
            if not row_ink:
                gap = y
                break
        if gap is not None and (gap - first_ink) < 28 and (maxy - gap) > 40:
            top = gap + 1

    cropped = im.crop((left, top, right, bottom))

    # Best-effort OCR scrub: if "mathongo" appears, paint that line white
    try:
        import pytesseract
        data = pytesseract.image_to_data(cropped, config='--psm 6', output_type=pytesseract.Output.DICT)
        draw = ImageDraw.Draw(cropped)
        cw, ch = cropped.size
        for i, txt in enumerate(data.get('text', [])):
            t = (txt or '').strip().lower()
            if not t:
                continue
            if any(pat in t for pat in ('mathongo', 'mathon', 'ongo', 'links.mathongo')):
                x, y, bw, bh = data['left'][i], data['top'][i], data['width'][i], data['height'][i]
                # expand to whole line band
                pad2 = 4
                draw.rectangle([0, max(0, y - pad2), cw, min(ch, y + bh + pad2)], fill=(255, 255, 255))
    except Exception:
        pass

    out = io.BytesIO()
    cropped.save(out, format="PNG", optimize=True)
    return out.getvalue()


# ------------------------------------------------------------------ API
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/papers")
def api_papers():
    con = db()
    rows = [dict(r) for r in con.execute(
        "SELECT paper_id, exam, year, date, shift, session, num_pages, question_count, answer_key_count "
        "FROM papers ORDER BY year DESC, date, shift")]
    con.close()
    return jsonify(rows)


@app.get("/api/chapters")
def api_chapters():
    subject = request.args.get("subject")
    where = "WHERE chapter IS NOT NULL AND chapter!=''"
    args = []
    if subject:
        where += " AND subject=?"; args.append(subject)
    con = db()
    rows = [dict(r) for r in con.execute(
        f"""SELECT subject, chapter, COUNT(*) AS question_count,
                   SUM(CASE WHEN type='MCQ' THEN 1 ELSE 0 END) AS mcq,
                   SUM(CASE WHEN type='Numerical' THEN 1 ELSE 0 END) AS numerical,
                   SUM(CASE WHEN has_diagram=1 OR options_are_diagrams=1 THEN 1 ELSE 0 END) AS diagram_based,
                   SUM(CASE WHEN repeat_count>1 THEN 1 ELSE 0 END) AS repeated
            FROM questions {where}
            GROUP BY subject, chapter
            ORDER BY subject, question_count DESC, chapter""", tuple(args))]
    con.close()
    return jsonify(rows)


@app.get("/api/questions")
def api_questions():
    subject = request.args.get("subject")
    chapter = request.args.get("chapter")
    qtype = request.args.get("type")
    year = request.args.get("year", type=int)
    paper_id = request.args.get("paper_id")
    has_diagram = request.args.get("has_diagram")
    repeated_only = request.args.get("repeated_only") == "1"
    qtext = request.args.get("q")
    limit = min(max(request.args.get("limit", 100, type=int), 1), 500)
    offset = max(request.args.get("offset", 0, type=int), 0)

    clauses, args = [], []
    if subject:
        clauses.append("subject=?"); args.append(subject)
    if chapter:
        clauses.append("chapter=?"); args.append(chapter)
    if qtype:
        clauses.append("type=?"); args.append(qtype)
    if year:
        clauses.append("year=?"); args.append(year)
    if paper_id:
        clauses.append("paper_id=?"); args.append(paper_id)
    if has_diagram == "1":
        clauses.append("(has_diagram=1 OR options_are_diagrams=1)")
    elif has_diagram == "0":
        clauses.append("(has_diagram=0 AND options_are_diagrams=0)")
    if repeated_only:
        clauses.append("repeat_count>1")
    if qtext:
        # FTS
        con = db()
        fts = [r["question_id"] for r in con.execute(
            "SELECT question_id FROM questions_fts WHERE questions_fts MATCH ? LIMIT 800", (qtext,)).fetchall()]
        con.close()
        if fts:
            ph = ",".join("?" for _ in fts)
            clauses.append(f"question_id IN ({ph})"); args.extend(fts)
        else:
            clauses.append("question_text LIKE ?"); args.append(f"%{qtext}%")

    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    con = db()
    total = con.execute(f"SELECT COUNT(*) FROM questions {where}", tuple(args)).fetchone()[0]
    rows = [dict(r) for r in con.execute(
        f"""SELECT question_id,paper_id,exam,year,date,shift,session,question_number,local_number,
                   subject,section,type,question_text,options_json,answer,answer_type,
                   has_diagram,options_are_diagrams,diagram_count,crop,page_start,page_end,
                   chapter,topic,repeat_group,repeat_count,repeat_type
            FROM questions {where}
            ORDER BY year DESC,date,shift,question_number LIMIT ? OFFSET ?""",
        tuple(args + [limit, offset]))]
    con.close()
    for r in rows:
        r["options"] = _json(r.pop("options_json", None), {})
        r["has_diagram"] = bool(r["has_diagram"])
        r["options_are_diagrams"] = bool(r["options_are_diagrams"])
        # expose crop URL
        r["crop_url"] = f"/api/crop/{r['question_id']}?clean=1"
        r["crop_raw_url"] = f"/api/crop/{r['question_id']}?clean=0"
    return jsonify({"total": total, "count": len(rows), "offset": offset, "questions": rows})


@app.get("/api/question/<qid>")
def api_question(qid):
    con = db()
    r = con.execute("SELECT * FROM questions WHERE question_id=?", (qid,)).fetchone()
    if not r:
        con.close(); return jsonify({"error": "not found"}), 404
    q = dict(r)
    q["options"] = _json(q.pop("options_json", None), {})
    q["diagram_keywords"] = _json(q.pop("diagram_keywords_json", None), [])
    imgs = [dict(x) for x in con.execute(
        "SELECT kind,page,rect_json,bg,nbg,width,height,option_label FROM images WHERE question_id=? ORDER BY image_id", (qid,))]
    con.close()
    for im in imgs:
        im["rect"] = _json(im.pop("rect_json", None), None)
    q["images"] = imgs
    q["crop_url"] = f"/api/crop/{qid}?clean=1"
    return jsonify(q)


@app.get("/api/crop/<qid>")
def api_crop(qid):
    clean = request.args.get("clean", "1") != "0"
    con = db()
    r = con.execute("SELECT crop FROM questions WHERE question_id=?", (qid,)).fetchone()
    con.close()
    if not r or not r["crop"]:
        return ("not found", 404)
    p = ROOT / r["crop"]
    if not p.exists():
        return ("missing file", 404)
    if not clean:
        return send_file(p, mimetype="image/png")
    try:
        data = _clean_crop_bytes(p)
        return send_file(io.BytesIO(data), mimetype="image/png",
                         download_name=f"{qid}.png")
    except Exception:
        return send_file(p, mimetype="image/png")


@app.get("/api/image")
def api_image():
    # serve a diagram image by relative path (bg/nbg) under repo root
    rel = request.args.get("path", "")
    if not rel:
        return ("missing", 400)
    p = (ROOT / rel).resolve()
    if not str(p).startswith(str(ROOT.resolve())) or not p.exists():
        return ("not found", 404)
    return send_file(p)


# ------------------------------------------------------------------ PDF generation
def _load_font(size: int):
    for name in ("Arial.ttf", "Helvetica.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def build_paper_pdf(question_ids: list[str], title: str, subtitle: str,
                    include_answers: bool, clean: bool, columns: int = 1) -> bytes:
    con = db()
    qs = []
    for qid in question_ids:
        r = con.execute("SELECT * FROM questions WHERE question_id=?", (qid,)).fetchone()
        if r:
            qs.append(dict(r))
    con.close()

    # Render pages as images then bundle into a PDF (reliable, no font/shape deps)
    page_w, page_h = 1240, 1754  # ~A4 @ 150dpi
    margin = 60
    font = _load_font(22)
    font_b = _load_font(24)
    font_s = _load_font(18)
    font_title = _load_font(34)

    pages: list[Image.Image] = []

    def new_page():
        im = Image.new("RGB", (page_w, page_h), "white")
        dr = ImageDraw.Draw(im)
        return im, dr, margin

    im, dr, y = new_page()

    # header
    dr.text((margin, y), title or "JEE Main Practice Paper", fill=(0, 0, 0), font=font_title)
    y += 46
    if subtitle:
        dr.text((margin, y), subtitle, fill=(60, 60, 60), font=font_s)
        y += 28
    dr.text((margin, y), f"Questions: {len(qs)}    Generated: {time.strftime('%Y-%m-%d %H:%M')}", fill=(60, 60, 60), font=font_s)
    y += 24
    dr.line([(margin, y), (page_w - margin, y)], fill=(0, 0, 0), width=2)
    y += 18

    def ensure_space(need):
        nonlocal im, dr, y
        if y + need > page_h - margin:
            pages.append(im)
            im, dr, y = new_page()

    for idx, q in enumerate(qs, 1):
        # question header
        subj = q.get("subject") or ""
        ch = q.get("chapter") or ""
        meta = f"Q{idx}.  [{subj}{' / ' + ch if ch else ''}]  ({q.get('type','')}, {q.get('year','')} {q.get('date','')} S{q.get('shift','')})"
        # wrap meta
        ensure_space(60)
        dr.text((margin, y), meta, fill=(20, 20, 20), font=font_b)
        y += 30

        # question crop image
        crop_rel = q.get("crop")
        if crop_rel:
            crop_path = ROOT / crop_rel
            if crop_path.exists():
                try:
                    if clean:
                        cbytes = _clean_crop_bytes(crop_path)
                        cim = Image.open(io.BytesIO(cbytes)).convert("RGB")
                    else:
                        cim = Image.open(crop_path).convert("RGB")
                    # scale to fit width
                    max_w = page_w - 2 * margin
                    scale = min(1.0, max_w / cim.width)
                    new_w = int(cim.width * scale)
                    new_h = int(cim.height * scale)
                    if new_h > 0 and new_w > 0:
                        cim = cim.resize((new_w, new_h), Image.LANCZOS)
                        ensure_space(new_h + 20)
                        im.paste(cim, (margin, y))
                        y += new_h + 10
                except Exception:
                    # fallback to text
                    txt = (q.get("question_text") or "")[:1200]
                    for line in textwrap.wrap(txt, width=95) or ["[question text unavailable]"]:
                        ensure_space(26)
                        dr.text((margin, y), line, fill=(0, 0, 0), font=font)
                        y += 24
            else:
                txt = (q.get("question_text") or "")[:1200]
                for line in textwrap.wrap(txt, width=95) or ["[missing]"]:
                    ensure_space(26); dr.text((margin, y), line, fill=(0,0,0), font=font); y += 24
        else:
            txt = (q.get("question_text") or "")[:1200]
            for line in textwrap.wrap(txt, width=95) or ["[missing]"]:
                ensure_space(26); dr.text((margin, y), line, fill=(0,0,0), font=font); y += 24

        y += 6
        dr.line([(margin, y), (page_w - margin, y)], fill=(200, 200, 200), width=1)
        y += 12

    pages.append(im)

    # answer key page
    if include_answers and qs:
        im, dr, y = new_page()
        dr.text((margin, y), "Answer Key", fill=(0, 0, 0), font=font_title)
        y += 50
        dr.line([(margin, y), (page_w - margin, y)], fill=(0, 0, 0), width=2)
        y += 16
        per_col = 45
        col_w = (page_w - 2 * margin) // 2
        for i, q in enumerate(qs, 1):
            col = 0 if ((i - 1) % (per_col * 2)) < per_col else 1
            row = (i - 1) % per_col
            if i > 1 and (i - 1) % (per_col * 2) == 0:
                pages.append(im)
                im, dr, y = new_page()
                dr.text((margin, y), "Answer Key (contd.)", fill=(0, 0, 0), font=font_title)
                y += 50
            yy = margin + 60 + row * 28
            ans = q.get("answer") or "-"
            dr.text((margin + col * col_w, yy), f"Q{i}: {ans}", fill=(0, 0, 0), font=font)
        pages.append(im)

    buf = io.BytesIO()
    if pages:
        first, rest = pages[0], pages[1:]
        first.save(buf, format="PDF", save_all=True, append_images=rest, resolution=150)
    return buf.getvalue()


@app.post("/api/generate-pdf")
def api_generate_pdf():
    body = request.get_json(force=True) or {}
    ids = body.get("question_ids") or []
    if not isinstance(ids, list) or not ids:
        return jsonify({"error": "question_ids required"}), 400
    ids = [str(x) for x in ids][:200]
    title = str(body.get("title") or "JEE Main Practice Paper")
    subtitle = str(body.get("subtitle") or "")
    include_answers = bool(body.get("include_answers", True))
    clean = bool(body.get("clean", True))
    pdf = build_paper_pdf(ids, title, subtitle, include_answers, clean)
    name = (body.get("filename") or "jee_practice_paper").strip() or "jee_practice_paper"
    name = "".join(c for c in name if c.isalnum() or c in ("-", "_", " ")).strip()[:80] or "jee_paper"
    return send_file(io.BytesIO(pdf), mimetype="application/pdf",
                     as_attachment=True, download_name=f"{name}.pdf")


# ------------------------------------------------------------------ main
def main():
    port = int(os.environ.get("PORT", "8765"))
    print(f"JEE webapp: http://127.0.0.1:{port}  (DB: {DB_PATH})")
    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
