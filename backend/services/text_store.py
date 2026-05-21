from pathlib import Path
from typing import Optional


BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"


def load_text_from_payload(payload: dict) -> str:
    raw_text = (payload.get("raw_text") or payload.get("text") or "").strip()
    if raw_text:
        return raw_text
    doc_id = (payload.get("doc_id") or "").strip()
    if not doc_id:
        return ""
    for path in UPLOAD_DIR.glob(f"{doc_id}_*"):
        if path.suffix.lower() in {".txt", ".md"}:
            try:
                return path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                return ""
    return ""


def build_context_snippet(text: str, max_chars: int = 8000) -> str:
    clean = text.strip()
    if len(clean) <= max_chars:
        return clean
    return clean[:max_chars]
