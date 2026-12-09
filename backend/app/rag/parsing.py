"""Turn raw files (Markdown, HTML, PDF, text) into clean text plus a title."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass


@dataclass
class Parsed:
    title: str
    text: str


SUPPORTED_EXTENSIONS = {".md", ".markdown", ".html", ".htm", ".pdf", ".txt"}

_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
_SHORTCODE_TEXT = re.compile(r"\{\{[<%]\s*glossary_tooltip[^>%]*?text=\"([^\"]+)\"[^>%]*[>%]\}\}")
_SHORTCODE = re.compile(r"\{\{[<%].*?[>%]\}\}", re.S)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MD_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_MD_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
_HTML_TAG = re.compile(r"</?(?:a|span|div|br|b|i|em|strong|code|p|sup|sub|img)[^>]*>", re.I)


def parse(filename: str, data: bytes) -> Parsed:
    name = filename.lower()
    if name.endswith(".pdf"):
        return _parse_pdf(filename, data)
    text = data.decode("utf-8", errors="replace")
    if name.endswith((".html", ".htm")):
        return _parse_html(filename, text)
    if name.endswith((".md", ".markdown")):
        return _parse_markdown(filename, text)
    return Parsed(title=_stem(filename), text=_normalize(text))


def _stem(filename: str) -> str:
    base = filename.rsplit("/", 1)[-1]
    base = base.rsplit(".", 1)[0]
    if base in ("_index", "index") and "/" in filename:
        base = filename.rsplit("/", 2)[-2]
    return base.replace("-", " ").replace("_", " ").strip().title()


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\t", "    ")
    text = re.sub(r"[  ]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_markdown(filename: str, text: str) -> Parsed:
    title = ""
    m = _FRONT_MATTER.match(text)
    if m:
        fm = m.group(1)
        t = re.search(r"^title:\s*[\"']?(.+?)[\"']?\s*$", fm, re.M)
        if t:
            title = t.group(1).strip()
        text = text[m.end():]
    text = _HTML_COMMENT.sub("", text)
    text = _SHORTCODE_TEXT.sub(r"\1", text)
    text = _SHORTCODE.sub("", text)
    text = _MD_IMAGE.sub(r"\1", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _HTML_TAG.sub("", text)
    if not title:
        h = re.search(r"^#\s+(.+)$", text, re.M)
        title = h.group(1).strip() if h else _stem(filename)
    return Parsed(title=title, text=_normalize(text))


def _parse_html(filename: str, html: str) -> Parsed:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg"]):
        tag.decompose()
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    elif soup.find("h1"):
        title = soup.find("h1").get_text(" ", strip=True)
    # Keep headings and table rows on their own lines.
    for h in soup.find_all(["h1", "h2", "h3", "h4"]):
        h.insert_before("\n\n" + "#" * int(h.name[1]) + " ")
        h.insert_after("\n\n")
    for tr in soup.find_all("tr"):
        tr.insert_after("\n")
    for cell in soup.find_all(["td", "th"]):
        cell.insert_after(" | ")
    body = soup.body or soup
    text = body.get_text("\n")
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return Parsed(title=title or _stem(filename), text=_normalize(text))


def _parse_pdf(filename: str, data: bytes) -> Parsed:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        t = page.extract_text() or ""
        if t.strip():
            pages.append(f"[page {i}]\n{t.strip()}")
    title = ""
    try:
        title = (reader.metadata.title or "").strip() if reader.metadata else ""
    except Exception:  # noqa: BLE001 - broken metadata is common in PDFs
        title = ""
    return Parsed(title=title or _stem(filename), text=_normalize("\n\n".join(pages)))
