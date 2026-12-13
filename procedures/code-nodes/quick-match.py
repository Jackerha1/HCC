"""The procedure whose menu button sent this question, without asking a model: the menu shown when a model fails
must still work. MENU (normalized button text -> procedure code) is put before this code by the builder."""
import re
import unicodedata


def norm(text):
    text = unicodedata.normalize("NFC", text or "").lower()
    return re.sub(r"[\s.!?]+", " ", text).strip()


def main(query: str) -> dict:
    return {"thu_tuc": MENU.get(norm(query), "")}  # noqa: F821 - MENU comes from the builder
