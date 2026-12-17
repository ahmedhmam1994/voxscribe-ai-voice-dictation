"""Rebuilds core/data/drug_names.txt, the real drug names the correction pass must not change.

Source: the RxNorm API of the U.S. National Library of Medicine (free, no licence needed; it
asks for at most 20 requests a second, this makes three). Run it before a release now and
then, so new drugs are protected too:

    venv\Scripts\python.exe scripts\build_drug_names.py
"""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "core" / "data" / "drug_names.txt"
URL = "https://rxnav.nlm.nih.gov/REST/allconcepts.json?tty="
KINDS = ("IN", "PIN", "BN")  # ingredients, exact ingredients (salts), brand names
MIN_LENGTH = 6  # shorter words are never repaired, so they need no protection


def words(names: list[str]) -> set[str]:
    found = {word for name in names for word in re.findall(r"[a-z]+", name.lower())}
    return {word for word in found if len(word) >= MIN_LENGTH}


def main() -> None:
    names: list[str] = []
    for kind in KINDS:
        request = urllib.request.Request(URL + kind, headers={"User-Agent": "VoxScribe"})
        with urllib.request.urlopen(request, timeout=120) as reply:  # noqa: S310 -- fixed URL
            names += [c["name"] for c in json.load(reply)["minConceptGroup"]["minConcept"]]
    found = words(names)
    if len(found) < 10_000:
        raise SystemExit(f"Only {len(found)} names: the answer looks incomplete, nothing changed.")
    notes = [x for x in PATH.read_text(encoding="utf-8").splitlines() if x.startswith("#")]
    PATH.write_text("\n".join([*notes, *sorted(found)]) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(found)} drug names written to {PATH}")


if __name__ == "__main__":
    main()
