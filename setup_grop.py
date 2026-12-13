"""One-time setup: edits ui.py and saves the Groq key. Put it next to app.py."""

import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
OLD_NOTE = "Answers by Gemini: file text is sent to Google."
NEW_NOTE = "Online AI: file text is sent to the AI provider."


def update_note() -> None:
    path = FOLDER / "ui.py"
    text = path.read_text(encoding="utf-8")
    if OLD_NOTE not in text:
        print("ui.py: nothing to change.")
        return
    (FOLDER / "ui_backup.py").write_text(text, encoding="utf-8")
    path.write_text(text.replace(OLD_NOTE, NEW_NOTE), encoding="utf-8")
    print("ui.py: updated (old copy saved as ui_backup.py).")


def save_secrets(values: dict) -> None:
    """Write the values, keeping any other lines already in the file."""
    path = FOLDER / ".streamlit" / "secrets.toml"
    path.parent.mkdir(exist_ok=True)
    old = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    kept = [line for line in old if line.split("=")[0].strip() not in values]
    new = [f"{name} = {json.dumps(value, ensure_ascii=False)}"
           for name, value in values.items()]
    path.write_text("\n".join(new + kept) + "\n", encoding="utf-8")
    print("Saved: .streamlit/secrets.toml")


def protect_secrets() -> None:
    """Tell Git never to upload the key or the saved results."""
    path = FOLDER / ".gitignore"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    for entry in (".streamlit/secrets.toml", "progress*.json"):
        if entry not in lines:
            lines.append(entry)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    app = FOLDER / "app.py"
    if not (app.exists() and (FOLDER / "ui.py").exists()):
        print("Put this file in the same folder as app.py and ui.py.")
        return
    if "GROQ_API_KEY" not in app.read_text(encoding="utf-8"):
        print("app.py is the old version. Replace it with the new one first.")
        return

    key = input("Paste your Groq API key, then press Enter: ").strip().strip("\"'")
    password = input("Choose an app password, then press Enter: ").strip()
    if not key or not password:
        print("Nothing changed: both the key and the password are needed.")
        return

    update_note()
    save_secrets({"GROQ_API_KEY": key, "APP_PASSWORD": password})
    protect_secrets()
    print("Done. Now restart the app.")


if __name__ == "__main__":
    main()