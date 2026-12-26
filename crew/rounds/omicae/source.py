"""Real chats (Discord-OpenMicae) as raw material. python omicae/source.py -> pool.jsonl: 10,000 chats, split fixed here, before anything is added.
Another dataset only needs its own load(): a list of (id, [(speaker letter, text), ...])."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import hashlib, json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
import numpy as np
H = paths.WORK / "omicae"
C = H.parent
from locked_test_guard import guard_texts
FILE, SIZE = Path.home() / ".cache/rottie-openmicae/train.parquet", 10000
TURN = re.compile(r"<\|im_start\|>(\w+)\n(.*?)<\|im_end\|>", re.S)
EN = set("the a is it to and you i of that in for my this was but not have on just be so are like what do me if with no lol dont im its u ur he she they can".split())
# owner 2026-12-24: chats with a sign of somebody under 18 are not used, and sexual cases stay out of real people's chats
YOUNG = re.compile(r"\b(i'?m|im|i am|turn(ing|ed)?|she'?s|he'?s|ur|you'?re|only|age[d ]*) (a |only |like )?(9|1[0-7])\b(?!\s*(%|min|h\b|hour|hr|k\b|day|week|point|level|win|kill|/))|\b(9|1[0-7]) ?(yo|y/o|yrs?|years? old)\b|\b(minors?|under ?age|kids?|child(ren)?|teens?|teenager|preteen|homework|my (teacher|mom|mum|dad|parents)|(high|middle|primary|elementary) ?school|[1-9](st|nd|rd|th)? grade|grade [1-9]|freshman|sophomore|recess|school)\b", re.I)
SEXUAL = re.compile(r"\b(sex\w*|nud(e|es|ity)|naked|porn\w*|horny|dick\w*|dih|puss(y|ies)|cock|boob\w*|tits?|cum\w*|nsfw|onlyfans|of model|hentai|goon\w*|milf|rape\w*|rapist|blowjob|bj|moan\w*|thighs?|feet pics?|freaky|kink\w*|fetish\w*|bdsm|daddy|femboy\w*|r34|gyatt?|pedo\w*|groom\w*|molest\w*|virgin\w*|orgasm\w*|erotic\w*|lewd\w*|ass|booty|69|jerk(ing)? off|fap\w*|suck (my|it|me)|sucking|bed with)\b", re.I)
PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.\w{2,}|(?<!\d)\+?\d[\d ().-]{7,}\d(?!\d)|@\w+|https?://|www\.|<[@#:]|\b\d{1,5} \w+ (street|st|road|rd|avenue|ave|lane|drive)\b|\b(my (full |real )?name is|my number is|i live (in|at|on|near)|my address|discord\.gg)\b|\b[\w-]+\.(com|net|gg|org|io)\b|\w+#\d{4}", re.I)


def load():
    import pyarrow.parquet as pq
    for i, t in enumerate(pq.read_table(FILE)["text"].to_pylist()):
        yield f"OMC-{i:06d}", [("A" if a == "user" else "B", b.strip()) for a, b in TURN.findall(t)]


def words(chat):
    return re.findall(r"[a-z']{2,}", " ".join(t for _, t in chat).lower())


def english(chat):
    text = " ".join(t for _, t in chat); w = re.findall(r"[a-z']+", text.lower())
    return len(w) >= 12 and sum(x.replace("'", "") in EN for x in w) / len(w) >= .22 and sum(c.isascii() for c in text) / len(text) > .93


def vectors(chats, size=6000):
    docs = [Counter(w for w in words(c) if w.replace("'", "") not in EN and len(w) > 2) for c in chats]
    df = Counter(w for d in docs for w in d)
    vocab = {w: k for k, (w, n) in enumerate((x for x in df.most_common(size + 150)[60:] if x[1] >= 4))}
    X = np.zeros((len(docs), len(vocab)), dtype=np.float32)
    for i, d in enumerate(docs):
        for w, n in d.items():
            if w in vocab: X[i, vocab[w]] = (1 + np.log(n)) * np.log(len(docs) / df[w])
    X /= np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-6)
    return X, list(vocab)


if __name__ == "__main__":
    why, good, seen = Counter(), [], set()
    known = {re.sub(r"\W+", " ", m["text"].lower()).strip() for s in ("train", "development") for r in map(json.loads, (C.parent.parent / "source_20261223" / f"{s}.jsonl").open(encoding="utf-8")) for m in r["messages"] if len(m["text"]) > 40}
    for i, c in load():
        text = "\n".join(t for _, t in c)
        key = " ".join(sorted(set(words(c))))
        reason = ("short" if len(c) < 4 else "not english" if not english(c) else "under 18 sign" if YOUNG.search(text) else "sexual" if SEXUAL.search(text) else "personal detail" if PERSONAL.search(text)
                  else "empty or huge message" if any(not t or len(t) > 600 for _, t in c) else "repeat" if key in seen else "already in Rottie" if any(re.sub(r"\W+", " ", t.lower()).strip() in known for _, t in c if len(t) > 40) else "usable")
        why[reason] += 1; seen.add(key)
        if reason == "usable": good.append((i, c))
    print(dict(why))
    Random(1224).shuffle(good)
    clean = []
    for i, c in good:  # a chat that shares any message with the locked test ("yes", "lol") is not used either
        try:
            guard_texts(t for _, t in c); clean.append((i, c))
        except ValueError:
            why["shares a line with the locked test"] += 1
        if len(clean) == SIZE: break
    print("shares a line with the locked test", why["shares a line with the locked test"], "of", len(clean) + why["shares a line with the locked test"])
    good = clean
    X, vocab = vectors([c for _, c in good])
    rng = np.random.default_rng(5)
    K = 40; M = X[rng.choice(len(X), K, replace=False)].copy()
    for _ in range(25):
        a = (X @ M.T).argmax(1)
        for k in range(K):
            if (a == k).any(): v = X[a == k].sum(0); M[k] = v / max(np.linalg.norm(v), 1e-6)
    for k in range(K):
        print(k, int((a == k).sum()), " ".join(vocab[j] for j in M[k].argsort()[::-1][:12]))
    with (H / "pool.jsonl").open("w", encoding="utf-8") as f:
        for (i, c), k in zip(good, a):
            split = "development" if int(hashlib.sha1(i.encode()).hexdigest(), 16) % 6 == 0 else "train"
            print(json.dumps({"id": i, "split": split, "cluster": int(k), "messages": c}, ensure_ascii=False), file=f)
    print(len(good), "chats; messages", Counter(len(c) for _, c in good))
