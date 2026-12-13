"""Keep files, chats and study results on disk, so a refresh loses nothing.

Each browser gets its own library, named by the code in the page address
(?lib=...). This is not a login: whoever has the address can open the library.
"""

import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

import streamlit as st

ROOT = Path(os.environ.get("STUDY_DATA", Path(__file__).with_name("data")))
KEEP = ("name", "document", "messages", "opened", "plan", "mindmap", "also")
CODE = re.compile(r"[A-Za-z0-9_-]{6,40}")
MAX_AGE_DAYS = 90  # Libraries not opened for this long are removed


def library_code() -> str:
    """The code in the address; a new one is made on the first visit."""
    code = st.query_params.get("lib", "")
    if not CODE.fullmatch(str(code)):
        code = secrets.token_urlsafe(8).replace("-", "a").replace("_", "b")
        st.query_params["lib"] = code
    return code


def folder(code: str) -> Path:
    path = ROOT / code
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_atomic(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def signature(doc: dict) -> str:
    """A short fingerprint of everything except the (large) document text."""
    small = {key: doc.get(key) for key in KEEP if key != "document"}
    return hashlib.sha1(
        json.dumps(small, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def save_doc(path: Path, doc_id: str, doc: dict, with_file: bool) -> None:
    data = {key: doc[key] for key in KEEP if key in doc}
    write_atomic(path / f"{doc_id}.json", json.dumps(data, default=str).encode("utf-8"))
    if with_file and doc.get("file"):
        write_atomic(path / f"{doc_id}.bin", doc["file"])


def load_all(code: str) -> dict:
    """Every saved file of this library, newest first."""
    path = folder(code)
    docs = {}
    for item in path.glob("*.json"):
        try:
            doc = json.loads(item.read_text(encoding="utf-8"))
            if not {"name", "document", "messages", "opened"} <= set(doc):
                continue
            binary = item.with_suffix(".bin")
            if binary.exists():
                doc["file"] = binary.read_bytes()
            docs[item.stem] = doc
        except (OSError, ValueError):
            continue  # A damaged file must never stop the app
    return dict(sorted(docs.items(), key=lambda pair: -pair[1]["opened"]))


def sync(code: str, docs: dict, known: dict) -> None:
    """Write what changed since the last call and remove what was deleted.

    'known' maps a file id to the fingerprint that is already on disk.
    """
    path = folder(code)
    try:
        for doc_id, doc in docs.items():
            fingerprint = signature(doc)
            if known.get(doc_id) != fingerprint:
                save_doc(path, doc_id, doc, with_file=doc_id not in known)
                known[doc_id] = fingerprint
        for doc_id in [i for i in known if i not in docs]:
            for suffix in (".json", ".bin"):
                (path / f"{doc_id}{suffix}").unlink(missing_ok=True)
            del known[doc_id]
    except OSError:
        pass  # A full disk must not break studying


def clean_old() -> None:
    """Remove libraries that nobody opened for a long time."""
    if not ROOT.exists():
        return
    limit = time.time() - MAX_AGE_DAYS * 86400
    for path in ROOT.iterdir():
        try:
            if path.is_dir() and max(
                [item.stat().st_mtime for item in path.iterdir()] or [path.stat().st_mtime]
            ) < limit:
                for item in path.iterdir():
                    item.unlink()
                path.rmdir()
        except OSError:
            continue


def restore() -> None:
    """On the first run of a session, bring back the saved files."""
    if st.session_state.get("store_ready"):
        return
    code = library_code()
    clean_old()
    docs = load_all(code)
    st.session_state.store_code = code
    st.session_state.docs = docs
    st.session_state.store_known = {i: signature(d) for i, d in docs.items()}
    st.session_state.store_ready = True


def save() -> None:
    """Call at the end of every run."""
    if st.session_state.get("store_ready"):
        sync(st.session_state.store_code, st.session_state.docs,
             st.session_state.store_known)