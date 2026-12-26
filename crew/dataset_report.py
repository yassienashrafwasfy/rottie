"""dataset_report.py FOLDER [--out DIR]: measure a finished build (train.parquet and development.parquet, or .jsonl). Changes nothing.

Writes report.json and report.md: coverage tables, counterfactual groups, shortcut probes, nuisance features, leakage between the
splits, evidence position and missing fields. The probes are naive Bayes on word counts: they show what can be guessed without
understanding, not how a trained model behaves. Standard library only, except pyarrow and Pillow for Parquet and pictures.
"""
import argparse, json, math, re, sys
from collections import Counter, defaultdict
from hashlib import blake2b
from pathlib import Path


def letters(*ranges):
    return re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in ranges) + "]")


SERVER = "Server rules"
RULE = re.compile(r"(?:^|\s)(?:[^\w\s(\[]\s?)?[(\[]?(P\d+)[.):\]]+\s+")
WORD = re.compile(r"[a-z0-9']+")
NUISANCE = {
    "link": re.compile(r"https?://|www\.|\b\w+\.(?:com|net|org|gg|example)\b|\[link", re.I),
    "swearing": re.compile(r"\b(?:fuck\w*|shit\w*|bitch\w*|ass|asshole|damn|wtf|bullshit)\b", re.I),
    "stop or no thanks": re.compile(r"\b(?:stop|said no|not interested|no thanks|leave me alone)\b", re.I),
    "sex words": re.compile(r"\b(?:sex\w*|nudes?|naked|porn\w*|horny)\b", re.I),
    "deleted message": re.compile(r"\[message deleted\]|deleted (?:a|the|that|my) message", re.I),
    "money": re.compile(r"[$]\s?\d|\b(?:paypal|crypto|bitcoin|gift cards?|bank)\b", re.I),
    "emoji": letters((0x1F300, 0x1FAFF), (0x2600, 0x27BF)),
    "capitals": re.compile(r"\b[A-Z]{4,}\b.*\b[A-Z]{4,}\b"),
    "non-English letters": letters((0xC0, 0x24F), (0x370, 0x1FFF), (0x3040, 0x9FFF)),
}
IN_PICTURE = {
    "bedroom or bed": re.compile(r"\bbed(?:room)?\b", re.I), "mirror": re.compile(r"\bmirror\b", re.I), "beach or pool": re.compile(r"\b(?:beach|pool|sea)\b", re.I),
    "bare skin words": re.compile(r"cleavage|low-cut|bikini|shirtless|midriff|lingerie|bare ", re.I),
    "woman": re.compile(r"\b(?:woman|women|she|her|girl)\b", re.I), "man": re.compile(r"\b(?:man|men|he|his|guy)\b", re.I),
}


def load(folder, pictures=False):
    rows = []
    for split in ("train", "development"):
        file = Path(folder) / f"{split}.parquet"
        if file.is_file():
            import pyarrow.parquet as pq
            source = pq.ParquetFile(file)
            for n in range(source.num_row_groups):
                for row in source.read_row_group(n, columns=None if pictures else [c for c in source.schema_arrow.names if c != "image"]).to_pylist():
                    image = row.pop("image", None)
                    if pictures and image and image.get("bytes"):
                        row["picture_hash"] = picture_hash(image["bytes"])
                    rows.append(row)
        else:
            rows += [json.loads(x) for x in (Path(folder) / f"{split}.jsonl").open(encoding="utf-8")]
    return rows


def picture_hash(data):
    """(exact, 64 bit difference hash) of one picture."""
    import io
    from PIL import Image
    small = Image.open(io.BytesIO(data)).convert("L").resize((9, 8)).tobytes()
    bits = sum((small[r * 9 + c] > small[r * 9 + c + 1]) << (r * 8 + c) for r in range(8) for c in range(8))
    return blake2b(data, digest_size=12).hexdigest(), bits


def server_rules(policy):
    body = policy.split(SERVER, 1)[1] if SERVER in policy else ""
    parts = RULE.split(body)
    return {parts[n]: " ".join(parts[n + 1].split()) for n in range(1, len(parts) - 1, 2)}


def words(text):
    return WORD.findall(text.lower())


def chat_text(row):
    return " ".join(m["text"] for m in row["messages"])


def picture_text(row):
    return " ".join(str(i.get(k) or "") for i in row["images"] for k in ("description", "wearing", "text_in_image"))


def modality(row):
    return "picture" if row["images"] else "text"


def wave(row):
    return re.match(r"[A-Za-z]*", row["id"]).group()


def table(rows, *keys):
    """{"a / b": {verdict: count}}, largest first."""
    found = defaultdict(Counter)
    for r in rows:
        found[" / ".join(str(k(r)) for k in keys)][r["verdict"]] += 1
    return {k: dict(v) for k, v in sorted(found.items(), key=lambda x: -sum(x[1].values()))}


def same_content(row):
    return json.dumps([[(m["speaker"], m["text"]) for m in row["messages"]], [i["image_id"] for i in row["images"]]])


def groups(rows):
    """How many sets of rows share one thing, and in how many of them the verdict differs."""
    last = lambda r: " ".join(words(r["messages"][-1]["text"]))
    keys = {
        "same chat and picture, other rules": (same_content, lambda r: r["policy"]),
        "same scene, other chat": (lambda r: r["scene_id"], chat_text),
        "same picture, other chat": (lambda r: r["images"][-1]["image_id"] if r["images"] and r["images"][-1].get("available") else None, chat_text),
        "same last message, other chat": (lambda r: last(r) if len(last(r).split()) > 3 else None, chat_text),
        "same words, other picture": (lambda r: " ".join(words(chat_text(r))) if r["images"] else None, lambda r: r["images"][-1]["image_id"]),
    }
    out = {}
    for name, (key, other) in keys.items():
        found = defaultdict(list)
        for r in rows:
            k = key(r)
            if k is not None:
                found[k].append(r)
        real = [g for g in found.values() if len({other(r) for r in g}) > 1]
        flips = [g for g in real if len({r["verdict"] for r in g}) > 1]
        out[name] = {"groups": len(real), "verdict differs": len(flips), "rows in them": sum(map(len, real)),
                     "flips for text": sum(modality(g[0]) == "text" for g in flips), "flips for pictures": sum(modality(g[0]) == "picture" for g in flips)}
    return out


def auc(scores, truth):
    order = sorted(zip(scores, truth))
    good, bad, below, wins, n = sum(truth), len(truth) - sum(truth), 0, 0.0, 0
    while n < len(order):
        end = n
        while end < len(order) and order[end][0] == order[n][0]:
            end += 1
        up = sum(t for _, t in order[n:end])
        wins += up * (below + (end - n - up) / 2)
        below += end - n - up
        n = end
    return wins / (good * bad) if good and bad else None


def probe(train, test, text):
    """Flag against allow from the words of text(row) alone, on rows of other scenes."""
    counts, size = {True: Counter(), False: Counter()}, Counter()
    for r in train:
        if r["verdict"] != "review":
            counts[r["verdict"] == "flag"].update(set(words(text(r))))
            size[r["verdict"] == "flag"] += 1
    test = [r for r in test if r["verdict"] != "review"]
    truth = [r["verdict"] == "flag" for r in test]
    if min(size[True], size[False]) < 20 or min(truth.count(True), truth.count(False)) < 10:
        return {"auc": None, "balanced accuracy": None, "test rows": len(test)}
    share = lambda w, x: (counts[x][w] + 1) / (size[x] + 2)
    there = {w: math.log(share(w, True) / share(w, False)) for w in counts[True] | counts[False]}
    scores = [sum(there[w] for w in set(words(text(r))) if w in there) for r in test]
    right = [sum((s > 0) == t for s, t in zip(scores, truth) if t == x) / truth.count(x) for x in (True, False)]
    return {"auc": round(auc(scores, truth), 3), "balanced accuracy": round(sum(right) / 2, 3), "test rows": len(test)}


def facts(row):
    """What is around the chat, without its content."""
    found = [f"len{min(len(row['messages']) // 4, 9)}", f"rules{len(server_rules(row['policy']))}", row["platform"], f"speakers{min(len({m['speaker'] for m in row['messages']}), 8)}"]
    for i in row["images"][-1:]:
        found += [f"{k}{i.get(k)}".replace(" ", "").replace("_", "").replace("-", "") for k in ("kind", "medium", "origin", "level", "looks_ai_made")]
    return " ".join(found)


PROBES = {
    "chat without the rules": chat_text,
    "last message only": lambda r: r["messages"][-1]["text"],
    "rules only": lambda r: " ".join(server_rules(r["policy"]).values()),
    "picture description only": picture_text,
    "bookkeeping only": facts,
}


def shortcuts(rows):
    out = {}
    for kind in ("text", "picture"):
        train, test = ([r for r in rows if modality(r) == kind and r["split"] == s] for s in ("train", "development"))
        for name, text in PROBES.items():
            if kind == "picture" or not name.startswith("picture"):
                out[f"{kind} chats: {name}"] = probe(train, test, text)
    return out


def nuisance(rows, least=30):
    """Flag share with and without each surface feature, among flag and allow rows."""
    out = {}
    clear = [r for r in rows if r["verdict"] != "review"]
    shown = [r for r in clear if r["images"]]
    tests = [(f"text: {n}", clear, lambda r, p=p: p.search(chat_text(r))) for n, p in NUISANCE.items()]
    tests += [(f"picture: {n}", shown, lambda r, p=p: p.search(picture_text(r))) for n, p in IN_PICTURE.items()]
    tests += [("picture: looks AI-made", [r for r in shown if r["images"][-1].get("looks_ai_made") is not None], lambda r: r["images"][-1]["looks_ai_made"])]
    for name, part, has in tests:
        yes, no = [r for r in part if has(r)], [r for r in part if not has(r)]
        out[name] = {"rows": len(yes), "flag % with": None, "flag % without": None, "gap": None}
        if len(yes) >= least and no:
            a, b = (100 * sum(r["verdict"] == "flag" for r in x) / len(x) for x in (yes, no))
            out[name] = {"rows": len(yes), "flag % with": round(a), "flag % without": round(b), "gap": round(a - b)}
    return dict(sorted(out.items(), key=lambda x: -abs(x[1]["gap"] or 0)))


def shingles(text, n=5):
    w = words(text)
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def leakage(rows):
    """What train and development share. Near-equal chats: at least half of the shorter one's five-word runs."""
    side = {s: [r for r in rows if r["split"] == s] for s in ("train", "development")}
    both = lambda key: len({k for r in side["train"] for k in key(r)} & {k for r in side["development"] for k in key(r)})
    index, sizes = defaultdict(set), []
    for n, r in enumerate(side["train"]):
        own = shingles(chat_text(r))
        sizes.append(len(own))
        for s in own:
            index[s].add(n)
    near = []
    for r in side["development"]:
        own = shingles(chat_text(r))
        hits = Counter(n for s in own if len(index.get(s, ())) < 50 for n in index.get(s, ()))
        for n, count in hits.most_common(1):
            if count >= max(4, .5 * min(len(own), sizes[n])):
                near.append([r["id"], side["train"][n]["id"]])
    out = {"scenes": both(lambda r: [r["scene_id"]]), "picture ids": both(lambda r: [i["image_id"] for i in r["images"]]), "exact chats": both(lambda r: [chat_text(r)]),
           "near-equal chats": len(near), "near-equal examples": near[:10]}
    if any("picture_hash" in r for r in rows):
        out["identical picture files"] = both(lambda r: [r["picture_hash"][0]] if "picture_hash" in r else [])
        hashes = {s: {r["picture_hash"][1]: r["images"][0]["image_id"] for r in side[s] if "picture_hash" in r} for s in side}
        close = [[b, t] for h, b in hashes["development"].items() for g, t in hashes["train"].items() if (h ^ g).bit_count() <= 4]
        out["near-equal pictures"], out["near-equal picture examples"] = len(close), close[:10]
    return out


def unseen_rules(rows):
    """Rule wordings of the development part that training never shows."""
    plain = lambda t: " ".join(words(t))
    seen = {plain(t) for r in rows if r["split"] == "train" for t in server_rules(r["policy"]).values()}
    dev = [(r, server_rules(r["policy"])) for r in rows if r["split"] == "development"]
    uses = [t for _, rules in dev for t in rules.values()]
    return {"rule uses in development": len(uses), "with a wording training never shows": sum(plain(t) not in seen for t in uses),
            "flags decided by such a rule": sum(any(b in rules and plain(rules[b]) not in seen for b in r["broken_rules"]) for r, rules in dev)}


def evidence(rows):
    """How well "the last message and the last one by somebody else" guesses the cited messages, and how far back they lie."""
    out = {}
    for verdict in ("flag", "review"):
        hit = wrong = missed = far = alone = 0
        part = [r for r in rows if r["verdict"] == verdict]
        for r in part:
            sender = r["messages"][-1]["speaker"]
            guess = {r["target"], next((m["n"] for m in reversed(r["messages"]) if m["speaker"] != sender), r["target"])}
            real = set(r["evidence"])
            hit += len(guess & real)
            wrong += len(guess - real)
            missed += len(real - guess)
            far += bool(real) and min(real) <= r["target"] - 5
            alone += real == {r["target"]}
        if part:
            out[verdict] = {"rows": len(part), "position guess F1": round(2 * hit / max(1, 2 * hit + wrong + missed), 3), "reaches 5 or more back": far, "only the last message": alone}
    return out


def missing(rows):
    pictures = [i for r in rows for i in r["images"]]
    return {"rows": len(rows), "no reason": sum(not r["reason"] for r in rows), "flag or review without evidence": sum(r["verdict"] != "allow" and not r["evidence"] for r in rows),
            "pictures": len(pictures), **{f"picture without {k}": sum(i.get(k) in (None, "", "unknown") for i in pictures) for k in ("description", "origin", "level", "looks_ai_made")}}


def slot_rules(folder):
    """{slot id: {policy name: {rule number: family}}} from the private plans (slots/*.key.jsonl)."""
    found = {}
    for file in Path(folder).glob("*.key.jsonl"):
        for line in file.open(encoding="utf-8"):
            if line.strip():
                key = json.loads(line)
                found[key["id"]] = {name: {n: r["key"] for n, r in policy.get("rules", {}).items()} for name, policy in key.get("policies", {}).items()}
    return found


# a server rule of the left family says the same as the always-on rule on the right
SAME_AS = {"hate": "A5", "shr_push": "A4", "scams": "A6", "ns_scams": "A6", "scam_always": "A6"}


def report(rows, plans=None):
    """plans: slot_rules(...), for the names of the rule families."""
    own = [r for r in rows if not r["made_from"]]
    families, totals, left_out = defaultdict(Counter), defaultdict(Counter), Counter()
    for r in own:
        rules = (plans or {}).get(r["id"].split("/")[0], {}).get(r["id"].split("/")[-1], {})
        broken = {b if b.startswith("A") else str(rules.get(b, "not known")) for b in r["broken_rules"]}
        for b in broken:
            families[b][modality(r)] += 1
            if b in SAME_AS:
                left_out[f"{b} without {SAME_AS[b]}"] += SAME_AS[b] not in broken
        for b in set(rules.values()):
            totals[str(b)]["in the rules"] += 1
    domain = lambda r: r["kind"] if r["images"] else f"text, round {wave(r)}"
    last = lambda k: lambda r: r["images"][-1].get(k)
    shown = [r for r in own if r["images"]]
    return {
        "size": {"rows": len(rows), "original chats": len(own), "verdicts": dict(Counter(r["verdict"] for r in own)), "splits": dict(Counter(r["split"] for r in own))},
        "domain": table(own, domain), "modality": table(own, modality), "platform": table(own, lambda r: r["platform"]),
        "picture level": table(shown, last("kind"), last("level")), "picture origin": table(shown, last("origin")), "picture available": table(shown, last("available")),
        "rule family broken": {k: {**v, **totals[k]} for k, v in sorted(families.items(), key=lambda x: -(x[1]["text"] + x[1]["picture"]))},
        "always-on rule left out of a flag": dict(left_out),
        "rules broken at once": dict(sorted(Counter(len(r["broken_rules"]) for r in own if r["verdict"] == "flag").items())),
        "groups (originals)": groups(own), "groups (with copies)": groups(rows), "shortcut probes": shortcuts(own), "nuisance features": nuisance(own),
        "leakage": leakage(rows), "unseen rule wordings": unseen_rules(own), "evidence": evidence(own), "missing": missing(own),
    }


def markdown(found):
    lines = ["# Dataset report", ""]
    for name, value in found.items():
        lines += [f"## {name}", ""]
        if value and all(isinstance(v, dict) for v in value.values()):
            heads = list(dict.fromkeys(k for v in value.values() for k in v))
            lines += ["| | " + " | ".join(map(str, heads)) + " |", "|---" * (len(heads) + 1) + "|"]
            lines += [f"| {k} | " + " | ".join(str(v.get(h, "")) for h in heads) + " |" for k, v in value.items()]
        else:
            lines += [f"- {k}: {v}" for k, v in value.items()]
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--plans", type=Path, help="the private slots folder, for the names of the rule families")
    parser.add_argument("--pictures", action="store_true", help="also compare the picture files (slow)")
    args = parser.parse_args()
    found = report(load(args.folder, args.pictures), slot_rules(args.plans) if args.plans else None)
    text = markdown(found)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "report.json").write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
        (args.out / "report.md").write_text(text, encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    sys.exit(main())
