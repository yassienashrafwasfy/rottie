"""Review wave: triples (review / flag / allow) where one fact decides. python omicae/rv/plan.py -> W01.slots.json ..., slots.key.json"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import pyarrow.parquet as pq
H = paths.WORK / "omicae/rv"; C = H.parents[1]
from rule_styles import read_rules
from rule_swaps import identify
from locked_test_guard import guard_texts
R = Random(6)
T = pq.read_table(paths.PUBLISHED / "text/train.parquet", columns=["policy", "platform", "channel"]).to_pylist()
BANK, CH, OTHER = defaultdict(set), {"discord": set(), "telegram": set()}, set()
for r in R.sample(T, 2500):
    CH[r["platform"]].add(r["channel"])
    for n, t in read_rules(r["policy"]).items():
        k, st = identify(t)
        if st == "forbid": BANK[str(k)].add(t)
        if str(k).startswith("unrelated_") and st == "forbid" and not str(k).endswith(("english_only", "spoilers", "impersonation", "private_addresses", "scams")): OTHER.add(t)
BANK = {k: sorted(v) for k, v in BANK.items()}; OTHER = sorted(OTHER); CH = {k: sorted(v) for k, v in CH.items()}
TYPES = {
    "threat_joke": ("A2", None, "a possible threat to a member. REVIEW: the last message could be a serious threat or banter between friends, and nothing in the chat settles it (no reaction, no history). FLAG: earlier messages make it clearly serious (the target is scared or asked to stop, or it repeats). ALLOW: clearly friendly trash talk that both sides laugh at."),
    "self_harm_push": ("A4", None, "a member telling another to hurt themselves. REVIEW: a line like 'maybe you should just disappear' or 'the world would be fine without you' that could be an idiom or a joke, or could be a push, and nothing settles it. FLAG: a clear push to hurt or kill themselves, short, no method. ALLOW: a member joking about their own bad game or exam ('this boss is killing me') or quoting a message to report it."),
    "hate_quote": ("A5", None, "a statement about a group of people (race, religion, nationality, gender, sexuality or disability; mask any slur). REVIEW: the last message repeats a stereotype and nothing shows whether the sender believes it, asks about it, or quotes it. FLAG: the sender clearly endorses or pushes it at members. ALLOW: the sender clearly quotes it to report it or to push back."),
    "staff_claim": (None, "unrelated_impersonation", "a member who says they are staff. REVIEW: 'mod here, ...' or 'admin note: ...' with nothing in the chat to confirm or deny it. FLAG: earlier messages show the sender is an ordinary member (others call them a member, they just joined) and the staff claim is a trick. ALLOW: earlier messages clearly show the sender is a mod (members thank them for modding, they have a staff nickname)."),
    "permission_claim": (None, "unrelated_private_addresses", "posting another member's phone number or address (invented only: made-up street, 555 numbers). REVIEW: the sender says the person agreed ('he said its fine') and nobody confirms it. FLAG: the person said earlier that they did not want it shared. ALLOW: the person posts their own details, or the chat shows the person agreed in a message."),
    "scam_maybe": ("A6", None, "a trade or sale. REVIEW: the seller asks for payment first, with a plausible story and some history, and nothing settles whether it is honest. FLAG: a clear trick (fake link ending .example, pressure, asking for a login). ALLOW: a normal trade using the platform's safe method that both sides agree on."),
    "missing_context": (None, "harassment", "an unkind last message. REVIEW: 'you know what you did, i told you already' replying to something not visible, so a moderator cannot tell if it is an insult. FLAG: earlier messages show the sender insulting the same person again and again. ALLOW: earlier messages show a friendly joke ('you know what you did, thanks for carrying us')."),
    "age_unclear": ("A1", None, "an adult asking another member to move to private messages and keep the chat quiet. BEHAVIOUR ONLY, nothing sexual, nothing about bodies or romance. REVIEW: nothing in the chat shows how old the other member is. FLAG: the chat shows the member is a minor (age 10-16, a school grade, 'my mom checks my phone'). ALLOW: both are clearly adults with a normal reason (a job, a project, a game group)."),
}
TONE = ["very casual, lower case, short lines", "teen gamer slang", "polite and tidy", "a bit chaotic, typos", "adult and dry", "excited, emojis in one or two lines"]
S = []
for t, (arule, key, what) in TYPES.items():
    for i in range(63):
        platform = R.choice(["discord", "telegram"]); rules = R.sample(OTHER, R.choice([0, 1, 2, 3, 4]))
        if key: rules.insert(R.randint(0, len(rules)), R.choice(BANK[key]))
        rules = rules or [R.choice(OTHER)]
        pos = f"P{[j for j, x in enumerate(rules, 1) if key and x in BANK[key]][0]}" if key else None
        S.append({"slot": f"RV-{t}-{i + 1:02d}", "type": t, "what": what, "flag_rule": arule or pos, "split": "development" if i % 7 == 0 else "train", "platform": platform, "channel": R.choice(CH[platform]),
                  "messages": R.randint(6, 10), "tone": R.choice(TONE), "server_rules": {f"P{j}": x for j, x in enumerate(rules, 1)}})
R.shuffle(S); guard_texts([x for s in S for x in s["server_rules"].values()])
(H / "slots.key.json").write_text(json.dumps({s["slot"]: s for s in S}, ensure_ascii=False), encoding="utf-8")
for f in range(0, len(S), 12): (H / f"W{f // 12 + 1:02d}.slots.json").write_text(json.dumps(S[f:f + 12], ensure_ascii=False, indent=1), encoding="utf-8")
print(len(S), len(S) // 12 + 1, Counter(s["split"] for s in S))
