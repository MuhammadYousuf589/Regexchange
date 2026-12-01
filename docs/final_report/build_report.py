"""Build Regex_Change_Complete_Project_Report.pdf from the Markdown source.

Usage (from the repository root):
    .venv\\Scripts\\python.exe docs\\final_report\\diagrams\\make_diagrams.py
    .venv\\Scripts\\python.exe docs\\final_report\\build_report.py

Tools: markdown-it-py (Markdown -> HTML) and Playwright Chromium/Chrome (HTML -> PDF), both
already in the project's dev environment. Two passes: pass 1 renders with placeholder page
numbers and reads the page of every heading from the PDF's link destinations; pass 2 fills
the table of contents with those numbers (same text width, so pagination does not move).
The intermediate HTML is written to a temporary directory, not into the repository.
"""

from __future__ import annotations

import html
import re
import sys
import tempfile
import zlib
from pathlib import Path

from markdown_it import MarkdownIt
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
SRC = HERE / "Regex_Change_Complete_Project_Report.md"
PDF = HERE / "Regex_Change_Complete_Project_Report.pdf"

CSS = r"""
@page { size: A4; margin: 22mm 19mm 20mm 19mm; }
@page cover { margin: 0; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; font-size: 10.4pt;
       line-height: 1.5; color: #1f2933; margin: 0; }
.cover { page: cover; height: 297mm; width: 210mm; box-sizing: border-box; position: relative;
         background: #fbf8f1; padding: 34mm 24mm 20mm 24mm; break-after: page; overflow: hidden; }
.cover .band { position: absolute; left: 0; top: 0; width: 100%; height: 12mm; background: #1f2933; }
.cover .mark { width: 60px; height: 60px; margin-bottom: 18mm; }
.cover .kicker { font-size: 11pt; letter-spacing: .18em; text-transform: uppercase; color: #2f3f9e; font-weight: 600; }
.cover h1.title { font-size: 30pt; line-height: 1.15; margin: 6mm 0 4mm 0; border: 0; padding: 0; break-before: avoid; }
.cover .subtitle { font-size: 14pt; color: #52606d; margin-bottom: 18mm; }
.cover table.meta { border-collapse: collapse; font-size: 10.5pt; width: auto; }
.cover table.meta td { border: 0; border-bottom: 1px solid #d9d4c7; padding: 2.2mm 8mm 2.2mm 0; background: none; }
.cover table.meta td:first-child { color: #52606d; width: 42mm; }
.cover .foot { position: absolute; bottom: 18mm; left: 24mm; right: 24mm; font-size: 9pt; color: #52606d;
               border-top: 1px solid #d9d4c7; padding-top: 4mm; }
.cover .sheets { position: absolute; right: 24mm; top: 120mm; }
nav.toc { break-after: page; }
nav.toc h1 { break-before: avoid; margin-bottom: 3mm; }
nav.toc ol { list-style: none; padding: 0; margin: 0; }
nav.toc li { display: flex; align-items: baseline; margin: 0; }
nav.toc li.l1 { font-weight: 600; margin-top: 1.6mm; font-size: 10pt; line-height: 1.35; }
nav.toc li.l2 { padding-left: 7mm; font-size: 8.9pt; color: #323f4b; line-height: 1.3; }
nav.toc li a { color: inherit; text-decoration: none; }
nav.toc li .dots { flex: 1; border-bottom: 1px dotted #9aa5b1; margin: 0 2mm; transform: translateY(-3px); }
nav.toc li .pg { font-variant-numeric: tabular-nums; min-width: 8mm; text-align: right; }
h1 { font-size: 20pt; color: #1f2933; break-before: page; margin: 0 0 5mm 0; padding-bottom: 2.5mm;
     border-bottom: 2.5px solid #2f3f9e; line-height: 1.2; }
h2 { font-size: 13.5pt; color: #2f3f9e; margin: 7mm 0 2mm 0; break-after: avoid; line-height: 1.25; }
h3 { font-size: 11.5pt; margin: 5mm 0 1.5mm 0; break-after: avoid; }
p { margin: 0 0 2.6mm 0; orphans: 3; widows: 3; }
ul, ol { margin: 0 0 2.6mm 0; padding-left: 6mm; }
li { margin-bottom: 1mm; }
blockquote { margin: 3mm 0; padding: 2mm 5mm; border-left: 3px solid #2f3f9e; background: #f3f5fc; font-style: italic; }
code { font-family: Consolas, "Courier New", monospace; font-size: 9pt; background: #f1f0eb; padding: 0 1.2px; border-radius: 2px; }
pre { background: #f7f6f2; border: 1px solid #ddd8cc; border-left: 3px solid #2f3f9e; border-radius: 4px;
      padding: 2.6mm 3.4mm; font-size: 8.4pt; line-height: 1.38; white-space: pre-wrap; word-break: break-word;
      break-inside: avoid; margin: 0 0 3.2mm 0; }
pre code { background: none; padding: 0; font-size: inherit; }
table { border-collapse: collapse; width: 100%; margin: 1mm 0 3.6mm 0; font-size: 8.9pt; break-inside: auto; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th { background: #e9ecf6; text-align: left; font-weight: 600; }
th, td { border: 1px solid #cfd4dc; padding: 1.4mm 2mm; vertical-align: top; }
tbody tr:nth-child(even) td { background: #fafaf8; }
figure { margin: 3mm 0 5mm 0; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; max-height: 205mm; border: 1px solid #e4e7eb; }
figure img.shot { max-height: 118mm; }
h1.nobreak { break-before: auto; margin-top: 10mm; }
figcaption { font-size: 9pt; color: #52606d; margin-top: 2mm; font-style: italic; }
a { color: #2f3f9e; text-decoration: none; }
strong { color: #111; }
.intro-note { font-size: 9pt; color: #52606d; }
"""

HEADER = (
    '<div style="width:100%;font-family:Segoe UI,Arial,sans-serif;font-size:7.5pt;color:#7b8794;'
    'padding:0 19mm;display:flex;justify-content:space-between;">'
    "<span>Regex-Change: Complete Project Report</span><span>regex-change &middot; ascii-fullmatch-v1</span></div>"
)
FOOTER = (
    '<div style="width:100%;font-family:Segoe UI,Arial,sans-serif;font-size:7.5pt;color:#7b8794;'
    'padding:0 19mm;display:flex;justify-content:space-between;">'
    '<span>Documentation of commit ef99dae &middot; 15 November 2026</span>'
    '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>'
)

MARK = (
    '<svg class="mark" viewBox="0 0 28 28"><rect x="2.5" y="4.5" width="15" height="15" rx="3" '
    'fill="none" stroke="#2f3f9e" stroke-width="1.6"/><rect x="10.5" y="8.5" width="15" height="15" '
    'rx="3" fill="none" stroke="#b23a1e" stroke-width="1.6"/></svg>'
)


def front_matter(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    if text.startswith("---\n"):
        head, body = text[4:].split("\n---\n", 1)
        for line in head.splitlines():
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip().strip('"')
        return meta, body
    return meta, text


def slug(text: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "sec"
    s, i = base, 2
    while s in used:
        s, i = f"{base}-{i}", i + 1
    used.add(s)
    return s


def render_body(md_text: str) -> tuple[str, list[tuple[int, str, str]]]:
    md = MarkdownIt("commonmark", {"html": True}).enable("table")
    tokens = md.parse(md_text)
    toc: list[tuple[int, str, str]] = []
    used: set[str] = set()
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open" and tok.tag in ("h1", "h2"):
            inline = tokens[i + 1]
            title = inline.content.replace("{.unnumbered}", "").strip()
            inline.content = title
            if inline.children:
                for child in inline.children:
                    if child.type == "text":
                        child.content = child.content.replace("{.unnumbered}", "").rstrip()
            sid = slug(title, used)
            tok.attrSet("id", sid)
            if tok.tag == "h1" and title.startswith("Appendix") and not title.startswith("Appendix A"):
                tok.attrSet("class", "nobreak")
            toc.append((1 if tok.tag == "h1" else 2, title, sid))
    body = md.renderer.render(tokens, md.options, {})

    def figure(m: re.Match[str]) -> str:
        src, alt = m.group(1), html.unescape(m.group(2))
        uri = (HERE / src).resolve().as_uri()
        cls = ' class="shot"' if src.startswith("figures/") else ""
        return (
            f'<figure><img{cls} src="{uri}" alt="{html.escape(alt)}">'
            f"<figcaption>{html.escape(alt)}</figcaption></figure>"
        )

    body = re.sub(r'<p><img src="([^"]+)" alt="([^"]*)" ?/?></p>', figure, body)
    return body, toc


def cover(meta: dict[str, str]) -> str:
    rows = [
        ("Project", meta.get("project", "")),
        ("Document", "Complete project report (technical documentation)"),
        ("Repository state", meta.get("repository_head", "")),
        ("Report date", meta.get("date", "")),
        ("Dialect", "ascii-fullmatch-v1 (ASCII, whole-string match)"),
        ("Project status", "Finalized for local use; release decision CONDITIONAL PASS"),
    ]
    meta_rows = "".join(f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td></tr>" for a, b in rows)
    return (
        '<section class="cover"><div class="band"></div>'
        f"{MARK}"
        '<div class="kicker">Compiler Construction &middot; Formal Languages &middot; Software Engineering</div>'
        f'<h1 class="title">{html.escape(meta.get("title", ""))}</h1>'
        f'<div class="subtitle">{html.escape(meta.get("subtitle", ""))}</div>'
        f'<table class="meta">{meta_rows}</table>'
        '<div class="foot">Prepared from the repository source code, approved requirement documents and recorded '
        "verification evidence. Exact program output, recorded evidence and educational illustrations are "
        "labelled as such inside the report. No production code was modified to produce this document.</div>"
        "</section>"
    )


def toc_html(toc: list[tuple[int, str, str]], pages: dict[str, int] | None) -> str:
    items = []
    for level, title, sid in toc:
        num = pages.get(sid) if pages else None
        pg = f"{num:>3}" if num is not None else "000"
        items.append(
            f'<li class="l{level}"><a href="#{sid}">{html.escape(title)}</a>'
            f'<span class="dots"></span><span class="pg">{pg}</span></li>'
        )
    return '<nav class="toc"><h1 id="toc">Table of Contents</h1><ol>' + "".join(items) + "</ol></nav>"


def document(meta: dict[str, str], body: str, toc: list[tuple[int, str, str]], pages: dict[str, int] | None) -> str:
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(meta.get('title', 'Report'))}</title><style>{CSS}</style></head><body>"
        + toc_html(toc, pages)
        + body
        + "</body></html>"
    )


# ------------------------------------------------------------------ PDF inspection
def pdf_objects(data: bytes) -> dict[int, bytes]:
    objs: dict[int, bytes] = {}
    for m in re.finditer(rb"(\d+) 0 obj(.*?)endobj", data, re.S):
        objs[int(m.group(1))] = m.group(2)
    # Unpack object streams if the writer used them.
    for num, body in list(objs.items()):
        if b"/Type /ObjStm" in body or b"/Type/ObjStm" in body:
            n = int(re.search(rb"/N (\d+)", body).group(1))
            first = int(re.search(rb"/First (\d+)", body).group(1))
            raw = body.split(b"stream", 1)[1].lstrip(b"\r\n").rsplit(b"endstream", 1)[0]
            dec = zlib.decompress(raw)
            header = dec[:first].split()
            offs = [(int(header[2 * k]), int(header[2 * k + 1])) for k in range(n)]
            for k, (onum, off) in enumerate(offs):
                end = offs[k + 1][1] if k + 1 < n else len(dec) - first
                objs[onum] = dec[first + off : first + end]
    return objs


def page_order(objs: dict[int, bytes]) -> list[int]:
    root = next(n for n, b in objs.items() if re.search(rb"/Type\s*/Pages", b) and b"/Parent" not in b)
    out: list[int] = []

    def walk(n: int) -> None:
        body = objs[n]
        if re.search(rb"/Type\s*/Pages", body):
            kids = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S).group(1)
            for k in re.findall(rb"(\d+) 0 R", kids):
                walk(int(k))
        else:
            out.append(n)

    walk(root)
    return out


def heading_pages(pdf: bytes, ids: list[str]) -> tuple[dict[str, int], int]:
    objs = pdf_objects(pdf)
    pages = page_order(objs)
    index = {p: i + 1 for i, p in enumerate(pages)}
    found: dict[str, int] = {}
    joined = b"\n".join(objs.values())
    for sid in ids:
        m = re.search(rb"\(" + re.escape(sid.encode()) + rb"\)\s*\[\s*(\d+) 0 R", joined)
        if m is None:
            m = re.search(rb"/" + re.escape(sid.encode()) + rb"\s*\[\s*(\d+) 0 R", joined)
        if m:
            found[sid] = index.get(int(m.group(1)), -1)
    return found, len(pages)


def cover_document(meta: dict[str, str]) -> str:
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Cover</title>'
        f"<style>{CSS}\n@page {{ size: A4; margin: 0; }}</style></head><body>" + cover(meta) + "</body></html>"
    )


_REF = re.compile(rb"(\d+) 0 R(?![A-Za-z])")


def _split_stream(body: bytes) -> tuple[bytes, bytes]:
    i = body.find(b"stream")
    return (body, b"") if i < 0 else (body[:i], body[i:])


def _trailer(data: bytes) -> tuple[bytes, int]:
    tail = data[data.rfind(b"trailer") :]
    startxref = int(re.search(rb"startxref\s+(\d+)", data[-200:]).group(1))
    return tail, startxref


def prepend_cover(body_pdf: bytes, cover_pdf: bytes) -> bytes:
    """Prepend the one-page cover to the body PDF using an incremental update.

    The body's objects, links, outline and tags stay byte-identical; the cover's objects
    are copied with renumbered references, the page tree gains the cover as first kid,
    and the catalog gains /PageLabels (cover unnumbered, then 1, 2, ...)."""
    body_objs = pdf_objects(body_pdf)
    cover_objs = pdf_objects(cover_pdf)
    tail, prev = _trailer(body_pdf)
    size = int(re.search(rb"/Size (\d+)", tail).group(1))
    root = int(re.search(rb"/Root (\d+) 0 R", tail).group(1))
    info = re.search(rb"/Info (\d+) 0 R", tail)
    catalog = body_objs[root]
    pages_root = int(re.search(rb"/Pages (\d+) 0 R", catalog).group(1))
    c_tail, _ = _trailer(cover_pdf)
    c_root = int(re.search(rb"/Root (\d+) 0 R", c_tail).group(1))
    c_info = re.search(rb"/Info (\d+) 0 R", c_tail)
    c_pages = page_order(cover_objs)
    if len(c_pages) != 1:
        raise RuntimeError(f"cover rendered to {len(c_pages)} pages, expected 1")
    skip = {c_root, int(re.search(rb"/Pages (\d+) 0 R", cover_objs[c_root]).group(1))}
    if c_info:
        skip.add(int(c_info.group(1)))
    keep = sorted(n for n in cover_objs if n not in skip)
    renum = {old: size + i for i, old in enumerate(keep)}
    new_page = renum[c_pages[0]]

    def fix(m: re.Match[bytes]) -> bytes:
        n = int(m.group(1))
        return b"%d 0 R" % renum.get(n, n)

    out = bytearray(body_pdf)
    if not out.endswith(b"\n"):
        out += b"\n"
    offsets: dict[int, int] = {}
    for old in keep:
        d, st = _split_stream(cover_objs[old])
        d = _REF.sub(fix, d)
        if old == c_pages[0]:
            d = re.sub(rb"/Parent \d+ 0 R", b"/Parent %d 0 R" % pages_root, d)
        offsets[renum[old]] = len(out)
        out += b"%d 0 obj" % renum[old] + d + st + b"endobj\n"
    pr = body_objs[pages_root]
    pr = re.sub(rb"/Kids\s*\[", b"/Kids [%d 0 R " % new_page, pr, count=1)
    count = int(re.search(rb"/Count (\d+)", pr).group(1))
    pr = re.sub(rb"/Count \d+", b"/Count %d" % (count + 1), pr, count=1)
    offsets[pages_root] = len(out)
    out += b"%d 0 obj" % pages_root + pr + b"endobj\n"
    cat = catalog.rstrip()
    end = cat.rfind(b">>")
    cat = cat[:end] + b"/PageLabels << /Nums [0 << /P (Cover) >> 1 << /S /D >>] >>\n" + cat[end:]
    offsets[root] = len(out)
    out += b"%d 0 obj" % root + cat + b"\nendobj\n"
    xref_at = len(out)
    out += b"xref\n"
    for num in sorted(offsets):
        out += b"%d 1\n%010d 00000 n \n" % (num, offsets[num])
    new_size = size + len(keep)
    trailer = b"trailer\n<</Size %d\n/Root %d 0 R\n" % (new_size, root)
    if info:
        trailer += b"/Info %s 0 R\n" % info.group(1)
    trailer += b"/Prev %d>>\nstartxref\n%d\n%%%%EOF\n" % (prev, xref_at)
    out += trailer
    return bytes(out)


def render(page, html_text: str, tmp: Path) -> bytes:
    path = tmp / "report.html"
    path.write_text(html_text, encoding="utf-8")
    page.goto(path.as_uri())
    page.wait_for_load_state("networkidle")
    return page.pdf(
        format="A4",
        print_background=True,
        display_header_footer=True,
        header_template=HEADER,
        footer_template=FOOTER,
        prefer_css_page_size=True,
        outline=True,
        tagged=True,
    )


def main() -> int:
    meta, md_text = front_matter(SRC.read_text(encoding="utf-8"))
    body, toc = render_body(md_text)
    ids = [sid for _, _, sid in toc]
    with tempfile.TemporaryDirectory() as tmpdir, sync_playwright() as pw:
        tmp = Path(tmpdir)
        try:
            browser = pw.chromium.launch(channel="chrome")
        except Exception:
            browser = pw.chromium.launch()
        page = browser.new_page()
        first = render(page, document(meta, body, toc, None), tmp)
        pages, count1 = heading_pages(first, ids)
        missing = [s for s in ids if s not in pages]
        if missing:
            print("could not locate pages for:", missing, file=sys.stderr)
            return 1
        final = render(page, document(meta, body, toc, pages), tmp)
        check, count2 = heading_pages(final, ids)
        cpath = tmp / "cover.html"
        cpath.write_text(cover_document(meta), encoding="utf-8")
        page.goto(cpath.as_uri())
        page.wait_for_load_state("networkidle")
        cover_pdf = page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
        browser.close()
    merged = prepend_cover(final, cover_pdf)
    _, total = heading_pages(merged, ids)
    if check != pages or count1 != count2:
        print("pagination changed between passes", file=sys.stderr)
        return 1
    PDF.write_bytes(merged)
    print(f"wrote {PDF} ({total} pages incl. cover; body {count2} pages; {len(merged)} bytes)")
    for level, title, sid in toc:
        if level == 1:
            print(f"  p.{pages[sid]:>3}  {title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
