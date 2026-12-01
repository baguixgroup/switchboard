"""Export an answer as Markdown, Word (.docx) or PDF, and render it as a read-only shared page.

Everything is built from the answer's Markdown with the standard library. PDF uses fpdf2 with a system
font when available (full Unicode); otherwise a small built-in writer covers Latin text.
"""
from __future__ import annotations

import html
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path

INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


# ---------------------------------------------------------------- Markdown -> simple blocks
def blocks(md: str) -> list[tuple[str, str]]:
    """(kind, text) with kind in h1/h2/h3, p, li, code, quote."""
    out: list[tuple[str, str]] = []
    para: list[str] = []
    lines = (md or "").replace("\r\n", "\n").split("\n")
    i = 0

    def flush() -> None:
        if para:
            out.append(("p", " ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(("code", "\n".join(code)))
        elif m := re.match(r"^(#{1,6})\s+(.*)$", line):
            flush()
            out.append((f"h{min(3, len(m.group(1)))}", m.group(2)))
        elif m := re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$", line):
            flush()
            out.append(("li", m.group(1)))
        elif m := re.match(r"^>\s?(.*)$", line):
            flush()
            out.append(("quote", m.group(1)))
        elif not line.strip():
            flush()
        else:
            para.append(line)
        i += 1
    flush()
    return out


def runs(text: str) -> list[tuple[str, str]]:
    """(style, text) with style in "", "b", "code"; links become their label."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            out.append(("b", part[2:-2]))
        elif part.startswith("`") and part.endswith("`"):
            out.append(("code", part[1:-1]))
        else:
            out.append(("", part))
    return out


def document_markdown(task: dict) -> str:
    when = datetime.fromtimestamp(task.get("ts") or 0).strftime("%d %B %Y, %H:%M")
    who = ((task.get("plan") or {}).get("model_label") or "").split(" (")[0]
    prompt = (task.get("prompt") or "").strip()
    asked = "\n".join("> " + line for line in prompt.splitlines()) + "\n\n" if prompt and prompt != title(task) else ""
    return (f"# {title(task)}\n\n{asked}{task.get('result') or ''}\n\n"
            f"---\n\n*{who + ' · ' if who else ''}{when} · Tazrivo*\n")


def title(task: dict) -> str:
    first = ((task.get("prompt") or "Answer").strip().splitlines() or ["Answer"])[0]
    return (first[:70] + "…") if len(first) > 70 else first


def filename(task: dict, ext: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title(task).lower()).strip("-")[:50] or "answer"
    return f"{slug}.{ext}"


# ---------------------------------------------------------------- Word
def _x(t: str) -> str:
    return html.escape(t, quote=False)


def to_docx(md: str) -> bytes:
    size = {"h1": 36, "h2": 30, "h3": 26}
    body = []
    for kind, text in blocks(md):
        if kind == "code":
            for line in text.split("\n") or [""]:
                body.append('<w:p><w:pPr><w:spacing w:after="0"/><w:shd w:val="clear" w:fill="F2F2F2"/></w:pPr>'
                            '<w:r><w:rPr><w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/>'
                            f'<w:sz w:val="19"/></w:rPr><w:t xml:space="preserve">{_x(line)}</w:t></w:r></w:p>')
            continue
        ppr = '<w:pPr><w:ind w:left="360"/></w:pPr>' if kind in ("li", "quote") else ""
        prefix = "• " if kind == "li" else ""
        rs = []
        for style, t in runs(prefix + text):
            rpr = []
            if kind in size:
                rpr.append(f'<w:b/><w:sz w:val="{size[kind]}"/>')
            if style == "b":
                rpr.append("<w:b/>")
            if style == "code":
                rpr.append('<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New"/>')
            if kind == "quote":
                rpr.append("<w:i/>")
            rs.append(f'<w:r><w:rPr>{"".join(rpr)}</w:rPr><w:t xml:space="preserve">{_x(t)}</w:t></w:r>')
        body.append(f"<w:p>{ppr}{''.join(rs)}</w:p>")
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(body) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
           '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


# ---------------------------------------------------------------- PDF
FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
MONO_CANDIDATES = ["C:/Windows/Fonts/cour.ttf", "/System/Library/Fonts/Supplemental/Courier New.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                   "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"]


def to_pdf(md: str) -> bytes:
    try:
        return _pdf_fpdf(md)
    except Exception:  # fpdf2 missing, or no usable font on this machine
        return _pdf_basic(md)


def _pdf_fpdf(md: str) -> bytes:
    from fpdf import FPDF

    font = next((f for f in FONT_CANDIDATES if Path(f).exists()), None)
    if not font:
        raise RuntimeError("no unicode font")
    mono = next((f for f in MONO_CANDIDATES if Path(f).exists()), font)
    pdf = FPDF(format="A4")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    pdf.add_font("Body", "", font)
    pdf.add_font("Mono", "", mono)
    for kind, text in blocks(md):
        plain = "".join(t for _, t in runs(text))
        if kind in ("h1", "h2", "h3"):
            pdf.set_font("Body", size={"h1": 17, "h2": 14, "h3": 12.5}[kind])
            pdf.multi_cell(0, 8, plain, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        elif kind == "code":
            pdf.set_font("Mono", size=9)
            pdf.set_fill_color(242, 242, 242)
            pdf.multi_cell(0, 4.6, text, fill=True, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        else:
            pdf.set_font("Body", size=10.5)
            prefix = "•  " if kind == "li" else ""
            pdf.set_x(pdf.l_margin + (5 if kind in ("li", "quote") else 0))
            pdf.multi_cell(0, 5.6, prefix + plain, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1.5)
    return bytes(pdf.output())


def _pdf_basic(md: str) -> bytes:
    """Dependency-free PDF (Helvetica/Courier, Latin text; other characters become '?')."""
    import textwrap

    lines: list[tuple[str, float, str]] = []  # (font, size, text)
    for kind, text in blocks(md):
        plain = "".join(t for _, t in runs(text))
        if kind in ("h1", "h2", "h3"):
            size = {"h1": 16, "h2": 13.5, "h3": 12}[kind]
            lines += [("F2", size, w) for w in textwrap.wrap(plain, int(980 / size))] + [("F1", 6, "")]
        elif kind == "code":
            lines += [("F3", 8.5, w) for raw in text.split("\n") for w in (textwrap.wrap(raw, 95) or [""])] + [("F1", 6, "")]
        else:
            prefix = "- " if kind == "li" else ""
            lines += [("F1", 10.5, w) for w in textwrap.wrap(prefix + plain, 92)] + [("F1", 6, "")]
    pages, cur, y = [], [], 800.0
    for font, size, text in lines:
        if y < 60:
            pages.append(cur)
            cur, y = [], 800.0
        cur.append((font, size, 56.0, y, text))
        y -= size * 1.45
    pages.append(cur)

    def esc(t: str) -> str:
        data = t.encode("cp1252", "replace").decode("cp1252")
        return data.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objs: list[bytes] = []
    kids = []
    fonts = "<< /F1 3 0 R /F2 4 0 R /F3 5 0 R >>"
    objs.append(b"")  # 1 catalog (filled below)
    objs.append(b"")  # 2 pages
    for base in ("Helvetica", "Helvetica-Bold", "Courier"):
        objs.append(f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} /Encoding /WinAnsiEncoding >>".encode())
    for page in pages:
        stream = "".join(f"BT /{f} {s} Tf {x} {yy:.1f} Td ({esc(t)}) Tj ET\n" for f, s, x, yy, t in page)
        data = stream.encode("cp1252", "replace")
        objs.append(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        content_id = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font {fonts} >> "
                    f"/Contents {content_id} 0 R >>".encode())
        kids.append(f"{len(objs)} 0 R")
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{n} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


# ---------------------------------------------------------------- shared page
def _html_inline(text: str) -> str:
    out = []
    for style, t in runs(text):
        t = html.escape(t)
        out.append(f"<b>{t}</b>" if style == "b" else f"<code>{t}</code>" if style == "code" else t)
    return "".join(out)


def share_page(task: dict, images: list[str], token: str) -> str:
    prompt = (task.get("prompt") or "").strip()
    asked = f'<p class="q" style="white-space:pre-wrap">{html.escape(prompt)}</p>' if prompt and prompt != title(task) else ""
    parts, in_list = [], False
    for kind, text in blocks(task.get("result") or ""):
        if kind == "li" and not in_list:
            parts.append("<ul>")
            in_list = True
        if kind != "li" and in_list:
            parts.append("</ul>")
            in_list = False
        if kind in ("h1", "h2", "h3"):
            parts.append(f"<{kind}>{_html_inline(text)}</{kind}>")
        elif kind == "code":
            parts.append(f"<pre><code>{html.escape(text)}</code></pre>")
        elif kind == "li":
            parts.append(f"<li>{_html_inline(text)}</li>")
        elif kind == "quote":
            parts.append(f"<blockquote>{_html_inline(text)}</blockquote>")
        else:
            parts.append(f"<p>{_html_inline(text)}</p>")
    if in_list:
        parts.append("</ul>")
    imgs = "".join(f'<img src="/s/{token}/file?path={html.escape(p)}" alt="">' for p in images)
    who = ((task.get("plan") or {}).get("model_label") or "").split(" (")[0]
    when = datetime.fromtimestamp(task.get("ts") or 0).strftime("%d %B %Y")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title(task))}</title><style>
:root{{--bg:#f6f5f1;--panel:#fff;--ink:#1d211f;--muted:#66706b;--line:#e3e2dc;--code:#f1f0eb}}
@media(prefers-color-scheme:dark){{:root{{--bg:#121513;--panel:#1a1e1c;--ink:#e9ebe8;--muted:#9aa39e;--line:#2b302d;--code:#222724}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:760px;margin:0 auto;padding:32px 18px 60px}} .q{{color:var(--muted);border-left:3px solid var(--line);padding-left:12px;margin:0 0 20px}}
.a{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px 20px}}
pre{{background:var(--code);padding:12px;border-radius:10px;overflow-x:auto;font-size:13.5px}} code{{font-family:ui-monospace,Menlo,Consolas,monospace}}
img{{max-width:100%;border-radius:12px;margin-top:14px;display:block}} footer{{color:var(--muted);font-size:13px;margin-top:16px}}
</style></head><body><main><h1 style="font-size:22px">{html.escape(title(task))}</h1>
{asked}<div class="a">{"".join(parts)}{imgs}</div>
<footer>Shared from Tazrivo{" · " + html.escape(who) if who else ""} · {when}</footer></main></body></html>"""
