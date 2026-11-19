"""Unambiguous attested spellings from the training-only expanded lexicon."""
import json
import unicodedata
from functools import lru_cache
from pathlib import Path

@lru_cache(maxsize=1)
def indexes():
    root = Path(__file__).resolve().parents[4]
    paths = (root / "data/processed/expanded/lexicon.jsonl", root / "output/kannada-data/lexicon.jsonl")
    roman = {}; native = {}
    for path in paths:
        if path.exists():
            with path.open(encoding="utf-8") as rows:
                for line in rows:
                    row = json.loads(line)
                    for alias in row["aliases"]:
                        roman.setdefault((row["language"], alias.lower()), set()).add(row["native"])
                    native[(row["language"], row["native"])] = row["roman"]
    return {key: next(iter(values)) for key, values in roman.items() if len(values) == 1}, native

def lookup(word, language, direction):
    roman, native = indexes()
    key = unicodedata.normalize("NFC", word)
    return roman.get((language, key.lower())) if direction == "latin_to_devanagari" else native.get((language, key))
