#!/usr/bin/env python3
"""Prepare one book and its catalog entry together. Never publishes or uploads the source."""
import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from html import escape
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
import uuid
import zipfile
import xml.etree.ElementTree as ET

LIMIT = 8 * 1024 * 1024
EPUB_TYPE = b"application/epub+zip"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,95}")
HEADING = re.compile(r"(?i)^(?:chapter\s+[\w-]+\b|prologue\b|epilogue\b)")


@dataclass
class Block:
    text: str
    tag: str
    markup: str


def clean(text):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text)


class BookHTML(HTMLParser):
    # Whitelist output markup. Discard all input attributes and active content.
    skip = {"head", "script", "style", "iframe", "object", "template", "svg", "noscript"}
    blocks = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "div", "section", "article",
              "blockquote", "li", "hr", "main", "aside"}
    inline = {"em": "em", "i": "em", "strong": "strong", "b": "strong",
              "code": "code", "sup": "sup", "sub": "sub"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.ignored, self.plain, self.parts, self.opened = [], [], [], [], []
        self.tag = "p"

    def flush(self):
        self.parts.extend(f"</{t}>" for t in reversed(self.opened))
        line = " ".join("".join(self.plain).split())
        if line:
            self.out.append(Block(line, self.tag, "".join(self.parts).strip()))
        self.plain, self.parts, self.opened = [], [], []
        self.tag = "p"

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.ignored.append(tag)
            return
        if self.ignored:
            return
        if tag in self.blocks:
            self.flush()
            if tag in {"blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}:
                self.tag = tag if tag != "blockquote" else "p"
            if tag == "li":
                self.handle_data("• ")
            if tag == "hr":
                self.out.append(Block("⁂", "p", "⁂"))
        elif tag == "br":
            self.plain.append("\n")
            self.parts.append("<br />")
        elif tag in self.inline:
            safe = self.inline[tag]
            self.opened.append(safe)
            self.parts.append(f"<{safe}>")
        elif tag == "img":
            alt = dict(attrs).get("alt", "")
            if alt:
                self.handle_data(alt)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in {"br", "img", "hr"}:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag in self.blocks:
            self.flush()
        elif tag in self.inline and self.opened and self.opened[-1] == self.inline[tag]:
            self.parts.append(f"</{self.opened.pop()}>")

    def handle_data(self, data):
        if not self.ignored:
            data = clean(data)
            self.plain.append(data)
            self.parts.append(escape(data))


def text_blocks(text):
    out, paragraph = [], []

    def flush():
        if paragraph:
            body = "\n".join(paragraph)
            out.append(Block(body, "p", "<br />".join(escape(x) for x in paragraph)))
            paragraph.clear()

    for line in clean(text).splitlines():
        line = line.strip()
        candidate = line.lstrip("#").strip()
        if candidate and (HEADING.match(candidate) or line.startswith("# ")):
            flush()
            out.append(Block(candidate, "h1", escape(candidate)))
        elif not line:
            flush()
        else:
            paragraph.append(line)
    flush()
    return out


def chapters(blocks, title):
    level = min((i.tag for i in blocks if i.tag.startswith("h") and i.text.casefold() != title.casefold()), default=None)
    current, name, result = [], title, []
    headings = {level}
    for block in blocks:
        if not current and not result and block.tag.startswith("h") and block.text.casefold() == title.casefold():
            continue
        if block.tag in headings or (block.tag.startswith("h") and HEADING.match(block.text)):
            if current:
                result.append((name, current))
            current, name = [], block.text
        current.append(block)
    if current:
        result.append((name, current))
    if not result or not any(any(b.tag == "p" for b in items) for _, items in result):
        raise ValueError("The input has no readable prose.")
    return result


def xhtml(title, language, markup):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{language}">
<head><title>{escape(title)}</title></head><body>{markup}</body></html>'''


def build_epub(data, suffix, title, author, language):
    source = data.decode("utf-8-sig")
    if suffix == ".txt":
        blocks = text_blocks(source)
    else:
        parser = BookHTML()
        parser.feed(source)
        parser.close()
        parser.flush()
        blocks = parser.out
    sections = chapters(blocks, title)
    book_id = uuid.uuid5(uuid.NAMESPACE_URL, "inkreader:" + title + ":" + hashlib.sha256(data).hexdigest())
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    toc, manifest, spine = [], [], []
    out = BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", EPUB_TYPE, compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '''<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>''')
        for i, (label, items) in enumerate(sections, 1):
            file = f"chapter-{i}.xhtml"
            markup = "\n".join(f"<{b.tag}>{b.markup}</{b.tag}>" for b in items)
            z.writestr(f"EPUB/{file}", xhtml(label, language, markup))
            toc.append(f'<li><a href="{file}">{escape(label)}</a></li>')
            manifest.append(f'<item id="c{i}" href="{file}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{i}"/>')
        nav = '<nav epub:type="toc"><h1>Contents</h1><ol>' + "\n".join(toc) + "</ol></nav>"
        z.writestr("EPUB/nav.xhtml", xhtml("Contents", language, nav))
        creator = f"<dc:creator>{escape(author)}</dc:creator>" if author else ""
        z.writestr("EPUB/content.opf", f'''<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id" xml:lang="{language}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="id">urn:uuid:{book_id}</dc:identifier><dc:title>{escape(title)}</dc:title>
<dc:language>{language}</dc:language>{creator}<meta property="dcterms:modified">{modified}</meta>
</metadata><manifest><item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>
{"".join(manifest)}</manifest><spine>{"".join(spine)}</spine></package>''')
    return out.getvalue()


def check_epub(data):
    if not 1 <= len(data) <= LIMIT:
        raise ValueError("EPUB exceeds InkReader's 8 MiB limit or is empty.")
    with zipfile.ZipFile(BytesIO(data)) as z:
        entries = z.infolist()
        paths = set(z.namelist())
        if (len(entries) > 1500 or len(entries) != len(paths) or
                sum(e.file_size for e in entries) > 32 * 1024 * 1024 or
                any(e.file_size > LIMIT or e.filename.startswith("/") or "\\" in e.filename
                    or ".." in e.filename.split("/") for e in entries)):
            raise ValueError("EPUB is unsafe or exceeds the reader's unpacked size limit.")
        if z.testzip() or z.read("mimetype") != EPUB_TYPE:
            raise ValueError("Invalid EPUB.")
        container = ET.fromstring(z.read("META-INF/container.xml"))
        rootfile = container.find(".//{*}rootfile")
        if rootfile is None:
            raise ValueError("EPUB package is missing.")
        package = ET.fromstring(z.read(rootfile.attrib["full-path"]))
        if not package.findall("./{*}spine/{*}itemref"):
            raise ValueError("EPUB contains no chapters.")


def stage(root, source, title, slug, author="", language="en"):
    if not SLUG.fullmatch(slug):
        raise ValueError("Slug must be 1–96 lowercase letters, digits or hyphens, starting with a letter or digit.")
    title, author = clean(title).strip(), clean(author).strip()
    if not title or len(title.encode("utf-16-le")) > 360:
        raise ValueError("Provide a title up to 180 UTF-16 units.")
    if not re.fullmatch(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*", language):
        raise ValueError("Invalid language code.")
    suffix = source.suffix.lower()
    if suffix not in {".txt", ".html", ".htm", ".epub"}:
        raise ValueError("Supported files: TXT, HTML, HTM and EPUB.")
    with source.open("rb") as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Input exceeds 8 MiB.")
    if suffix != ".epub":
        data = build_epub(data, suffix, title, author, language)
    check_epub(data)
    catalog_path = root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("version") != 1 or not isinstance(catalog.get("books"), list):
        raise ValueError("Unsupported catalog format.")
    relative = f"books/{slug}.epub"
    for old in catalog["books"]:
        if old["path"] != relative and old["title"].casefold() == title.casefold():
            raise ValueError("This title already exists. Reuse its existing slug.")
    entry = {"title": title, "path": relative, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    catalog["books"] = [b for b in catalog["books"] if b["path"] != relative] + [entry]
    catalog["books"].sort(key=lambda b: b["title"].casefold())
    new_catalog = (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(catalog["books"]) > 250 or len(new_catalog) > 65536:
        raise ValueError("Catalog exceeds InkReader's maximum size.")
    output = root / relative
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        tmp = Path(temp)
        (tmp / "edition.epub").write_bytes(data)
        (tmp / "catalog.json").write_bytes(new_catalog)
        (tmp / "edition.epub").replace(output)
        (tmp / "catalog.json").replace(catalog_path)
    return entry


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    p.add_argument("--slug", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--author", default="")
    p.add_argument("--language", default="en")
    args = p.parse_args()
    try:
        entry = stage(args.root, args.source, args.title, args.slug, args.author, args.language)
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile, ET.ParseError) as e:
        p.exit(1, f"Cannot prepare book: {e}\n")
    print(f"Prepared {entry['path']} and updated catalog.json. Review and commit both together.")


if __name__ == "__main__":
    main()
