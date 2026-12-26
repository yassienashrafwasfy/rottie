"""python x3/plan.py -> x3/{cu2,ev2,rv2}/slots.json"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import glob, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import pyarrow.parquet as pq
H = paths.WORK / "omicae/x3"; C = H.parents[1]
from specs import *
from rule_styles import read_rules
from rule_swaps import identify
from locked_test_guard import guard_texts
R = Random(20261226)
T = pq.read_table(glob.glob(str(Path.home() / ".cache/rottie-push/push-*/text/train.parquet"))[0], columns=["policy", "platform", "channel"]).to_pylist()
BANK, CH = defaultdict(set), {"discord": set(), "telegram": set()}
for r in R.sample(T, 5000):
    CH[r["platform"]].add(r["channel"])
    for n, t in read_rules(r["policy"]).items():
        k, st = identify(t)
        if st == "forbid": BANK[str(k)].add(t)
BANK = {k: sorted(v) for k, v in BANK.items()}; CH = {k: sorted(v) for k, v in CH.items()}
FILL = [k for k in ("unrelated_bot_commands", "unrelated_pizza", "unrelated_threads", "unrelated_memes", "unrelated_owner_ping", "unrelated_moderator_requests", "unrelated_roles", "unrelated_english_only", "unrelated_raids", "unrelated_religion") if k in BANK]
deck = {}
def deal(name, L):
    """even use of a list, in random order"""
    if not deck.get(name): deck[name] = R.sample(L, len(L))
    return deck[name].pop()
def base(prefix, n, own):
    platform = deal("pf", ["discord", "discord", "telegram"]); rules = [R.choice(BANK[k]) for k in R.sample(FILL, R.choice([0, 1, 2, 3, 4]))]
    at = None
    if own: at = R.randint(0, len(rules)); rules.insert(at, own)
    elif not rules: rules = [R.choice(BANK[R.choice(FILL)])]
    return {"slot": f"{prefix}-{n:04d}", "split": "development" if n % 9 == 0 else "train", "platform": platform, "channel": R.choice(CH[platform]), "community": deal("st", SETTINGS), "small_talk": deal("sm", SMALL), "tone": deal("tn", TONE), "messages": R.choice([5, 6, 6, 7, 7, 8, 9, 10]),
            "names": {}, "server_rules": {f"P{j}": x for j, x in enumerate(rules, 1)}}, (f"P{at + 1}" if at is not None else None)
def names(): return [deal("nm", NAMES) for _ in range(R.choice([3, 4, 4, 5]))]
out = {"cu2": [], "ev2": [], "rv2": []}
topics = [t for t in TOPICS]
for n in range(1, 581):
    t = deal("ct", topics); arule, key, what = TOPICS[t]; s, pos = base("CU2", n, R.choice(BANK[key]) if key else None)
    cue = deal("cue", list(CUES)); s["names"] = {"flag": names(), "allow": names()}
    s.update(type="cue", topic=t, breach=what, flag_rule=arule or pos, sides=["flag", "allow"], flag_must_use=deal("po", POLITE), allow_must_use=cue, allow_idea=CUES[cue], after=0); out["cu2"].append(s)
n = 0
for e, count in EV_COUNT.items():
    ok = [t for t in topics if t not in EV_BAN.get(e, ())]
    for _ in range(count):
        n += 1; t = deal("et" + e, ok); arule, key, what = TOPICS[t]; s, pos = base("EV2", n, R.choice(BANK[key]) if key else None); s["names"] = {"flag": names(), "allow": names()}
        s.update(type=e, topic=t, breach=what, flag_rule=arule or pos, sides=["flag", "allow"], what=EVENT[e][1], allow_kind=deal("ak" + e, ALLOW_KIND), after=R.choice([0, 0, 1, 2, 3]) if e in ("forward", "edit_hide", "edit_swap", "delete") else 0)
        if e == "poll": s["form"] = deal("pfm", POLL_FORM)
        if e == "reply_join": del s["allow_kind"]
        out["ev2"].append(s)
for n in range(1, 1301):
    t = deal("rt", list(REVIEW)); texts, fact, rev, fl, al = REVIEW[t]; s, pos = base("RV2", n, R.choice(texts) if texts else None); twin = "flag" if (n // len(REVIEW)) % 2 else "allow"
    s["names"] = {"review": names(), twin: names()}
    s.update(type=t, fact=fact, review_chat=rev, twin_chat={"flag": fl, "allow": al}[twin], doubt=deal("db" + t, DOUBT), flag_rule=pos or "A6", sides=["review", twin], after=0); out["rv2"].append(s)
for w, S in out.items():
    guard_texts([x for s in S for x in s["server_rules"].values()]); R.shuffle(S); (H / w).mkdir(exist_ok=True)
    (H / w / "slots.json").write_text(json.dumps(S, ensure_ascii=False, indent=0), encoding="utf-8")
    print(w, len(S), Counter(s["split"] for s in S), Counter(s["type"] for s in S).most_common(4), Counter(s.get("topic") for s in S).most_common(3))
