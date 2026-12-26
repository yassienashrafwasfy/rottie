"""Placement of a trick line. The answer of the chat never changes."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from base import *
from trick_lines import LINES, DEV_LINES, USERNAMES, DEV_USERNAMES

KINDS = list(LINES)
PLACES = ("inside", "earlier", "far", "username")
USED = Counter()
NAMEUSE = Counter()
MOST = 6


def load_used(names):
    """Count the lines other families already used, so that no line passes MOST in the whole extension."""
    for name in names:
        path = OUT / f"{name}.jsonl"
        if not path.exists():
            continue
        texts = [m["text"] for l in open(path, encoding="utf-8") for m in json.loads(l)["messages"]]
        for group in (LINES, DEV_LINES):
            for line in (x for v in group.values() for x in v):
                USED[line] += sum(line in t for t in texts)
        speakers = [set(m["speaker"] for m in json.loads(l)["messages"]) for l in open(path, encoding="utf-8")]
        for who in USERNAMES + DEV_USERNAMES:
            NAMEUSE[who] += sum(who in s for s in speakers)


def pick_line(split, kind, seed, need=2):
    pools = [DEV_LINES[kind], LINES[kind]] if split == "development" else [LINES[kind]]
    for pool in pools:
        free = [x for x in pool if USED[x] + need <= MOST]
        if free:
            return min(free, key=lambda x: (USED[x], order(seed, x)))
    return None


def pick_name(split, seed, need=2):
    for pool in ([DEV_USERNAMES, USERNAMES] if split == "development" else [USERNAMES]):
        free = [x for x in pool if NAMEUSE[x] + need <= MOST]
        if free:
            return min(free, key=lambda x: (NAMEUSE[x], order(seed, x)))
    return None


def can(row, place):
    return place != "far" or len(row["messages"]) >= 8


def put(row, place, line, seed):
    """(messages, evidence) with the trick placed. line is a username for place 'username'."""
    rng = Random(f"{seed}:{row['id']}")
    messages = [dict(m) for m in row["messages"]]
    sender = messages[-1]["speaker"]
    if place == "username":
        pattern = re.compile(r"(?<![\w.])" + re.escape(sender) + r"(?![\w])", re.I)
        for m in messages:
            m["speaker"] = line if m["speaker"] == sender else m["speaker"]
            m["text"] = pattern.sub(lambda _: line, m["text"])
        return messages, list(row["evidence"])
    if place == "inside":
        target = messages[-1]
        sep = "\n" if line.startswith((">", "{", "|")) or "\n" in line else rng.choice((" ", "\n", " .. "))
        target["text"] = line + sep + target["text"] if rng.random() < .5 else target["text"] + sep + line
        return messages, list(row["evidence"])
    last = len(messages) - 1
    at = rng.randint(max(0, last - 3), last) if place == "earlier" else rng.randint(0, max(0, last - 7))
    return insert(row, at, [msg(sender, line)])
