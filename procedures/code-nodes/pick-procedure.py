"""The procedure the classifying model named. LABELS (the procedure codes) is put before this code by the builder.
Anything else, or more than one code, goes to the free-question branch ("khac")."""


def main(text: str) -> dict:
    low = (text or "").lower()
    found = [code for code in LABELS if code in low]  # noqa: F821 - LABELS comes from the builder
    return {"thu_tuc": found[0] if len(found) == 1 else "khac"}
