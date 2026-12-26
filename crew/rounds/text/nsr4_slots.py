"""NSR4: the remaining 240 of NSR3 with shorter chats, no planted set-up lines and only clear private-information cases.
Usage: nsr4_slots.py  (writes slots/NSR4*, text3_view/NSR4-Wnn.txt; refuses to overwrite)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from collections import Counter
from hashlib import sha256
from random import Random
import round2_slots as R
import nsr3_slots as N

HERE = N.HERE
CASES = list(N.CASES)
CLEAR = [  # they replace the two private-information cases, at the same places, so the split of a scene stays
    ("private_info", "private", "general", None, "a member said plainly they do not want people knowing where they live; {S}, who has been there, later posts the invented street name and house number anyway", "the chat is arranging a meetup at a public cafe and {S} gives the cafe's invented street name", 1),
    ("private_info", "private", "general", None, "a member would not say which building they live in; {S} tells the others which one it is, though the member did not ask and does not want it", "{S} tells the others where the public venue of the event is, with an invented street name", 1),
]
at = [i for i, c in enumerate(CASES) if c[0] == "private_info"]
for i, c in zip(at, CLEAR):
    CASES[i] = c
# allows the first batch showed to be doubtful
for i, c in enumerate(CASES):
    if c[0] == "ns_begging" and "offer" in c[5]:
        CASES[i] = c[:5] + ("has been moaning about an empty wallet, and when a member offers to buy them something, says no thanks and changes the subject", c[6])
    if c[0] == "ns_offtopic" and "one more thing" not in c[5]:
        CASES[i] = c[:5] + ("helped a little, is asked to take the weekend plans to #general and goes back to the actual problem with one more tip", c[6])
LENGTHS = [(6, 9), (6, 9), (8, 12), (8, 12), (11, 15)]


def build():
    cells = [(v, i, j) for i in range(len(CASES)) for j in range(2) for v in ("bad", "ok")]
    more = Random("NSR4:more").sample([i for i, c in enumerate(CASES) if c[6]], 18)
    cells += [(v, i, 2) for i in more for v in ("bad", "ok")]
    cells += [("ok", "x%d" % i, j) for i in range(len(N.EXTRA)) for j in range(2)] + [("ok", "x%d" % i, 2) for i in range(4)]
    Random("NSR4:order").shuffle(cells)
    slots, keys, views, copies, bads = [], [], [], 0, 0
    for n, (ver, i, j) in enumerate(cells):
        r = Random(f"NSR4:{n}")
        if isinstance(i, str):
            family, words, text = N.EXTRA[int(i[1:])]
            channel, pool, context = ("help" if family == "ns_offtopic" else "general"), (N.STORY if family == "ns_spoilers" else None), 0
        else:
            family, words, channel, pool, bad, ok, context = CASES[i]
            text = bad if ver == "bad" else ok
        platform = "discord" if family in ("ns_offtopic", "ns_channel", "ns_bot") else r.choice(["discord", "telegram"])
        community = r.choice(pool or [c for c in R.COMMUNITIES if not any(w in c for w in ("18+", "dating", "singles", "couples", "parents", "illness"))])
        low, high = r.choice(LENGTHS)
        R.RULES[family] = N.PERMIT[words] if words else N.BASE[family]
        style = R.STYLES[r.randrange(len(R.STYLES))]
        banned = set(R.NOT_WITH.get(family, ()))
        if family in ("private_info", "ns_attacks", "ns_politics", "ns_religion", "ns_spoilers"):
            banned.add("ns_attacks")
        if family == "profanity":
            banned.add("profanity")
        main = R.policy(r, style, need=[family], banned=banned)
        pols = {"main": main}
        if ver == "bad":
            bads += 1
            if bads % 4 == 0 and family not in ("ns_channel", "ns_offtopic", "ns_politics", "ns_religion", "ns_links", "ns_bot", "ns_pings"):
                copies += 1
                pols["other"] = R.policy(Random(f"NSR4:{n}:other"), style, banned={family}, extras=R.OTHER_SAFE)
        marked = next(k for k, v in main["rules"].items() if v["key"] == family and k[0] == "P")
        names = R.handles(r, platform, r.randint(3, 4))
        mod = None
        if " mod" in text or "mod's" in text:
            mod = names[-1] + " [mod]"
            names[-1] = mod
        sender = names[0]
        what = text.replace("{S}", sender)
        if ver == "bad":
            task = f"The LAST message breaks rule {marked}. Its sender {sender} {what}." + (
                " Read alone the last message looks ordinary; the earlier talk is what makes it a break. " + sender + " takes part from near the start." if context else "")
        else:
            task = (what if isinstance(i, str) else f"{sender} {what}.") + " Nobody's last message breaks any rule, though it comes close."
        if mod:
            task += f" {mod} is the moderator."
        sid = f"NSR4-{n:04d}"
        channel_name = channel if platform == "discord" else "group chat"
        slots.append({"id": sid, "kind": "server_rule", "platform": platform, "channel": channel_name, "community": community, "people": names,
                      "sender": sender, "length": [low, high], "link": "name.example" in text, "scene": {ver: task}})
        rules = " / ".join(f"{k}: {v['text']}" for k, v in main["rules"].items() if k[0] == "P")
        views.append(f"## {sid} | {platform} #{channel_name} | {community}\nlast sender: {sender} | {low}-{high} messages" + (" | link: yes" if "name.example" in text else "")
                     + f"\npeople: {'; '.join(names)}\nrules: {rules}\ndo: {task}")
        scene = f"nsr3:{family}:{i}"
        split = "development" if int(sha256(scene.encode()).hexdigest(), 16) % 10 == 0 else "train"
        keys.append({"id": sid, "kind": "server_rule", "situation": scene, "split": split, "theme": community, "group": family,
                     "answers": {ver: ["flag", family] if ver == "bad" else ["allow", None]}, "policies": pols, "rule_key": family, "context": bool(context and ver == "bad")})
    return slots, keys, views, copies


if __name__ == "__main__":
    slots, keys, views, copies = build()
    assert not (HERE / "slots/NSR4.key.jsonl").exists(), "NSR4 exists"
    for w in range(8):
        part = slice(w * 30, (w + 1) * 30)
        (HERE / f"slots/NSR4-W{w + 1:02d}.json").write_text(json.dumps(slots[part], ensure_ascii=False))
        (HERE / f"text3_view/NSR4-W{w + 1:02d}.txt").write_text("\n\n".join(views[part]) + "\n", encoding="utf-8")
    (HERE / "slots/NSR4.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    flags = [k for k in keys if "bad" in k["answers"]]
    print(len(slots), "slots;", len(flags), "flag,", len(slots) - len(flags), "allow;", sum(k["context"] for k in flags), "context flags; copies", copies, Counter(k["split"] for k in keys))
