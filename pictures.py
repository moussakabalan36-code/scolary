"""Pictures for the video lesson: from the student's file first, then Wikipedia."""

import base64
import io
import posixpath
import zipfile
from collections import Counter
from urllib.parse import quote

import requests

import slides

WIKI_API = "https://en.wikipedia.org/w/api.php"
# Wikimedia asks apps to identify themselves. Add your email before publishing.
HEADERS = {"User-Agent": "StudyPDFApp/1.0 (student project) python-requests"}
THUMB_WIDTH = 500  # One of Wikimedia's standard thumbnail sizes
MAX_BYTES = 3 * 1024 * 1024
TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
         "gif": "image/gif", "webp": "image/webp"}


def data_uri(data: bytes, mime: str) -> str:
    """Store the picture inside the lesson, so the downloaded file keeps it."""
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


# =========================================================
# Pictures inside the file
# =========================================================
def pdf_pictures(file_bytes: bytes, pages: set[int]) -> dict:
    """{page number: pictures on that page, biggest first}."""
    import fitz  # PyMuPDF

    found = {}
    with fitz.open(stream=file_bytes, filetype="pdf") as pdf:
        # A picture used on many pages is a logo or a background
        repeats = Counter(
            xref for page in pdf for xref in {image[0] for image in page.get_images()}
        )
        for number in sorted(pages):
            if not 1 <= number <= pdf.page_count:
                continue
            page = pdf[number - 1]
            area = page.rect.width * page.rect.height
            candidates = []
            for info in page.get_image_info(xrefs=True):
                rect = fitz.Rect(info["bbox"]) * page.rotation_matrix
                rect = rect & page.rect
                size = rect.width * rect.height
                if rect.width < 90 or rect.height < 90 or repeats[info["xref"]] > 2:
                    continue  # Icons, lines and logos
                if size > 0.85 * area or not 0.25 <= rect.width / rect.height <= 4:
                    continue  # Scanned pages and thin banners
                candidates.append((size, rect))
            candidates.sort(key=lambda item: item[0], reverse=True)
            for _, rect in candidates[:3]:
                zoom = min(3, 640 / rect.width)
                shot = page.get_pixmap(
                    matrix=fitz.Matrix(zoom, zoom), clip=rect, alpha=False
                )
                found.setdefault(number, []).append({
                    "src": data_uri(shot.tobytes("jpg"), "image/jpeg"),
                    "credit": f"From your file, page {number}",
                })
    return found


def pptx_pictures(file_bytes: bytes, pages: set[int]) -> dict:
    """{slide number: pictures on that slide, biggest first}."""
    found = {}
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
        main = "ppt/presentation.xml"
        links = slides.relations(archive, main)
        ids = slides.read_xml(archive, main).findall("p:sldIdLst/p:sldId", slides.NS)
        names = set(archive.namelist())
        per_slide = [
            {target for kind, target in
             slides.relations(archive, links[item.get(slides.REL_ID)][1]).values()
             if kind.endswith("/image") and target in names}
            for item in ids[:slides.MAX_SLIDES]
        ]
        repeats = Counter(target for targets in per_slide for target in targets)
        for number, targets in enumerate(per_slide, start=1):
            if number not in pages:
                continue
            for target in sorted(
                targets, key=lambda t: archive.getinfo(t).file_size, reverse=True
            ):
                extension = posixpath.splitext(target)[1].lstrip(".").lower()
                size = archive.getinfo(target).file_size
                if (extension not in TYPES or repeats[target] > 2
                        or not 4000 <= size <= MAX_BYTES):
                    continue
                found.setdefault(number, []).append({
                    "src": data_uri(archive.read(target), TYPES[extension]),
                    "credit": f"From your file, slide {number}",
                })
    return found


# =========================================================
# Wikipedia
# =========================================================
def wiki_picture(term: str, used: set) -> dict | None:
    """The main picture of the best matching Wikipedia article."""
    response = requests.get(
        WIKI_API, headers=HEADERS, timeout=(5, 10),
        params={
            "action": "query", "format": "json", "generator": "search",
            "gsrsearch": term, "gsrlimit": 3, "prop": "pageimages",
            "piprop": "thumbnail|name", "pithumbsize": THUMB_WIDTH,
            "pilicense": "free", "pilimit": 3,
        },
    )
    response.raise_for_status()
    articles = response.json().get("query", {}).get("pages", {}).values()
    for article in sorted(articles, key=lambda a: a.get("index", 99)):
        url = article.get("thumbnail", {}).get("source", "")
        name = article.get("pageimage", "")
        if not url.startswith("https://upload.wikimedia.org/") or not name:
            continue
        if name in used:
            continue
        picture = requests.get(url, headers=HEADERS, timeout=(5, 15))
        picture.raise_for_status()
        mime = picture.headers.get("Content-Type", "").split(";")[0]
        if mime not in TYPES.values() or len(picture.content) > MAX_BYTES:
            continue
        used.add(name)
        return {
            "src": data_uri(picture.content, mime),
            "credit": f"Wikipedia: {article.get('title', '')}",
            "link": "https://en.wikipedia.org/wiki/File:" + quote(name),
        }
    return None


# =========================================================
# Choose one picture per scene
# =========================================================
def add_pictures(scenes: list[dict], file_bytes: bytes | None, file_name: str,
                 use_web: bool) -> int:
    """Give scenes a picture where possible. Returns how many received one."""
    pages = {page for scene in scenes for page in scene.get("pages", [])}
    from_file = {}
    if file_bytes and pages:
        reader = pptx_pictures if file_name.lower().endswith(".pptx") else pdf_pictures
        try:
            from_file = reader(file_bytes, pages)
        except Exception:  # A broken picture must never stop the video
            from_file = {}

    used = set()
    for scene in scenes:
        options = (p for page in scene.get("pages", []) for p in from_file.get(page, []))
        picture = next((p for p in options if p["src"] not in used), None)
        if picture:
            used.add(picture["src"])
            scene["image"] = picture

    if use_web:  # Fill the scenes that the file could not illustrate
        for scene in scenes:
            if "image" in scene or not scene.get("picture"):
                continue
            try:
                picture = wiki_picture(scene["picture"], used)
            except requests.RequestException:
                break  # No connection or too many requests: stop asking
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if picture:
                scene["image"] = picture
    return sum("image" in scene for scene in scenes)