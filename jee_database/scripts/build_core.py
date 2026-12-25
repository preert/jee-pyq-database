"""Per-PDF processing: OCR + reading-order text + question segmentation +
diagram extraction (two variants) + option-diagram mapping + crops."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
from PIL import Image

import lib_questions as LQ
import lib_text as LT
import lib_diagrams as LD
import lib_syllabus as LS

ROOT = Path("/Users/sandipkumarpatel/Study/JEE AI")
OUT = ROOT / "jee_database"
DIAG_DIR = OUT / "diagrams"
CROP_DIR = OUT / "crops"

OPT_WORD = re.compile(r"^\((\d)\)$")


def _page_context(page: pymupdf.Page, doc, dpi: int = 200):
    """One pass over a page: reading-order lines, OCR, option markers."""
    lines_raw = LT.strip_page_boilerplate(LT.reading_order_lines(page))
    pix = page.get_pixmap(dpi=dpi)
    ocr_text, ocr_conf, ocr_words = LT.ocr_page(pix)
    ocr_lines = LT.strip_page_boilerplate(LT.ocr_words_to_lines(ocr_words, dpi, page.rect.height))
    # option markers from text layer words: [(label,x0,y0,x1,y1)]
    opt_markers = []
    for w in page.get_text("words"):
        m = OPT_WORD.match(w[4])
        if m:
            opt_markers.append((m.group(1), w[0], w[1], w[2], w[3]))
    return {
        "lines": [(page.number + 1, yc, t, x0) for yc, t, x0 in lines_raw],
        "ocr_lines": [(page.number + 1, yc, t, x0) for yc, t, x0 in ocr_lines],
        "ocr_text": ocr_text,
        "ocr_conf": ocr_conf,
        "opt_markers": opt_markers,
    }


def process_pdf(pdf_path: Path, meta: dict, workers: int = 4) -> dict:
    """Full pipeline for one paper. Returns {paper, questions, images}."""
    doc = pymupdf.open(str(pdf_path))
    paper_id = meta["paper_id"]
    DIAG = DIAG_DIR / paper_id
    CROPS = CROP_DIR / paper_id
    DIAG.mkdir(parents=True, exist_ok=True)
    CROPS.mkdir(parents=True, exist_ok=True)

    # ---- pass 1: per-page context (OCR parallelised across pages)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        pages = list(ex.map(lambda p: _page_context(p, doc), doc))

    total_pages = len(doc)
    all_lines: list[tuple] = []
    all_ocr: list[tuple] = []
    page_opt: dict[int, list] = {}
    for i, pc in enumerate(pages):
        all_lines.extend(pc["lines"])
        all_ocr.extend(pc["ocr_lines"])
        page_opt[i + 1] = pc["opt_markers"]

    # ---- markers: prefer text layer; fall back to OCR lines if sparse
    markers = LQ.find_markers(all_lines, x_max=120)
    expected = LQ.expected_questions(meta["year"])
    if len(markers) < expected * 0.6:
        markers = LQ.find_markers(all_ocr, x_max=140)
        text_source = "ocr"
        src_lines = all_ocr
    else:
        text_source = "text_layer"
        src_lines = all_lines

    q_chunks = LQ.split_questions(src_lines, markers)

    # y-ranges per marker for diagram/crop association
    spans = []
    for j, mk in enumerate(markers):
        start_page = src_lines[mk["index"]][0]
        start_yc = mk["yc"]
        if j + 1 < len(markers):
            end_page = src_lines[markers[j + 1]["index"]][0]
            end_yc = markers[j + 1]["yc"]
        else:
            end_page, end_yc = total_pages, 1e9
        spans.append({"qn": mk["qn"], "p0": start_page, "y0": start_yc,
                      "p1": end_page, "y1": end_yc})

    # ---- answer key (text layer of whole doc, strict parser)
    full_text = "\n".join(p.get_text("text") for p in doc)
    answers = LQ.parse_answer_key(full_text)

    # ---- diagrams per page, then attach to questions by span
    page_diagrams: dict[int, list[dict]] = {}
    for page in doc:
        pno = page.number + 1
        recs = LD.extract_page_diagrams(page, doc, DIAG, paper_id)
        # word-coverage filter: math-formula stroke clusters are text-dense
        words = page.get_text("words")
        kept = []
        for rec in recs:
            r = rec["rect"]
            cov = sum((pymupdf.Rect(w[0], w[1], w[2], w[3]) & r).get_area()
                      for w in words if (pymupdf.Rect(w[0], w[1], w[2], w[3]) & r).get_area() > 0)
            if rec["kind"] == "vector" and cov > 0.30 * r.get_area():
                continue
            kept.append(rec)
        finalized = []
        for rec in kept:
            fin = LD.finalize_diagram(page, rec, DIAG)
            if fin:
                finalized.append(fin)
        page_diagrams[pno] = finalized

    images_out: list[dict] = []

    def diagrams_for_span(sp: dict) -> list[dict]:
        out = []
        for p in range(sp["p0"], sp["p1"] + 1):
            for d in page_diagrams.get(p, []):
                cx = (d["rect"][0] + d["rect"][2]) / 2
                cy = (d["rect"][1] + d["rect"][3]) / 2
                if p == sp["p0"] and cy < sp["y0"] - 6:
                    continue
                if p == sp["p1"] and sp["y1"] < 1e8 and cy > sp["y1"] - 6:
                    continue
                out.append(d)
        return out

    # ---- assemble questions
    questions: list[dict] = []
    for sp in spans:
        qn = sp["qn"]
        body = q_chunks.get(qn, "").strip()
        # cross-check with OCR chunk: use OCR if text layer lost most content
        ocr_body = ""
        # (cheap: locate same marker in OCR line list)
        # -- find OCR marker index
        for i, (pno, yc, t, x0) in enumerate(all_ocr):
            m = LQ.QMARK.match(t.strip())
            if m and int(m.group(1)) == qn and x0 <= 140:
                nxt = None
                for j in range(i + 1, len(all_ocr)):
                    mm = LQ.QMARK.match(all_ocr[j][2].strip())
                    if mm and all_ocr[j][3] <= 140:
                        nxt = j
                        break
                seg = all_ocr[i: nxt if nxt else len(all_ocr)]
                ocr_body = "\n".join(s[2] for s in seg)
                break

        if len(re.sub(r"\W", "", body)) < 0.45 * len(re.sub(r"\W", "", ocr_body)):
            body_final, src = ocr_body, "ocr"
        else:
            body_final, src = body, text_source

        subject, local, section = LQ.subject_for(qn, expected)
        qtype = LQ.type_for(section)
        stem, opts, n_opt = LQ.parse_options(body_final)

        # if section says MCQ but no options found, try text-layer chunk options
        if qtype == "MCQ" and n_opt < 2:
            stem2, opts2, n2 = LQ.parse_options(body)
            if n2 >= 2:
                stem, opts, n_opt = stem2, opts2, n2

        diagrams = diagrams_for_span(sp)

        # option-diagram mapping: MCQ whose option texts are empty
        opt_markers_q = []
        if qtype == "MCQ":
            for p in range(sp["p0"], sp["p1"] + 1):
                for lab, x0, y0, x1, y1 in page_opt.get(p, []):
                    if p == sp["p0"] and y0 < sp["y0"] - 6:
                        continue
                    if p == sp["p1"] and sp["y1"] < 1e8 and y0 > sp["y1"] - 6:
                        continue
                    opt_markers_q.append((lab, x0, y0, x1, y1))
        opt_map = LD.map_options_to_diagrams(diagrams, opt_markers_q) if opts else {}
        empty_opts = opts and all(not v for v in opts.values())
        options_are_diagrams = bool(qtype == "MCQ" and (empty_opts or (opt_map and len(opt_map) >= 3)))

        if options_are_diagrams:
            for lab, idx in opt_map.items():
                if idx < len(diagrams):
                    diagrams[idx]["option_label"] = lab

        # ---- crop (faithful page region, stacked if multi-page)
        crop_path = None
        try:
            parts = []
            for p in range(sp["p0"], sp["p1"] + 1):
                page = doc[p - 1]
                y0 = sp["y0"] - 5 if p == sp["p0"] else 4
                y1 = (sp["y1"] - 5 if sp["y1"] < 1e8 else page.rect.height - 8) if p == sp["p1"] else page.rect.height - 8
                if y1 - y0 < 10:
                    continue
                clip = pymupdf.Rect(30, max(y0, 0), page.rect.width - 30, min(y1, page.rect.height))
                pix = page.get_pixmap(clip=clip, dpi=170)
                part = CROPS / f"_{paper_id}_Q{qn}_p{p}.png"
                pix.save(str(part))
                parts.append(part)
            if parts:
                imgs = [Image.open(pp) for pp in parts]
                w = max(i.width for i in imgs)
                h = sum(i.height for i in imgs)
                canvas = Image.new("RGB", (w, h), "white")
                yy = 0
                for im in imgs:
                    canvas.paste(im, (0, yy))
                    yy += im.height
                final = CROPS / f"{paper_id}_Q{qn}.png"
                canvas.save(final, optimize=True)
                crop_path = LD.rel(final)
                for pp in parts:
                    try:
                        pp.unlink()
                    except OSError:
                        pass
                for im in imgs:
                    im.close()
        except Exception:
            crop_path = None

        ans = answers.get(qn)
        keywords = LD.has_diagram_keyword(body_final)
        has_diag = bool(diagrams) or bool(keywords)
        chapter, hits = LS.guess_chapter(subject, body_final)
        ocr_conf = pages[sp["p0"] - 1]["ocr_conf"] if sp["p0"] <= len(pages) else 0.0

        qrec = {
            "question_id": f"{paper_id}_Q{qn}",
            "paper_id": paper_id,
            "exam": meta["exam"],
            "year": meta["year"],
            "date": meta["date"],
            "shift": meta["shift"],
            "session": meta["session"],
            "source": meta["source"],
            "question_number": qn,
            "local_number": local,
            "subject": subject,
            "section": section,
            "type": qtype,
            "question_text": body_final,
            "question_stem": stem,
            "text_source": src,
            "options": opts,
            "options_count": n_opt,
            "options_are_diagrams": options_are_diagrams,
            "answer": ans,
            "answer_type": ("option" if qtype == "MCQ" else "value"),
            "marks": 4,
            "negative_marks": 1,
            "has_diagram": has_diag,
            "diagram_keywords": keywords,
            "diagram_count": len(diagrams),
            "images": diagrams,
            "crop": crop_path,
            "page_start": sp["p0"],
            "page_end": sp["p1"],
            "chapter": chapter,
            "chapter_hits": hits,
            "topic": None,
            "tags": [],
            "difficulty": None,
            "concepts": [],
            "ocr_confidence": round(ocr_conf, 1),
            "extraction_method": f"{src}+tesseract_ocr",
        }
        questions.append(qrec)
        for d in diagrams:
            d2 = dict(d)
            d2["question_id"] = qrec["question_id"]
            d2["paper_id"] = paper_id
            images_out.append(d2)

    doc.close()

    paper = dict(meta)
    paper.update(
        num_pages=total_pages,
        question_count=len(questions),
        answer_key_count=len(answers),
        layout=f"{expected}Q/{'90' if expected == 90 else '75'}",
        ocr_avg_conf=round(sum(p["ocr_conf"] for p in pages) / max(len(pages), 1), 1),
    )
    return {"paper": paper, "questions": questions, "images": images_out}
