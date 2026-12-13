"""OCR: read the text inside pictures (Tesseract, built into PyMuPDF)."""

from pathlib import Path

import fitz  # PyMuPDF

TESSDATA = Path(__file__).with_name("tessdata")  # Filled by setup_ocr.py
LANGUAGES = ["eng", "ara", "fra"]
MAX_PICTURES = 30            # OCR is slow, so limit the work for each file
MIN_PAGE_WORDS = 30          # PDF pages with fewer words may be scanned
IMAGE_TYPES = {"png", "jpg", "jpeg", "bmp", "gif", "tif", "tiff"}


def installed_languages() -> str:
    """For example 'eng+ara+fra'. Empty when OCR is not set up."""
    return "+".join(
        code for code in LANGUAGES if (TESSDATA / f"{code}.traineddata").exists()
    )


class Reader:
    """Reads pictures for one file and counts what happened."""

    def __init__(self, languages: str):
        self.languages = languages
        self.used = 0      # Pictures that gave text
        self.tried = 0
        self.skipped = 0   # Over the limit
        self.error = ""

    def allowed(self) -> bool:
        if self.tried >= MAX_PICTURES:
            self.skipped += 1
            return False
        self.tried += 1
        return True

    def page(self, page, text: str) -> str:
        """Return better text for a PDF page that is mostly a picture."""
        if len(text.split()) >= MIN_PAGE_WORDS:
            return text
        area = abs(page.rect.width * page.rect.height)
        pictures = [fitz.Rect(info["bbox"]) for info in page.get_image_info()]
        # Ignore pages that only hold small pictures such as logos
        if not any(abs(r.width * r.height) >= 0.1 * area for r in pictures):
            return text
        if not self.allowed():
            return text
        try:
            textpage = page.get_textpage_ocr(
                language=self.languages, dpi=200, full=True, tessdata=str(TESSDATA)
            )
            found = page.get_text(textpage=textpage)
        except Exception as error:  # One bad page must not stop the file
            self.error = str(error)
            return text
        if len(found.split()) <= len(text.split()):
            return text
        self.used += 1
        return found

    def image(self, data: bytes, extension: str) -> str:
        """Return the text of one picture file, for example from PowerPoint."""
        if extension not in IMAGE_TYPES:
            return ""
        try:
            size = fitz.Pixmap(data)
            if size.width < 200 or size.height < 60:  # Icons and logos
                return ""
            if not self.allowed():
                return ""
            with fitz.open(stream=data, filetype=extension) as picture:
                page = picture[0]
                # A width of 1500-2500 pixels reads well and stays quick enough
                zoom = min(max(size.width, 1500), 2500) / page.rect.width
                pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            pdf = pixmap.pdfocr_tobytes(language=self.languages, tessdata=str(TESSDATA))
            with fitz.open("pdf", pdf) as result:
                found = result[0].get_text().strip()
        except Exception as error:
            self.error = str(error)
            return ""
        if found:
            self.used += 1
        return found

    def summary(self) -> str:
        """A short note for the person, or an empty string."""
        notes = []
        if self.used:
            notes.append(f"Text read from {self.used} picture(s); check it for mistakes.")
        if self.skipped:
            notes.append(f"{self.skipped} picture(s) skipped (limit {MAX_PICTURES}).")
        if self.error:
            notes.append(f"Some pictures could not be read: {self.error[:150]}")
        return " ".join(notes)