"""One-time setup: download the OCR language files into the 'tessdata' folder."""

from pathlib import Path

import requests

FOLDER = Path(__file__).resolve().parent / "tessdata"
# Official Tesseract project (open source, Apache 2.0)
SOURCE = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/"
LANGUAGES = {"eng": "English", "ara": "Arabic", "fra": "French"}


def download(code: str) -> None:
    target = FOLDER / f"{code}.traineddata"
    if target.exists():
        print(f"{LANGUAGES[code]}: already installed.")
        return
    print(f"{LANGUAGES[code]}: downloading...")
    response = requests.get(SOURCE + target.name, timeout=120)
    response.raise_for_status()
    if len(response.content) < 100_000:
        raise ValueError("The downloaded file is too small.")
    temporary = target.with_suffix(".part")
    temporary.write_bytes(response.content)
    temporary.replace(target)  # Only complete files get the final name
    print(f"{LANGUAGES[code]}: done.")


def main() -> None:
    FOLDER.mkdir(exist_ok=True)
    try:
        for code in LANGUAGES:
            download(code)
    except (requests.RequestException, OSError, ValueError) as error:
        print(f"Download failed: {error}")
        print("Check your internet connection and run this file again.")
        return
    print("OCR is ready. Restart the app and upload your file again.")


if __name__ == "__main__":
    main()