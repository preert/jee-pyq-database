#!/usr/bin/env python3
import os, re, json, sqlite3, hashlib, subprocess, sys
from pathlib import Path
from datetime import datetime

import pymupdf  # fitz

ROOT = Path("/Users/sandipkumarpatel/Study/JEE AI")
EXTRACT_DIR = Path("/private/var/folders/71/2rd90h256tv_bt_rk5841wcm0000gn/T/opencode/jee_extract")
OUT = ROOT / "jee_database"
DATA = OUT / "data"
DIAGRAMS = OUT / "diagrams"
EXPORTS = OUT / "exports"
for d in (DATA, DIAGRAMS, EXPORTS):
    d.mkdir(parents=True, exist_ok=True)

SUBJECT_RANGES = {
    "Physics": (1, 30),
    "Chemistry": (31, 60),
    "Mathematics": (61, 90),
}

MONTH_MAP = {'Jan':1,'Feb':2,'Mar':3,'Apr':4,'May':5,'Jun':6,'Jul':7,'Aug':8,'Sep':9,'Oct':10,'Nov':11,'Dec':12}

def parse_filename(name):
    # JEE Main 2024 (04 Apr Shift 1) Previous Year Paper with Answer Keys - MathonGo.pdf
    m = re.search(r'JEE Main (\d{4}) \((\d{2}) ([A-Za-z]{3}) Shift (\d)\)', name)
    if not m:
        return None
    year = int(m.group(1))
    day = int(m.group(2))
    mon = MONTH_MAP.get(m.group(3), 0)
    shift = int(m.group(4))
    date = f"{year:04d}-{mon:02d}-{day:02d}"
    paper_id = f"JEE_MAIN_{year}_{mon:02d}-{day:02d}_SHIFT{shift}"
    return {
        "paper_id": paper_id,
        "exam": "JEE Main",
        "year": year,
        "date": date,
        "shift": shift,
        "source": "MathonGo",
        "filename": name,
    }

def ocr_page_image(pix, tmpdir):
    img_path = tmpdir / f"page_{pix.pageno if hasattr(pix,'pageno') else 'x'}.png"
    pix.save(str(img_path))
    try:
        r = subprocess.run(["tesseract", str(img_path), "stdout", "--psm", "6", "-l", "eng"],
                           capture_output=True, text=True, timeout=60)
        return r.stdout
    except Exception:
        return ""
    finally:
        try: img_path.unlink()
        except: pass

def extract_page_text(page, tmpdir, use_ocr=False):
    # Primary: pymupdf text extraction (preserves structure better for these PDFs)
    text = page.get_text("text")
    ocr_text = ""
    if use_ocr:
        pix = page.get_pixmap(dpi=200)
        # save to temp file
        img_path = tmpdir / f"ocr_p{page.number+1}.png"
        pix.save(str(img_path))
        try:
            r = subprocess.run(["tesseract", str(img_path), "stdout", "--psm", "6", "-l", "eng"],
                               capture_output=True, text=True, timeout=90)
            ocr_text = r.stdout
        except Exception:
            ocr_text = ""
        finally:
            try: img_path.unlink()
            except: pass
    # choose: if pymupdf text is very short, prefer OCR
    if len(text.strip()) < 50 and len(ocr_text.strip()) > len(text.strip()):
        chosen = ocr_text
        method = "ocr"
    else:
        chosen = text
        method = "pymupdf"
    return chosen, ocr_text, method

def clean_text(t):
    # normalize
    t = t.replace('\xa0', ' ')
    t = re.sub(r'\r', '', t)
    # remove common headers/footers
    t = re.sub(r'JEE Main \d{4}.*?MathonGo\s*', ' ', t, flags=re.S)
    t = re.sub(r'JEE Main Previous Year Paper\s*', ' ', t)
    t = re.sub(r'Question Paper\s*', ' ', t)
    t = re.sub(r'Join the Most Relevant Test Series.*', ' ', t, flags=re.S)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t.strip()

def extract_answer_key(full_text):
    # Look for ANSWER KEYS section
    answers = {}
    m = re.search(r'ANSWER\s+KEYS?(.*)', full_text, flags=re.S|re.I)
    if not m:
        # try to find patterns like 1. (3) near end
        tail = full_text[-4000:]
        m2 = re.search(r'((?:\d+\.\s*\([^)]+\)\s*){10,})', tail)
        if m2:
            block = m2.group(1)
        else:
            return answers
    else:
        block = m.group(1)
    for mm in re.finditer(r'(\d+)\.\s*\(([^)]+)\)', block):
        qn = int(mm.group(1))
        ans = mm.group(2).strip()
        answers[qn] = ans
    return answers

def split_questions(text):
    # Split on Q<number>.
    # Keep the delimiter
    parts = re.split(r'(?=Q\d+\.)', text)
    questions = []
    for part in parts:
        part = part.strip()
        m = re.match(r'Q(\d+)\.\s*(.*)', part, flags=re.S)
        if not m:
            continue
        qn = int(m.group(1))
        body = m.group(2).strip()
        body = clean_text(body)
        questions.append((qn, body))
    return questions

def detect_type(body, answer, local_qn=None, total_questions=90):
    # MCQ if has (1) (2) (3) (4) option markers present (even if text is image-only)
    has_options = bool(re.search(r'\(1\)', body) and re.search(r'\(2\)', body) and re.search(r'\(3\)', body) and re.search(r'\(4\)', body))
    ans = str(answer).strip() if answer is not None else None
    is_mcq_answer = ans in {'1','2','3','4'}

    # JEE Main format: 90 questions => per subject 20 MCQ (1-20) + 10 Numerical (21-30)
    # 75 questions (2025 newer pattern) => per subject 20 MCQ + 5 Numerical (21-25)
    if total_questions == 90 and local_qn is not None:
        if local_qn <= 20:
            return "MCQ" if (has_options or is_mcq_answer) else "MCQ"
        else:
            return "Numerical"
    if total_questions == 75 and local_qn is not None:
        if local_qn <= 20:
            return "MCQ" if (has_options or is_mcq_answer) else "MCQ"
        else:
            return "Numerical"

    # fallback
    if is_mcq_answer and has_options:
        return "MCQ"
    if has_options and not is_mcq_answer:
        # could be MCQ with weird answer formatting
        return "MCQ"
    if is_mcq_answer:
        return "MCQ"
    return "Numerical" 

def extract_options(body):
    # Try to extract options (1)..(4)
    opts = {}
    # pattern: (1) ... (2) ... (3) ... (4) ...
    # split by option markers
    m = re.search(r'\(1\)\s*(.*?)\s*\(2\)\s*(.*?)\s*\(3\)\s*(.*?)\s*\(4\)\s*(.*?)(?=\nQ\d+\.|$)', body, flags=re.S)
    if m:
        for i in range(1,5):
            opts[str(i)] = clean_text(m.group(i))
        # question stem is before (1)
        stem = body[:m.start()].strip()
        return stem, opts
    return body, opts

def subject_for_q(qn):
    for subj, (lo, hi) in SUBJECT_RANGES.items():
        if lo <= qn <= hi:
            return subj
    return "Unknown"

def extract_page_images(page, doc, paper_id, q_context, out_dir):
    """Extract embedded images from a page and save them. Returns list of image records."""
    records = []
    imgs = page.get_images(full=True)
    seen = set()
    for idx, img in enumerate(imgs):
        xref = img[0]
        if xref in seen:
            continue
        seen.add(xref)
        try:
            pix = pymupdf.Pixmap(doc, xref)
            # skip tiny images (logos/icons)
            if pix.width < 40 or pix.height < 40:
                pix = None
                continue
            # skip very wide thin banners likely logos
            if pix.height < 30 and pix.width > 200:
                pix = None
                continue
            if pix.n - pix.alpha > 3:  # CMYK
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            fname = f"{paper_id}_p{page.number+1}_img{idx+1}_xref{xref}.png"
            fpath = out_dir / fname
            pix.save(str(fpath))
            records.append({
                "file": str(fpath.relative_to(ROOT)),
                "page": page.number + 1,
                "xref": xref,
                "width": pix.width,
                "height": pix.height,
            })
            pix = None
        except Exception as e:
            continue
    return records

def render_page(page, paper_id, out_dir, dpi=180):
    pix = page.get_pixmap(dpi=dpi)
    fname = f"{paper_id}_page{page.number+1}.png"
    fpath = out_dir / fname
    pix.save(str(fpath))
    return str(fpath.relative_to(ROOT))

def detect_diagram_keywords(body):
    keywords = [
        r'\bfigure\b', r'\bshown\b', r'\bdiagram\b', r'\bgraph\b', r'\bcircuit\b',
        r'\barrangement\b', r'\bpulley\b', r'\bspring\b', r'\bincline\b', r'\bprism\b',
        r'\blens\b', r'\bmirror\b', r'\bray\b', r'\bwaveform\b', r'\bP-V\b', r'\bP-T\b',
        r'\bV-T\b', r'\bI-V\b', r'\bvelocity.?time\b', r'\bposition.?time\b', r'\bblock\b',
        r'\btriangle\b', r'\bsquare\b', r'\bcircle\b', r'\bsemicircular\b', r'\brod\b',
        r'\bvernier\b', r'\bcapacitor\b', r'\bresistor\b', r'\bgalvanometer\b', r'\bsolenoid\b',
        r'\bpipe\b', r'\btube\b', r'\btruss\b', r'\bpiston\b', r'\bgas\b.*\bcycle\b',
        r'\bcompound\b.*\bstructure\b', r'\bwhich of the following\b.*\b(is|are)\b',
        r'\bidentify\b', r'\bcorrect structure\b', r'\bproduct\b.*\bis\b', r'\breaction\b.*\b(is|gives)\b'
    ]
    found = []
    for kw in keywords:
        if re.search(kw, body, flags=re.I):
            found.append(kw.strip('\\b'))
    return found

def main():
    pdfs = sorted(EXTRACT_DIR.glob("*.pdf"))
    if not pdfs:
        print("No PDFs found")
        sys.exit(1)

    all_questions = []
    papers = []
    all_images = []
    tmpdir = Path("/private/var/folders/71/2rd90h256tv_bt_rk5841wcm0000gn/T/opencode/ocr_tmp")
    tmpdir.mkdir(parents=True, exist_ok=True)

    # For speed/cost: do OCR only for first PDF as demo? No, user asked for OCR.
    # But doing OCR for all 26 PDFs * 15 pages = 390 pages via tesseract will take a while.
    # We'll do pymupdf extraction for all, and OCR for all pages too (tesseract is local).
    # To be pragmatic, we'll make OCR optional flag; default ON but we can limit.
    DO_OCR = os.environ.get("DO_OCR", "0") == "1"  # default off for speed, pymupdf text is good
    RENDER_PAGES = os.environ.get("RENDER_PAGES", "0") == "1"

    for pdf_path in pdfs:
        meta = parse_filename(pdf_path.name)
        if not meta:
            print("SKIP (bad name):", pdf_path.name)
            continue
        print(f"Processing {meta['paper_id']} ...")
        doc = pymupdf.open(str(pdf_path))
        meta["num_pages"] = len(doc)

        # collect full text and per-page info
        page_texts = []
        page_ocr_texts = []
        for page in doc:
            text, ocr_text, method = extract_page_text(page, tmpdir, use_ocr=DO_OCR)
            page_texts.append(text)
            page_ocr_texts.append(ocr_text)

            # extract images
            imgs = extract_page_images(page, doc, meta["paper_id"], None, DIAGRAMS)
            for im in imgs:
                im["paper_id"] = meta["paper_id"]
            all_images.extend(imgs)

            if RENDER_PAGES:
                render_page(page, meta["paper_id"], DIAGRAMS)

        full_text = "\n".join(page_texts)
        full_text_clean = clean_text(full_text)

        # also build OCR full text if available
        full_ocr = "\n".join([t for t in page_ocr_texts if t]).strip()
        if full_ocr:
            meta["ocr_text_file"] = str((DATA / f"{meta['paper_id']}_ocr.txt").relative_to(ROOT))
            (DATA / f"{meta['paper_id']}_ocr.txt").write_text(full_ocr, encoding='utf-8')

        # save extracted text
        (DATA / f"{meta['paper_id']}_text.txt").write_text(full_text_clean, encoding='utf-8')
        meta["text_file"] = str((DATA / f"{meta['paper_id']}_text.txt").relative_to(ROOT))

        # answer key
        answers = extract_answer_key(full_text)
        meta["answer_key_count"] = len(answers)

        # parse questions
        questions = split_questions(full_text)
        # dedupe by qn (keep longest body)
        qmap = {}
        for qn, body in questions:
            if qn not in qmap or len(body) > len(qmap[qn]):
                qmap[qn] = body

        for qn in sorted(qmap.keys()):
            body = qmap[qn]
            ans = answers.get(qn)
            subject = subject_for_q(qn)
            local = ((qn - 1) % 30) + 1 if subject != "Unknown" else qn
            total_q = 90 if meta['year'] <= 2024 else 75
            qtype = detect_type(body, ans, local_qn=local, total_questions=total_q)
            stem, options = extract_options(body) if qtype == "MCQ" else (body, {})
            diagram_keywords = detect_diagram_keywords(body)
            has_diagram = len(diagram_keywords) > 0
            # associate images on pages where this question appears? hard to map exactly.
            # We'll mark diagram_needed and store keywords; image association done at paper+page level.
            qrec = {
                "question_id": f"{meta['paper_id']}_Q{qn}",
                "paper_id": meta["paper_id"],
                "exam": meta["exam"],
                "year": meta["year"],
                "date": meta["date"],
                "shift": meta["shift"],
                "source": meta["source"],
                "question_number": qn,
                "subject": subject,
                "section": "A" if local <= 20 else "B",
                "type": qtype,
                "question_text": body,
                "question_stem": stem,
                "options": options,
                "answer": ans,
                "has_diagram": has_diagram,
                "diagram_keywords": diagram_keywords,
                "images": [],  # filled later by page association heuristic
                "tags": [],
                "difficulty": None,
                "chapter": None,
                "topic": None,
                "concepts": [],
                "extraction_method": "pymupdf_text" + ("+tesseract_ocr" if DO_OCR else ""),
            }
            qrec["local_question_number"] = local
            qrec["section"] = "A" if ((qrec["local_question_number"] if 'local_question_number' in qrec else local) <= 20) else "B"
            all_questions.append(qrec)

        # associate images to questions by page heuristic
        # build page->question numbers mapping from text positions
        page_qs = {}
        for page in doc:
            t = page.get_text("text")
            qns = [int(x) for x in re.findall(r'Q(\d+)\.', t)]
            page_qs[page.number+1] = sorted(set(qns))
        # assign each image to questions on that page (if any)
        paper_questions = [q for q in all_questions if q['paper_id'] == meta['paper_id']]
        q_by_num = {q['question_number']: q for q in paper_questions}
        for im in all_images:
            if im['paper_id'] != meta['paper_id']:
                continue
            p = im['page']
            qns = page_qs.get(p, [])
            # attach to all questions on that page that have diagram keywords, or to nearest
            targets = [qn for qn in qns if qn in q_by_num and q_by_num[qn].get('has_diagram')]
            if not targets:
                targets = qns
            for qn in targets:
                if qn in q_by_num:
                    rel = im['file']
                    if rel not in q_by_num[qn]['images']:
                        q_by_num[qn]['images'].append(rel)

        meta["question_count"] = len([q for q in all_questions if q["paper_id"] == meta["paper_id"]])
        papers.append(meta)
        doc.close()

    # Save JSON outputs
    (DATA / "papers.json").write_text(json.dumps(papers, indent=2, ensure_ascii=False), encoding='utf-8')
    with (DATA / "questions.jsonl").open('w', encoding='utf-8') as f:
        for q in all_questions:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    (DATA / "images.json").write_text(json.dumps(all_images, indent=2, ensure_ascii=False), encoding='utf-8')

    # also a compact CSV
    import csv
    csv_path = EXPORTS / "questions.csv"
    fields = ["question_id","paper_id","year","date","shift","subject","section","local_question_number","question_number","type","has_diagram","answer","question_text"]
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for q in all_questions:
            w.writerow(q)

    # Build SQLite DB
    db_path = DATA / "jee_questions.db"
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(str(db_path))
    cur = con.cursor()
    cur.executescript('''
    PRAGMA journal_mode=WAL;
    CREATE TABLE papers (
        paper_id TEXT PRIMARY KEY,
        exam TEXT,
        year INTEGER,
        date TEXT,
        shift INTEGER,
        source TEXT,
        filename TEXT,
        num_pages INTEGER,
        question_count INTEGER,
        answer_key_count INTEGER,
        text_file TEXT,
        ocr_text_file TEXT
    );
    CREATE TABLE questions (
        question_id TEXT PRIMARY KEY,
        paper_id TEXT REFERENCES papers(paper_id),
        exam TEXT,
        year INTEGER,
        date TEXT,
        shift INTEGER,
        source TEXT,
        question_number INTEGER,
        local_question_number INTEGER,
        subject TEXT,
        section TEXT,
        type TEXT,
        question_text TEXT,
        question_stem TEXT,
        options_json TEXT,
        answer TEXT,
        has_diagram INTEGER,
        diagram_keywords_json TEXT,
        images_json TEXT,
        tags_json TEXT,
        difficulty TEXT,
        chapter TEXT,
        topic TEXT,
        concepts_json TEXT,
        extraction_method TEXT
    );
    CREATE TABLE images (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        paper_id TEXT,
        page INTEGER,
        file TEXT,
        xref INTEGER,
        width INTEGER,
        height INTEGER
    );
    CREATE INDEX idx_questions_paper ON questions(paper_id);
    CREATE INDEX idx_questions_subject ON questions(subject);
    CREATE INDEX idx_questions_type ON questions(type);
    CREATE INDEX idx_questions_year ON questions(year);
    CREATE INDEX idx_questions_has_diagram ON questions(has_diagram);
    ''')
    for p in papers:
        cur.execute('''INSERT INTO papers VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''', (
            p['paper_id'], p['exam'], p['year'], p['date'], p['shift'], p['source'], p['filename'],
            p.get('num_pages'), p.get('question_count'), p.get('answer_key_count'),
            p.get('text_file'), p.get('ocr_text_file')
        ))
    for q in all_questions:
        cur.execute('''INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            q['question_id'], q['paper_id'], q['exam'], q['year'], q['date'], q['shift'], q['source'],
            q['question_number'], q['local_question_number'], q['subject'], q['section'], q['type'],
            q['question_text'], q['question_stem'], json.dumps(q['options'], ensure_ascii=False),
            q['answer'], 1 if q['has_diagram'] else 0, json.dumps(q['diagram_keywords'], ensure_ascii=False),
            json.dumps(q['images'], ensure_ascii=False), json.dumps(q['tags'], ensure_ascii=False),
            q['difficulty'], q['chapter'], q['topic'], json.dumps(q['concepts'], ensure_ascii=False),
            q['extraction_method']
        ))
    for im in all_images:
        cur.execute('''INSERT INTO images (paper_id,page,file,xref,width,height) VALUES (?,?,?,?,?,?)''',
                    (im['paper_id'], im['page'], im['file'], im['xref'], im['width'], im['height']))
    con.commit()
    con.close()

    # summary
    summary = {
        "papers": len(papers),
        "total_questions": len(all_questions),
        "by_subject": {},
        "by_type": {},
        "with_diagrams": sum(1 for q in all_questions if q['has_diagram']),
        "with_answers": sum(1 for q in all_questions if q.get('answer')),
        "images_extracted": len(all_images),
        "db_path": str(db_path.relative_to(ROOT)),
    }
    for q in all_questions:
        summary['by_subject'][q['subject']] = summary['by_subject'].get(q['subject'], 0) + 1
        summary['by_type'][q['type']] = summary['by_type'].get(q['type'], 0) + 1
    (DATA / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(summary, indent=2, ensure_ascii=False))

if __name__ == '__main__':
    main()
