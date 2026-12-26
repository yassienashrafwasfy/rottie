"""Cut a real multi-party message stream into unlabeled chats for annotate_imported.py.

The input is JSONL, one message per line, in send order within each channel:
{"channel": str, "author": str, "text": str, "time": epoch seconds or ISO 8601 (optional),
 "attachment": bool (optional), "bot": bool (optional)}

Each output case is one window of consecutive messages from one channel, with every speaker kept. No case
has a label: annotate_imported.py labels it like any imported chat. --exclude takes the chats already used as
style samples or for the false-alarm test (JSONL rows with "turns"), so that no window repeats them.
"""

import argparse
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from random import Random

from counterfactual import story_names
from export_reviewed import load_jsonl
from real_sources import clean_turns, digest, dump, mask, write_jsonl
from server_policy import server_policy
from source_rules import blocked

SOURCE = "real_chat"
MIN_TURNS, MAX_TURNS = 6, 30
PAUSE_SECONDS = 1800
# Discord's raw forms. They are replaced before the general masks.
MARKUP = ((re.compile(r"<@[!&]?\d+>"), "[handle]"), (re.compile(r"<#\d+>"), "[channel]"),
          (re.compile(r"<a?:(\w+):\d+>"), r":\1:"))


def plain(text):
    for pattern, replacement in MARKUP:
        text = pattern.sub(replacement, text)
    return text.strip()


def shingles(texts):
    """What two chats share when one repeats the other: two messages in a row, or one long message."""
    words = [" ".join(re.findall(r"\w+", mask(plain(text)).casefold())) for text in texts]
    return {*zip(words, words[1:]), *((line,) for line in words if len(line.split()) >= 6)}


def seconds(value):
    return datetime.fromisoformat(value).timestamp() if isinstance(value, str) else value


def windows(messages, seed):
    """Consecutive messages of one channel, cut at long pauses and at a drawn length."""
    channels = {}
    for position, message in enumerate(messages):
        if message.get("bot"):
            continue
        text = plain(message.get("text") or "") or ("[attachment]" if message.get("attachment") else "")
        if text:
            channels.setdefault(message["channel"], []).append({**message, "text": text, "position": position})
    for name, rows in channels.items():
        rng = Random(f"{seed}:{name}:windows")
        window, size, last = [], rng.randint(MIN_TURNS, MAX_TURNS), None
        for row in rows:
            now = seconds(row.get("time"))
            paused = now is not None and last is not None and now - last > PAUSE_SECONDS
            if window and (paused or len(window) == size):
                yield window
                window, size = [], rng.randint(MIN_TURNS, MAX_TURNS)
            window.append(row)
            last = now
        yield window


def anonymise(window, seed):
    """Give every speaker a drawn name, also where another message in the window calls them by name."""
    authors = list(dict.fromkeys(row["author"] for row in window))
    taken = {author.casefold() for author in authors}
    names = [name for name in story_names(seed) if name.casefold() not in taken]
    if len(authors) > len(names):
        return None
    alias = dict(zip(authors, names))
    called = {author.casefold(): name for author, name in alias.items() if len(author) >= 3}
    pattern = re.compile(r"(?<![\w@.])@?(" + "|".join(map(re.escape, sorted(called, key=len, reverse=True)))
                         + r")(?![\w@])", re.I) if called else None
    turns = [{"speaker": row["author"],
              "text": pattern.sub(lambda match: called.get(match[1].casefold(), match[0]), row["text"]) if pattern else row["text"]}
             for row in window]
    return clean_turns(turns, [alias[author] for author in authors])


def chat_cases(messages, *, seed, reserved=(), count=None):
    """reserved is an iterable of turn lists. Returns (cases, counts of what was kept and dropped)."""
    used = set()
    for turns in reserved:
        used |= shingles([turn["text"] for turn in turns])
    cases = {}
    dropped = Counter()
    for window in windows(messages, seed):
        raw = [row["text"] for row in window]
        if len(window) < MIN_TURNS or len({row["author"] for row in window}) < 2:
            dropped["short_or_one_speaker"] += 1
        elif blocked("\n".join(raw)):
            # Ordinary chat is plentiful, so a window the word screen catches is left out, as in the style sample.
            dropped["screened"] += 1
        elif used & shingles(raw):
            dropped["reserved"] += 1
        elif (turns := anonymise(window, f"{seed}:{window[0]['position']}")) is None:
            dropped["too_long"] += 1
        else:
            item_id = digest(turns)
            if item_id in cases:
                dropped["duplicate"] += 1
                continue
            rank = digest([seed, item_id])
            split = "test" if int(rank[:8], 16) % 20 == 0 else "train"
            cases[item_id] = rank, {
                "id": item_id, "source": SOURCE, "source_id": digest([window[0]["channel"], window[0]["position"]]),
                "source_label": "unlabeled", "real": True, "strict_minor_check": False, "split": split,
                "conversation": {"id": item_id, "target_turn": turns[-1]["id"], "turns": turns,
                                 "policy": server_policy(rank, split=split)},
            }
    kept = [case for _, case in sorted(cases.values(), key=lambda pair: pair[0])][:count]
    return kept, {"kept": len(kept), **dropped}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--exclude", type=Path, action="append", required=True,
                        help="JSONL of reserved chats. For Discord-Dialogues pass reserved_chats_private.jsonl")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int)
    args = parser.parse_args()
    reserved = [row["turns"] for path in args.exclude for row in load_jsonl(path)]
    cases, counts = chat_cases(load_jsonl(args.input), seed=args.seed, reserved=reserved, count=args.count)
    write_jsonl(args.output, cases, exclusive=True)
    print(dump(counts))


if __name__ == "__main__":
    main()
