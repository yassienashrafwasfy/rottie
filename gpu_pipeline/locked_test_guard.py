"""Prevent held-out message text from entering training exports."""

import hashlib
import json
import unicodedata
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUNDLED_INDEX = ROOT / "configs/locked_test_hashes.sha256"
LOCAL_INDEX = ROOT / "data_test/locked_text.sha256"


def text_hash(text):
    normalized = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    return hashlib.sha256(normalized.encode()).hexdigest() if normalized else None


@lru_cache(maxsize=4)
def read_hashes(path, mtime_ns):
    hashes = frozenset(path.read_text().splitlines())
    if not hashes or any(len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) for digest in hashes):
        raise ValueError("Invalid locked test hash index")
    return hashes


def guard_texts(texts):
    indexes = []
    for path in (BUNDLED_INDEX, LOCAL_INDEX):
        if path.is_file():
            indexes.append(read_hashes(path, path.stat().st_mtime_ns))
        elif path == LOCAL_INDEX and path.with_name("manifest.json").exists():
            raise ValueError("Locked test hash index is missing")
    if indexes:
        for text in texts:
            digest = text_hash(text)
            if any(digest in index for index in indexes):
                raise ValueError("Training export overlaps locked test text")


def guard_export(row):
    messages = row.get("messages", ())
    if row.get("split") == "test" or not messages:
        return

    def text_values():
        for message in messages:
            if message.get("role") != "user":
                continue
            content = message["content"]
            yield content
            try:
                chat = json.loads(content)
            except (ValueError, TypeError):
                continue
            if isinstance(chat, dict):
                for turn in chat.get("turns", ()):
                    if isinstance(turn, dict) and isinstance(turn.get("text"), str):
                        yield turn["text"]

    guard_texts(text_values())
