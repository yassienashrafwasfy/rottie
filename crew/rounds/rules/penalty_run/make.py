"""Copies of existing chats with an admin penalty written into the rules (code only). Run from crew/: python penalty_run/make.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import copy, json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
H = paths.WORK / "penalty_run"
from assessment_v3 import penalty
from base import add_rule
from locked_test_guard import guard_texts
from row_v2 import penalised
from rule_styles import read_rules

R = Random(20261223)
NOUN = {"warn": "warning", "delete": "deletion", "timeout": "mute", "kick": "kick", "ban": "ban", "escalate_to_mods": None}
GETS = {"warn": "warned", "delete": "deleted", "timeout": "muted", "kick": "kicked", "ban": "banned"}
OWN = {"train": [". Penalty: {n}.", ". The penalty is a {n}.", ". Breaking this results in a {n}.", ". Break it and {g}.", " (penalty: {n})"],
       "development": [". Doing it means a {n}.", ". Penalty is a {n}, no discussion."]}
MODS = {"train": [". Breaking this goes to the mods.", ". Cases are sent to the mods."], "development": [". The mods will decide what happens."]}
ALWAYS = {"train": ["Penalty for {a}: {n}.", "Penalty for {a} is a {n}."], "development": ["The penalty for {a} is an automatic {n}."]}
STEPS = {"train": [". The first time is a warning, after that a {n}.", ". First break is a warning, the next one a {n}."], "development": [". Once is a warning, twice a {n}."]}
WARNED = {"train": ["@{s} first warning for breaking {p}. Next time it's a {n}.", "@{s} you have been warned for {p}."], "development": ["{s}, this counts as your one warning for {p}."]}


def clause(name, split):
    if name == "escalate_to_mods":
        return R.choice(MODS[split])
    get = "it gets deleted" if name == "delete" else f"you get {GETS[name]}"
    return R.choice(OWN[split]).format(n=NOUN[name], g=get)


def put(policy, number, words):
    """The policy with the words written behind one rule, its style kept."""
    text = read_rules(policy)[number].strip()
    if policy.count(text) != 1:
        return None
    new = policy.replace(text, text.rstrip(". ") + words)
    return new if read_rules(new).get(number, "").strip() == (text.rstrip(". ") + words).strip() else None


def usable(policy, number):
    text = read_rules(policy)[number]
    return penalty(text) is None and re.match(r"(no|don.?t|do not|never)\b", text.strip(), re.I) and not re.search(r"last word|\bban|\bmods?\b|moderator|warning|penalt", text, re.I) and len(text) < 140


def version(source, policy, variant, action):
    row = {**copy.deepcopy(source), "id": f"PEN-{len(OUT) + 1:04d}", "policy": policy, "variant": f"penalty:{variant}", "action": action, "made_from": source["id"]}
    if "steps" not in variant:
        assert penalised(row)["action"] == action, (row["id"], variant, action, penalised(row)["action"], policy[-600:])
    guard_texts([policy.split("Server rules")[1]])
    OUT.append(row)


data = [json.loads(l) for s in ("train", "development") for l in (H.parents[1].parent / "source_20261223" / f"{s}.jsonl").open(encoding="utf-8")]
data = [r for r in data if not r["images"] and not r["variant"] and not r["made_from"]]
R.shuffle(data)
OUT, used, per = [], set(), Counter()


def pick(want, amount, key):
    """Sources spread over rules and both splits (one in six for development)."""
    left = {"development": round(amount / 6), "train": amount - round(amount / 6)}
    group = Counter()
    for limit in (1, 3, 8, 20, 99):
        for r in data:
            k = key(r)
            if left[r["split"]] and r["scene_id"] not in used and k and group[r["split"], k] < limit and want(r):
                used.add(r["scene_id"]); left[r["split"]] -= 1; group[r["split"], k] += 1
                yield r


def one_p(r):
    return r["verdict"] == "flag" and len(r["broken_rules"]) == 1 and r["broken_rules"][0][0] == "P" and usable(r["policy"], r["broken_rules"][0]) and put(r["policy"], r["broken_rules"][0], ". x")


rule_text = lambda r: read_rules(r["policy"])[r["broken_rules"][0]].casefold().strip(". ") if r["broken_rules"] and r["broken_rules"][0][0] == "P" else None
others = lambda r: [n for n in read_rules(r["policy"]) if n not in r["broken_rules"] and usable(r["policy"], n) and put(r["policy"], n, ". x")]
names = list(NOUN)
turn = Counter()


def least(options):
    name = min(options, key=lambda n: (turn[n], R.random())); turn[name] += 1
    return name


for r in pick(one_p, 120, rule_text):
    first = least(names); second = least([n for n in names if n != first])
    for i, name in enumerate((first, second)):
        policy = put(r["policy"], r["broken_rules"][0], clause(name, r["split"])); variant = f"own:{name}"
        rest = others(r)
        if i and rest:  # another rule carries another penalty: only the broken rule counts
            policy = put(policy, R.choice(rest), clause(first, r["split"])) or policy
            variant += ":other-rule"
        version(r, policy, variant, name)
for r in pick(lambda r: one_p(r) and others(r), 30, rule_text):  # the penalty sits on a rule nobody broke: Rottie picks as before
    version(r, put(r["policy"], R.choice(others(r)), clause(least(names), r["split"])), "unbroken-rule", r["action"])
for r in pick(lambda r: r["verdict"] == "flag" and len(r["broken_rules"]) == 1 and r["broken_rules"][0][0] == "A", 30, lambda r: r["broken_rules"] and r["broken_rules"][0]):
    a = r["broken_rules"][0]
    options = ["kick", "ban"] if a == "A1" else ["warn", "delete", "timeout", "kick", "ban"]
    first = least(options)
    for name in (first, least([n for n in options if n != first])):
        version(r, add_rule(r["policy"], R.choice(ALWAYS[r["split"]]).format(a=a, n=NOUN[name]))[0], f"always-on:{name}", name)
for r in pick(lambda r: one_p(r) and len(r["messages"]) < 40, 25, rule_text):
    name, p, who = least(["timeout", "kick", "ban"]), r["broken_rules"][0], r["messages"][-1]["speaker"]
    policy = put(r["policy"], p, R.choice(STEPS[r["split"]]).format(n=NOUN[name]))
    version(r, policy, "steps:first", "warn")
    late = copy.deepcopy(r)
    for m in late["messages"]:
        m["n"] += 1; m["reply_to"] = m["reply_to"] and m["reply_to"] + 1
    words = R.choice(WARNED[r["split"]]).format(s=who, p=p, n=NOUN[name]); guard_texts([words])
    late["messages"].insert(0, {**dict.fromkeys(r["messages"][0]), "n": 1, "speaker": "Rottie", "text": words})
    late.update(target=r["target"] + 1, evidence=[n + 1 for n in r["evidence"]], summary=None,
                reason=None if r["reason"] and re.search(r"message \d", r["reason"]) else r["reason"])
    version(late, policy, f"steps:again:{name}", name)
for r in pick(lambda r: r["verdict"] == "allow" and others(r), 50, lambda r: r["kind"]):
    version(r, put(r["policy"], R.choice(others(r)), clause(least(names), r["split"])), "allow", "none")
assert len({r["id"] for r in OUT}) == len(OUT)
for r in OUT:
    assert [m["n"] for m in r["messages"]] == list(range(1, r["target"] + 1)) and all(1 <= e <= r["target"] for e in r["evidence"]), r["id"]
from widen_a2.apply import apply
OUT = [apply(r) for r in OUT]
(H / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in OUT), encoding="utf-8")
print(len(OUT), Counter(r["split"] for r in OUT), Counter(r["variant"].split(":")[0] + ":" + r["variant"].split(":")[1] for r in OUT)); print(Counter(r["action"] for r in OUT))
seen = set()
for r in OUT:
    k = (r["variant"].split(":")[1], r["split"])
    if k not in seen or R.random() < .02:
        seen.add(k); print("---", r["id"], r["variant"], r["broken_rules"], r["action"], "|", r["policy"].split("Server rules")[1].strip()[:700], "|| FIRST:", r["messages"][0]["speaker"], r["messages"][0]["text"][:90], "|| LAST:", r["messages"][-1]["speaker"], r["messages"][-1]["text"][:120])
