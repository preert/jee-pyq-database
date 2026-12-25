"""Diagram extraction: embedded rasters + vector clusters, saved in TWO variants
(with background / no background), plus MCQ option-diagram mapping and faithful
question-region crops."""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops

# diagrams smaller than this (pt) are inline math glyphs, not figures
MIN_DIAG_W = 45
MIN_DIAG_H = 35
HEADER_PT = 62      # top boilerplate band
FOOTER_PT = 40      # bottom boilerplate band


# ------------------------------------------------------------------ variants

def save_variants(src: Path, dst_stem: Path) -> dict:
    """Save {stem}_bg.png (original) and {stem}_nbg.png (background removed,
    auto-cropped to content). Works for rasters and rendered vector regions."""
    dst_stem.parent.mkdir(parents=True, exist_ok=True)
    bg = dst_stem.with_name(dst_stem.name + "_bg.png")
    nbg = dst_stem.with_name(dst_stem.name + "_nbg.png")
    img = Image.open(src).convert("RGBA")
    img.save(bg)

    # Background removal: flood-fill from the 4 corners over near-white pixels
    # (tolerance 32) so interior whites of a diagram survive, then autocrop.
    w, h = img.size
    rgb = img.convert("RGB")
    bg_mask = Image.new("L", (w, h), 0)
    # near-white detection
    px = rgb.load()
    near = Image.new("L", (w, h), 0)
    npx = near.load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            npx[x, y] = 255 if (r > 235 and g > 235 and b > 235) else 0
    # flood fill from corners on the near-white mask using PIL's floodfill
    from PIL import ImageDraw
    flooded = near.copy()
    for seed in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1),
                 (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2)]:
        if flooded.getpixel(seed) == 255:
            ImageDraw.floodfill(flooded, seed, 128, thresh=40)
    # pixels still 255 = interior whites (keep), 128 = outer background (drop)
    alpha = Image.new("L", (w, h), 255)
    apx = alpha.load()
    fpx = flooded.load()
    for y in range(h):
        for x in range(w):
            if fpx[x, y] == 128:
                apx[x, y] = 0
    out = img.copy()
    out.putalpha(alpha)
    bbox = out.getbbox()
    if bbox:
        out = out.crop(bbox)
    out.save(nbg)
    return {"bg": str(bg), "nbg": str(nbg), "width": out.width, "height": out.height}


# ------------------------------------------------------------------ extraction

def _clusters(rects: list[pymupdf.Rect], gap: float = 8.0) -> list[pymupdf.Rect]:
    """Merge nearby drawing rects into clusters (a figure is many strokes)."""
    if not rects:
        return []
    rects = sorted(rects, key=lambda r: (round(r.y0), r.x0))
    clusters: list[pymupdf.Rect] = []
    cur = pymupdf.Rect(rects[0])
    for r in rects[1:]:
        if r.y0 - cur.y1 <= gap and r.x0 - cur.x1 <= gap * 4 and r.y1 >= cur.y0 - gap:
            cur |= r
        else:
            clusters.append(cur)
            cur = pymupdf.Rect(r)
    clusters.append(cur)
    return clusters


def extract_page_diagrams(page: pymupdf.Page, doc: pymupdf.Document,
                          out_dir: Path, paper_id: str) -> list[dict]:
    """Extract candidate diagrams from one page.

    Returns records: {kind: 'raster'|'vector', rect, file_stem, width, height}.
    Rasters = embedded images (>= MIN size, outside header/footer bands).
    Vectors = merged drawing clusters big enough to be a figure.
    """
    ph = page.rect.height
    pw = page.rect.width
    records: list[dict] = []

    # --- embedded raster images
    for img in page.get_images(full=True):
        xref = img[0]
        try:
            rects = page.get_image_rects(xref)
        except Exception:
            rects = []
        for rect in rects:
            if rect.height < MIN_DIAG_H or rect.width < MIN_DIAG_W:
                continue
            if rect.y0 < HEADER_PT or rect.y1 > ph - FOOTER_PT:
                continue
            if rect.width > pw * 0.97 and rect.height > ph * 0.9:
                continue  # full page scan
            try:
                pix = pymupdf.Pixmap(doc, xref)
                if pix.n - pix.alpha > 3:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                stem = out_dir / f"{paper_id}_p{page.number+1}_x{xref}"
                tmp = stem.with_name(stem.name + "_src.png")
                pix.save(str(tmp))
                records.append({"kind": "raster", "rect": rect, "src": tmp,
                                "stem": stem, "xref": xref})
                pix = None
            except Exception:
                continue

    # --- vector drawing clusters (circuits, graphs drawn as strokes)
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []
    rects = []
    for d in drawings:
        r = d["rect"]
        if r.height < 6 or r.width < 6:
            continue
        if r.y0 < HEADER_PT or r.y1 > ph - FOOTER_PT:
            continue
        # skip thin horizontal/vertical bars (fraction bars, rules)
        if (r.height < 4 or r.width < 4):
            continue
        rects.append(r)
    for cl in _clusters(rects):
        if cl.width >= 70 and cl.height >= 45:
            # skip if fully covered by a raster we already took
            if any(rec["rect"].contains(cl) or
                   (rec["rect"] & cl).get_area() > 0.8 * cl.get_area()
                   for rec in records if rec["kind"] == "raster"):
                continue
            stem = out_dir / f"{paper_id}_p{page.number+1}_vec{int(cl.x0)}_{int(cl.y0)}"
            records.append({"kind": "vector", "rect": cl, "src": None,
                            "stem": stem, "xref": None})
    return records


def render_region(page: pymupdf.Page, rect: pymupdf.Rect, dst: Path, dpi: int = 300) -> Path:
    """Render a page region to PNG (used for vector diagrams + question crops)."""
    clip = pymupdf.Rect(max(rect.x0 - 3, 0), max(rect.y0 - 3, 0),
                        min(rect.x1 + 3, page.rect.width),
                        min(rect.y1 + 3, page.rect.height))
    pix = page.get_pixmap(clip=clip, dpi=dpi)
    dst.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(dst))
    return dst


def finalize_diagram(page: pymupdf.Page, rec: dict, out_dir: Path) -> dict | None:
    """Produce the two variants for one diagram record."""
    if rec["kind"] == "raster" and rec.get("src") and rec["src"].exists():
        src = rec["src"]
    else:
        tmp = rec["stem"].with_name(rec["stem"].name + "_src.png")
        render_region(page, rec["rect"], tmp)
        src = tmp
    try:
        files = save_variants(src, rec["stem"])
    except Exception:
        return None
    finally:
        try:
            src.unlink()
        except OSError:
            pass
    r = rec["rect"]
    return {
        "kind": rec["kind"],
        "page": page.number + 1,
        "rect": [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)],
        "bg": rel(files["bg"]), "nbg": rel(files["nbg"]),
        "width": files["width"], "height": files["height"],
        "xref": rec.get("xref"),
    }


_ROOT = Path("/Users/sandipkumarpatel/Study/JEE AI")


def rel(p: str | Path) -> str:
    p = Path(p)
    try:
        return str(p.relative_to(_ROOT))
    except ValueError:
        return str(p)


# --------------------------------------------------------- option mapping

def map_options_to_diagrams(diagrams: list[dict], option_markers: list[tuple],
                            ) -> dict[str, int]:
    """Map diagram records to MCQ option labels.

    option_markers: [(label, x0, y0, x1, y1)] from the text layer.
    Strategy: for each diagram rect find the marker that sits above-left and
    closest (reading order 2x2 / 1x4 / 4x1 grids all work); assign greedily.
    Returns {label: diagram_index}.
    """
    if not option_markers or not diagrams:
        return {}
    mapping: dict[str, int] = {}
    used: set[int] = set()
    # sort markers in reading order (row then column) and diagrams likewise
    markers = sorted(option_markers, key=lambda m: (round(m[2] / 20), m[1]))
    order = sorted(range(len(diagrams)),
                   key=lambda i: (round((diagrams[i]["rect"][1] + diagrams[i]["rect"][3]) / 80),
                                  diagrams[i]["rect"][0]))
    for label, mx0, my0, mx1, my1 in markers:
        mcx, mcy = (mx0 + mx1) / 2, (my0 + my1) / 2
        best, best_cost = None, None
        for i in order:
            if i in used:
                continue
            rx0, ry0, rx1, ry1 = diagrams[i]["rect"]
            cx, cy = (rx0 + rx1) / 2, (ry0 + ry1) / 2
            if cy < my0 - 15:        # diagram sits above this option line (stem figure)
                continue
            if cx < mx0 - 40:        # diagram must be at/right of its marker
                continue
            cost = (abs(cy - mcy)
                    + 0.8 * max(0.0, rx0 - mx1)     # horizontal gap to the right
                    + 0.3 * abs(cx - mcx))
            if best_cost is None or cost < best_cost:
                best, best_cost = i, cost
        if best is not None:
            mapping[label] = best
            used.add(best)
    return mapping


DIAG_KEYWORDS = re.compile(
    r"\b(figure|fig\.|diagram|shown|graph|curve|plot|circuit|truth\s*table|"
    r"arrangement|pulley|spring|incline|prism|lens|mirror|ray|waveform|"
    r"p-?v\s*diagram|p-?t\s*diagram|v-?t\s*diagram|i-?v\s*curve|"
    r"velocity.?time|position.?time|cylinder|sphere|block|rod|pipe|tube|"
    r"truss|piston|capacitor|resistor|galvanometer|solenoid|vernier|"
    r"structure|geometry|orbital|crystal|unit\s*cell|molecular|"
    r"which of the following (curve|graph|plot|diagram))\b",
    re.I,
)


def has_diagram_keyword(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in DIAG_KEYWORDS.finditer(text)})
