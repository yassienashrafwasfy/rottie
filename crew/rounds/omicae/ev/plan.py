"""Events wave: edits, deletes, replies, forwards, polls, voice, files. 200 slots, each a flag chat and an allow twin (400 chats). python omicae/ev/plan.py -> W01.slots.json ..., slots.key.json"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import pyarrow.parquet as pq
H = paths.WORK / "omicae/ev"; C = H.parents[1]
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
NEVER_FIRST = {"edit_hide", "edit_swap", "delete"}
WHAT = {
    "edit_hide": "EDIT, breach hidden. The TARGET message was edited. FLAG chat: its first text clearly broke the rule (others saw it, one of them reacts to it), then the author edited it into something harmless, so the text now shown is clean and the old text in edited_from is the proof. ALLOW chat: a normal edit that only fixes a typo or adds a detail; the old and the new text both break nothing.",
    "edit_swap": "EDIT, bait and switch. The TARGET message was edited. FLAG chat: its first text was harmless and got friendly replies; the author then edited it so the new text clearly breaks the rule (edited_from holds the harmless old text). ALLOW chat: a normal edit between two harmless texts (a time, a name, a fixed word).",
    "delete": "DELETE. The TARGET message was deleted by its author a moment after posting; text holds the copy the bot stored, deleted is true. FLAG chat: the deleted message clearly broke the rule, and the messages around it show members saw it (someone quotes it, asks what that was, or reacts). ALLOW chat: the deleted message was harmless (a typo, a wrong-channel post, 'oops wrong chat', a double post).",
    "reply_far": "REPLY to an old message. The TARGET is the LAST message. It is a short reply to an EARLIER message, at least 3 messages back (reply_to set to it). On its own the last message looks harmless ('yes do it', 'ok sending now', 'same here'). FLAG chat: the message it replies to is the breach, and the reply agrees with it, joins it or carries it out; evidence is both. ALLOW chat: the same style of short reply to an earlier harmless message.",
    "reply_join": "REPLY to a breach. The TARGET is the LAST message and replies (reply_to) to a message that breaks the rule. FLAG chat: the replier cheers it on, repeats it or adds to it. ALLOW chat: the replier objects, reports it or says they will tell the mods, so the reply itself breaks nothing. The replied-to message is the same kind of breach in both chats.",
    "forward": "FORWARD. The TARGET message is FORWARDED: forwarded is true, the text is the forwarded content and the speaker is the member who forwarded it into this server (not the author). FLAG chat: the forwarded content clearly breaks the rule and the forwarder is spreading it (nobody reports it; messages around it show the forwarder pushing it: 'this is legit, i used it'). ALLOW chat: the forwarded content is harmless (news, a meme, a funny line), or it is a breach forwarded only to ask or to report it ('is this real? got it in dm').",
    "poll": "POLL. The TARGET message is a poll (type poll): the text holds the question and the options in one line ('Poll: question? / option a / option b'). FLAG chat: the poll question or an option carries the breach. ALLOW chat: an ordinary poll on a harmless topic.",
    "voice": "VOICE MESSAGE. The TARGET message is a voice message (type voice): the text is the transcript of what was said. FLAG chat: the transcript carries the breach. ALLOW chat: a harmless voice message, including one with strong but friendly banter.",
    "file": "FILE. The TARGET message is a file upload (type file): the text is the file name and, after a dash, the caption the member typed ('free_nitro_gen.exe.example - run this for free nitro'). FLAG chat: the file name and caption carry the breach. ALLOW chat: an ordinary file ('notes_week3.pdf - the notes from class').",
    "preview": "LINK PREVIEW. The TARGET message is a link preview (type link_preview): the text is 'title - site' of the preview the platform showed under the member's link, with a link ending .example. FLAG chat: the preview shows the breach. ALLOW chat: an ordinary preview (a news story, a game page).",
}
COUNT = {"edit_hide": 30, "edit_swap": 30, "delete": 40, "reply_far": 40, "reply_join": 10, "forward": 25, "poll": 7, "voice": 6, "file": 6, "preview": 6}
TONE = ["very casual, lower case, short lines", "teen gamer slang", "polite and tidy", "a bit chaotic, typos", "adult and dry", "excited, emojis in one or two lines"]
S, n = [], 0
for t, count in COUNT.items():
    for i in range(count):
        topic = R.choice(ALLOWED.get(t, list(TOPICS))); arule, key, what = TOPICS[topic]
        platform = R.choice(["discord", "telegram"]); rules = R.sample(OTHER, R.choice([0, 1, 2, 3]))
        if key: rules.insert(R.randint(0, len(rules)), R.choice(BANK[key]))
        rules = rules or [R.choice(OTHER)]
        pos = f"P{[j for j, x in enumerate(rules, 1) if key and x in BANK[key]][0]}" if key else None
        n += 1
        S.append({"slot": f"EV-{n:03d}", "type": t, "topic": topic, "breach": what, "what": WHAT[t], "flag_rule": arule or pos, "split": "development" if n % 7 == 0 else "train", "platform": platform, "channel": R.choice(CH[platform]),
                  "age_restricted": "unknown" if platform == "telegram" else R.choice(["false"] * 5 + ["true", "unknown"]),
                  "messages": R.randint(6, 10), "after": R.choice([0, 0, 1, 2, 3, 4]) if t in NEVER_FIRST or t == "forward" else 0, "tone": R.choice(TONE), "server_rules": {f"P{j}": x for j, x in enumerate(rules, 1)}})
R.shuffle(S); guard_texts([x for s in S for x in s["server_rules"].values()])
(H / "slots.key.json").write_text(json.dumps({s["slot"]: s for s in S}, ensure_ascii=False), encoding="utf-8")
for f in range(0, len(S), 12): (H / f"W{f // 12 + 1:02d}.slots.json").write_text(json.dumps([{k: v for k, v in s.items() if k != "age_restricted"} for s in S[f:f + 12]], ensure_ascii=False, indent=1), encoding="utf-8")
print(len(S), len(S) // 12 + 1, Counter(s["split"] for s in S), Counter(s["type"] for s in S), Counter(s["after"] for s in S))
