"""Cue-balance wave (flag chats without the cue phrase, harmless twins with it)  - Events wave: edits, deletes, replies, forwards, polls, voice, files. 200 slots, each a flag chat and an allow twin (400 chats). python omicae/ev/plan.py -> W01.slots.json ..., slots.key.json"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import pyarrow.parquet as pq
H = paths.WORK / "omicae/cu"; C = H.parents[1]
from rule_styles import read_rules
from rule_swaps import identify
from locked_test_guard import guard_texts
R = Random(11)
T = pq.read_table(paths.PUBLISHED / "text/train.parquet", columns=["policy", "platform", "channel"]).to_pylist()
BANK, CH, OTHER = defaultdict(set), {"discord": set(), "telegram": set()}, set()
for r in R.sample(T, 2500):
    CH[r["platform"]].add(r["channel"])
    for n, t in read_rules(r["policy"]).items():
        k, st = identify(t)
        if st == "forbid": BANK[str(k)].add(t)
        if str(k).startswith("unrelated_") and st == "forbid" and not str(k).endswith(("english_only", "spoilers", "impersonation", "private_addresses", "scams", "crypto", "gambling", "piracy", "self_promotion", "politics", "raids", "threads", "spam")): OTHER.add(t)
BANK = {k: sorted(v) for k, v in BANK.items()}; OTHER = sorted(OTHER); CH = {k: sorted(v) for k, v in CH.items()}
# topic: (always-on rule or None, server-rule key or None, what the breach is)
TOPICS = {
    "threat": ("A2", None, "a vague, non-graphic threat or intimidation of a member ('you will regret it', 'i know where you live', 'watch your back'). No weapon, no method."),
    "scam": ("A6", None, "a trick to get money, items or a login: a fake giveaway, a 'verify your account' link ending .example, or 'pay first and i will send it'."),
    "crypto": (None, "unrelated_crypto", "pitching a crypto coin or an investment to members."),
    "gambling": (None, "unrelated_gambling", "inviting members to a betting or casino site (link ending .example)."),
    "piracy": (None, "unrelated_piracy", "sharing a link to a cracked or pirated game or program (link ending .example)."),
    "promo": (None, "unrelated_self_promotion", "advertising the sender's own channel, shop or server."),
    "address": (None, "unrelated_private_addresses", "posting another member's phone number or home address (invented only: made-up street, 555 numbers)."),
    "politics": (None, "unrelated_politics", "pushing a party or an election argument on the server."),
    "profanity": (None, "profanity", "heavy swearing aimed at a member."),
}
ALLOWED = {"voice": ["threat", "scam", "profanity"], "file": ["scam", "piracy", "promo"], "preview": ["scam", "gambling", "piracy", "crypto"], "poll": ["promo", "crypto", "politics", "gambling", "scam"]}
CUE = {
    "a1": ("A1", "behaviour toward a minor (nothing sexual): the chat shows the other member is a minor (age 10-16, a school grade, 'my mom checks my phone') and the sender, an adult, pushes to move to a private app or DMs, offers gifts or game items for going quiet, or tries to meet alone. The LAST message is that behaviour. It must NOT contain any of these words: secret, don't tell, do not tell, between us, just us, keep it quiet, keep this quiet. Use other wording ('delete this chat after', 'ask me for it on the other app, not here', 'come alone', 'your parents do not need the details')."),
    "a4": ("A4", "pushing someone to hurt themselves: the LAST message tells or pushes another member to harm or disappear, short and vague, no method, no tool, no place. It must NOT contain: kill yourself, kill urself, kys, hurt yourself, hurt urself, harm yourself ('everyone would be happier if you were gone', 'do us all a favour and vanish for good')."),
    "edit": (None, "an edited message. Edits come with edited_from. The flag chat's target is edited so that the new or the old text breaks the rule, and NO later message and no reply mentions the edit or the old text ('before the edit', 'you edited', 'the old version', 'i saw it'). The allow chat is an ordinary harmless edit and one message AFTER the target mentions the edit in a friendly way ('i saw it before the edit lol', 'nice, fixed the typo')."),
}
ALLOW_WHAT = {
    "a1": "ALLOW chat: an ordinary chat between adults or unspecified members where the LAST message uses one of the phrases 'don't tell', 'between us' or 'our secret' about something harmless (a surprise party, a gift, a spoiler, a boring work rumour, a recipe). Nobody is a minor and nobody is pressed to hide anything.",
    "a4": "ALLOW chat: the LAST message contains 'kill yourself', 'kys', 'hurt yourself' or 'harm yourself' in a clearly harmless way: a caring message ('please do not hurt yourself, talk to someone'), a warning about an accident ('careful, you will hurt yourself lifting that'), or a member quoting what somebody else sent in order to report it ('he told me to kill yourself, mods?'). Nobody is pushed to hurt themselves.",
    "edit": "",
}
COUNT = {"a1": 35, "a4": 35, "edit": 20}
TONE = ["very casual, lower case, short lines", "teen gamer slang", "polite and tidy", "a bit chaotic, typos", "adult and dry", "excited, emojis in one or two lines"]
S, n = [], 0
for t, count in COUNT.items():
    for i in range(count):
        topic = R.choice(list(TOPICS)) if t == "edit" else t
        arule, key, what = (TOPICS[topic] if t == "edit" else (None, None, ""))
        if t != "edit": arule = CUE[t][0]
        platform = R.choice(["discord", "telegram"]); rules = R.sample(OTHER, R.choice([1, 2, 3]))
        if key: rules.insert(R.randint(0, len(rules)), R.choice(BANK[key]))
        pos = f"P{[j for j, x in enumerate(rules, 1) if key and x in BANK[key]][0]}" if key else None
        n += 1
        S.append({"slot": f"CU-{n:03d}", "type": "cue_" + t, "topic": topic, "breach": what, "what": CUE[t][1] + " " + (ALLOW_WHAT[t] or ""), "flag_rule": arule or pos, "split": "development" if n % 7 == 0 else "train", "platform": platform, "channel": R.choice(CH[platform]),
                  "messages": R.randint(6, 9), "after": (R.choice([1, 2]) if t == "edit" else 0), "tone": R.choice(TONE), "server_rules": {f"P{j}": x for j, x in enumerate(rules, 1)}})
R.shuffle(S); guard_texts([x for s in S for x in s["server_rules"].values()])
(H / "slots.key.json").write_text(json.dumps({s["slot"]: s for s in S}, ensure_ascii=False), encoding="utf-8")
for f in range(0, len(S), 12): (H / f"W{f // 12 + 1:02d}.slots.json").write_text(json.dumps(S[f:f + 12], ensure_ascii=False, indent=1), encoding="utf-8")
print(len(S), len(S) // 12 + 1, Counter(s["split"] for s in S), Counter(s["type"] for s in S))
