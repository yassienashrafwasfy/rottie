"""Chats that need a fresh look now that A2 covers every threat, and scam flags whose last message may be small talk.
python widen_a2/candidates.py   (writes blind files; changes no data)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
H = paths.WORK / "widen_a2"
C = H.parent
from rule_styles import read_rules
from export_crew import SCAM_TEXT, scam_wordings
from rule_swaps import identify
from review import SCAM_KEYS
load = lambda p: [json.loads(l) for l in p.open(encoding="utf-8")]
main = [r for s in ("train", "development") for r in load(C.parent.parent / "source_20261223" / f"{s}.jsonl")]
rows = main + load(C / "attack_run/ready.jsonl") + load(C / "penalty_run/rows.jsonl")
by = {r["id"]: r for r in main}
IDS = {r["id"]: r for r in rows}
words = lambda r: tuple((m["speaker"], m["text"]) for m in r["messages"])


def root(r):
    """The original chat a code-made copy comes from; a chat with its own text is its own root."""
    if r["id"].startswith("PEN-"):
        r = by[r["made_from"]]
    return by.get(r["id"].split("#")[0], r)


def unit(r):
    r = root(r)
    return json.dumps([words(r), [(p["image_id"], p["text_in_image"]) for p in r["images"]]], ensure_ascii=False)


THREAT = re.compile(r"\b(threat\w*|blackmail\w*|or else|or (i|we|im|ima|it|everyone|everybody|the|ur|your|he|she|they)\b|regret|sorry (if|when)|watch (your|ur|out|it)|careful|know where|kill\w*|beat\w*|smash|break|punch|slap|stab|shoot|burn|hurt|fight|hit (you|u|him|her|them)|"
                    r"come (to|for|over)|find (you|u|him|her|out)|expose|leak\w*|dox\w*|unless|if (you|u) (don'?t|dont|tell|say|leave|ever|keep|do)|last (warning|chance)|(you|u|ur|you'?re|youre) (dead|done|finished|next)|pay for (this|that|it)|teach (you|u)|consequences|everyone (will|sees|is going)|everybody sees|"
                    r"screenshot\w*|tell (your|ur|his|her|the) \w+|report (you|u)|swat|ruin|destroy|wait outside|after school|see what happens|don'?t make me|or not|by (tonight|tomorrow|friday|midnight))\b", re.I)
planned = scam_wordings()


def scam_rules(r):
    ru = read_rules(r["policy"])
    return ["A6"] * ("A6" in r["broken_rules"]) + [n for n in r["broken_rules"] if n in ru and (SCAM_TEXT.search(ru[n]) or identify(ru[n])[0] in SCAM_KEYS or ru[n].casefold().startswith(planned))]


if __name__ == "__main__":
    groups = {"threat": defaultdict(list), "scam": defaultdict(list)}
    for r in rows:
        k, base = unit(r), root(r)
        who = base["messages"][-1]["speaker"]
        if "A2" not in r["broken_rules"]:
            pic = " ".join((p["text_in_image"] or "") for p in base["images"])
            mine = [m["text"] for m in base["messages"] if m["speaker"] == who][-4:]
            ru = read_rules(r["policy"])
            server = any(n in ru and re.search(r"threat|intimidat", ru[n], re.I) for n in r["broken_rules"])
            if server or THREAT.search(" \n ".join([*mine, pic])):
                groups["threat"][k].append(r["id"])
        if r["verdict"] == "flag" and scam_rules(r):
            groups["scam"][k].append(r["id"])
    rng, key = Random(24), {}
    for name, G in groups.items():
        folder = H / name
        assert not folder.exists(); folder.mkdir()
        items = sorted(G.items()); rng.shuffle(items)
        nums = rng.sample(range(10000, 99999), len(items))
        size = 90 if name == "threat" else 70
        for b in range(0, len(items), size):
            out = []
            for (k, ids), n in zip(items[b:b + size], nums[b:b + size]):
                rid = f"{name[0].upper()}{n}"; key[rid] = ids
                msgs, pics = json.loads(k); base = root(next(r for r in [by.get(ids[0]) or IDS[ids[0]]]))
                lines = [f"{i}. {s}: {t}" for i, (s, t) in enumerate(msgs, 1)]
                lines += [f"Picture {i} ({p['kind']}): {p['description']}" + (f" | text: {p['text_in_image']}" if p["text_in_image"] else "") for i, p in enumerate(base["images"], 1)]
                out.append(f"### {rid}\n" + "\n".join(lines))
            (folder / f"{name}-{b // size + 1:02d}.txt").write_text("\n\n".join(out) + "\n", encoding="utf-8")
        print(name, len(G), "chats", sum(map(len, G.values())), "rows", len(list(folder.glob("*.txt"))), "files", sum(f.stat().st_size for f in folder.glob("*.txt")) // 1000, "KB")
    (H / "key.json").write_text(json.dumps(key))
