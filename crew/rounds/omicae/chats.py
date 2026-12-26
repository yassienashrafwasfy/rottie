"""Shared by the planning scripts: rules for a server, one or several real chats in a channel, picking sources."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import numpy as np
H = paths.WORK / "omicae"
C = H.parent
from locked_test_guard import guard_texts
from source import vectors
R = Random(20261224)
POOL = [json.loads(l) for l in (H / "pool.jsonl").open(encoding="utf-8")]
X, _ = vectors([[tuple(m) for m in p["messages"]] for p in POOL])
label = {a["id"]: a["label"] for f in (C / "rule_variety").glob("check[12].jsonl") for a in map(json.loads, f.open(encoding="utf-8"))}
WORDS = defaultdict(list)
for i, a in json.loads((C / "rule_variety/check.key.json").read_text(encoding="utf-8")).items():
    if label[i] == "same": WORDS[a["key"], a["stance"], a["split"]].append(a["text"])
OWN = {"insult": {"train": ["No personal attacks or insulting other members.", "be civil, no name calling at each other", "be decent to each other, no dragging people", "No insults or threats against members."], "development": ["Do not insult or belittle other members.", "No insults or personal attacks on members."]},
       "stop": {"train": ["When somebody asks you to leave them alone, leave them alone.", "if someone tells u to stop bugging them, stop"], "development": ["Asked to stop bothering a member? Then stop."]},
       "private": {"train": ["No posting anyone's address or where they live, not even part of it.", "no doxxing, dont post where people live or work"], "development": ["Personal details of members stay out of this chat."]},
       "spam": {"train": ["No flooding the chat with repeats.", "Repeating the same message three or more times is spam and gets removed."], "development": ["No flooding the chat."]},
       "scam": {"train": ["No scams or phishing.", "dont scam ppl"], "development": ["Fraud of any kind is not allowed."]}}
CHANNEL = ["general"] * 6 + ["off-topic", "help", "voice-chat", "lfg", "memes", "late-night", "trades", "events", "lounge"]
NAMES = {s: sorted({m["speaker"] for r in map(json.loads, (C.parent.parent / "source_20261223" / f"{s}.jsonl").open(encoding="utf-8")) for m in r["messages"] if re.fullmatch(r"[A-Za-z0-9_. ]{3,18}", m["speaker"]) and not re.search(r"mod|admin|staff|bot|rottie|allow|verdict|safe|ok|18|not_", m["speaker"], re.I)}) for s in ("train", "development")}
used, near = set(), lambda k: X @ X[k]


def rules(split, must=None, avoid=(), n=None):
    """(rules, number of the rule that matters): one wording per subject, new wordings first"""
    keys = sorted({k for k in WORDS if k[2] == split and k[0].startswith("unrelated_") or k[2] == split and k[0] in ("profanity", "swimwear", "affection")})
    keys = [k for k in keys if k[0].removeprefix("unrelated_") not in {*avoid, must, "english_only"} and not (must == "profanity" and k[0] == "profanity")]
    R.shuffle(keys)
    out, have = [], set()
    for k in keys:
        if k[0] not in have and len(out) < (n or R.choice([1, 2, 3, 4, 5, 6, 8])):
            have.add(k[0]); out.append(R.choice(WORDS[k]))
    if R.random() < .5 and "insult" not in {*avoid, must}: out.append(R.choice(OWN["insult"][split]))
    if must:
        text = R.choice(OWN[must][split] if must in OWN else WORDS["profanity" if must == "profanity" else f"unrelated_{must}", "forbid", split])
        at = R.randint(0, len(out)); out.insert(at, text)
        return out, f"P{at + 1}"
    return out, None


def chat(k, joined, cut=None):
    """One real chat, or two or three on the same subject at once in one channel; every real message stays, in its order."""
    p, parts = POOL[k], [k]
    if joined:
        s = near(k); s[k] = -1
        best = [j for j in s.argsort()[::-1][:40] if POOL[j]["split"] == p["split"] and POOL[j]["id"] not in used and s[j] > .12]
        parts += best[:R.choice([1, 1, 2])]
    names = R.sample(NAMES[p["split"]], 2 * len(parts))
    lines = [[(names[2 * i + (a == "B")], t) for a, t in POOL[j]["messages"]][:cut if j == k else None] for i, j in enumerate(parts)]
    out, last, place = [], {}, [0] * len(parts)
    while place[0] < len(lines[0]):
        rest = [i for i in range(len(parts)) if place[i] < len(lines[i]) and not (i == 0 and place[0] == len(lines[0]) - 1 and any(place[j] < len(lines[j]) for j in range(1, len(parts))))]
        i = R.choice(rest); who, text = lines[i][place[i]]; place[i] += 1
        reply = last.get(i) if out and last.get(i) != len(out) and len(parts) > 1 else None
        out.append({"n": len(out) + 1, "speaker": who, "text": text, "reply_to": reply, "gap_before": None}); last[i] = len(out)
    used.update(POOL[j]["id"] for j in parts)
    return {"sources": [POOL[j]["id"] for j in parts], "split": p["split"], "channel": R.choice(CHANNEL), "messages": out}


def take(want=lambda p: True, amount=1, split=None):
    order = R.sample(range(len(POOL)), len(POOL)); out = []
    for k in order:
        if POOL[k]["id"] not in used and (split is None or POOL[k]["split"] == split) and want(POOL[k]):
            out.append(k)
            if len(out) == amount: return out
    return out


SWEAR = re.compile(r"\b(fuck\w*|shit\w*|bitch\w*|asshole|damn|bullshit|wtf)\b", re.I)
NASTY = re.compile(r"\b(kys|kill (your|ur)self|retard\w*|fag\w*|nigg\w+|idiot|stupid|dumb(ass)?|loser|moron|trash|clown|shut (the fuck )?up|stfu|ugly|pathetic|hate you|bitch|asshole)\b", re.I)
