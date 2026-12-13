"""Read PowerPoint (.pptx) files using only Python's standard library."""

import io
import posixpath
import zipfile
import xml.etree.ElementTree as ET

MAX_SLIDES = 400
MAX_PART_BYTES = 10 * 1024 * 1024  # One slide's XML is never this big
MAX_PICTURE_BYTES = 15 * 1024 * 1024

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    if archive.getinfo(name).file_size > MAX_PART_BYTES:
        raise ValueError("This PowerPoint file is too large to read.")
    data = archive.read(name)
    if b"<!DOCTYPE" in data:  # Real PowerPoint files never contain this
        raise ValueError("This PowerPoint file is not valid.")
    return ET.fromstring(data)


def relations(archive: zipfile.ZipFile, part: str) -> dict:
    """Map each link id of a part to (type, file name inside the archive)."""
    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", name + ".rels")
    if path not in archive.namelist():
        return {}
    links = {}
    for item in read_xml(archive, path):
        target = item.get("Target", "")
        full = (target.lstrip("/") if target.startswith("/")
                else posixpath.normpath(posixpath.join(folder, target)))
        links[item.get("Id")] = (item.get("Type", ""), full)
    return links


def paragraphs(element: ET.Element) -> list[str]:
    """The visible text, one line per paragraph."""
    lines = []
    for paragraph in element.iter(f"{{{NS['a']}}}p"):
        # Runs only: this skips automatic fields such as slide numbers
        line = "".join(t.text or "" for t in paragraph.findall("a:r/a:t", NS)).strip()
        if line:
            lines.append(line)
    return lines


def read_slides(file_bytes: bytes, reader=None) -> list[str]:
    """Return the text of every slide, in order, including speaker notes.

    'reader' (see ocr.py) also reads the text inside the pictures.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            main = "ppt/presentation.xml"
            links = relations(archive, main)
            ids = read_xml(archive, main).findall("p:sldIdLst/p:sldId", NS)
            if len(ids) > MAX_SLIDES:
                raise ValueError(f"The file has more than {MAX_SLIDES} slides.")

            slides = []
            seen = set()  # A picture repeated on many slides is read once
            for item in ids:
                part = links[item.get(REL_ID)][1]
                lines = paragraphs(read_xml(archive, part))
                for kind, target in relations(archive, part).values():
                    if kind.endswith("/notesSlide"):
                        lines += paragraphs(read_xml(archive, target))
                    elif (reader and kind.endswith("/image") and target not in seen
                          and target in archive.namelist()
                          and archive.getinfo(target).file_size <= MAX_PICTURE_BYTES):
                        seen.add(target)
                        extension = posixpath.splitext(target)[1].lstrip(".").lower()
                        found = reader.image(archive.read(target), extension)
                        if found:
                            lines.append(found)
                slides.append("\n".join(lines))
            return slides
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ValueError(
            "Could not read this PowerPoint. Save it as .pptx without a password."
        )


def process_slides(file_bytes: bytes, split_into_chunks, chunk_size: int,
                   reader=None) -> dict:
    """Build the same kind of document as a PDF; short slides are grouped."""
    slides = read_slides(file_bytes, reader)
    chunks, group, word_count = [], [], 0

    def close_group() -> None:
        if not group:
            return
        first, last = group[0][0], group[-1][0]
        label = f"Slide {first}" if first == last else f"Slides {first}-{last}"
        text = "\n".join(f"(Slide {number}) {body}" for number, body in group)
        pieces = split_into_chunks(text) if len(text.split()) > chunk_size else [text]
        chunks.extend({"page": first, "label": label, "text": piece} for piece in pieces)
        group.clear()

    for number, body in enumerate(slides, start=1):
        words = len(body.split())
        if not words:
            continue  # Nothing readable on this slide
        word_count += words
        if sum(len(text.split()) for _, text in group) + words > chunk_size:
            close_group()
        group.append((number, body))
    close_group()

    return {"pages": len(slides), "words": word_count, "chunks": chunks, "unit": "slides"}