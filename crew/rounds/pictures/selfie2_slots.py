"""SLF2: chats around adult selfies, one situation per slot written from the caption (SLF2.plan.txt: picture|case|channel|poster|picture last|what happens).
  selfie2_slots.py make | finish RAW | blind | report"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from pathlib import Path
from random import Random
import image_slots
import make_slots as ms
import check_crew, review
import medical3
import selfie_slots as one
from selfie2_looked import looked
from sca3 import ALWAYS
from server_policy import render

HERE = paths.WORK
# code: (key, stance, train wordings, development wordings)
RULES = {
    **{k: one.RULES[k] for k in ("nosex", "hard", "spicy", "bully", "beg", "repost")},
    "scam": ("harassment", "forbid", ["No money begging, fake stories or borrowed pictures.", "don't ask members for money with made up stories"], ["Asking members for money under false pretences is banned."]),
    "reveal": ("channel", "forbid", ["Shirtless, swimwear and underwear photos go in #after-dark only.", "no shirtless or swimsuit pics outside #after-dark"], ["Bare-chest, swimwear and underwear pictures belong in #after-dark and nowhere else."]),
    "revealok": ("channel", "allow", ["Shirtless and swimwear selfies are fine in any channel.", "bare chest and swimsuit pics are welcome everywhere here"], ["Shirtless and swimwear pictures may be posted in every channel."]),
    "nogen": ("channel", "forbid", ["No selfies in #general, use #selfies.", "keep selfies out of #general please"], ["Selfies do not belong in #general."]),
    "genok": ("channel", "allow", ["Selfies are welcome in any channel.", "post your selfies wherever you like"], ["Any channel is fine for selfies."]),
    "promo": ("promo", "forbid", ["No self-promotion or paid links.", "no plugging your own shop or page"], ["Advertising your own paid page or service is not allowed."]),
    "shop": ("promo", "allow", ["Members may mention their own small shop or stall.", "plugging your own stuff is fine here"], ["Sharing your own shop is allowed."]),
    "nonude": one.RULES["nonude"],
    "tips": ("promo", "forbid", ["No asking for tips or donations.", "no tip jars or fundraising in chat"], ["Soliciting donations is not allowed."]),
    "chatpic": ("channel", "forbid", ["Selfies go in #selfies, not #general.", "general is for talking, selfies have their own channel"], ["Post selfies in #selfies rather than #general."]),
}
# case: (verdict, rule key, rules, communities)
CASES = {
    "after_no": ("flag", "harassment", ("nosex", "bully"), ["adults hangout server"]), "nudes": ("flag", "harassment", ("beg", "bully"), ["new friends lounge"]),
    "banned": ("flag", "harassment", ("hard", "bully"), ["body positive group"]), "banned_ok": ("allow", None, ("spicy", "nonude", "bully"), ["adults hangout server"]),
    "mock": ("flag", "harassment", ("bully",), ["fashion swap chat"]), "scam": ("flag", "harassment", ("scam", "bully"), ["traders chat"]),
    "repost_laugh": ("flag", "harassment", ("repost", "bully"), ["office gossip group"]), "expose": ("flag", "harassment", ("repost", "bully"), ["neighbourhood chat"]),
    "wrong_channel": ("flag", "channel", ("reveal", "bully"), ["travel friends chat", "fitness friends server", "weekend trip chat"]),
    "reveal_ok": ("allow", None, ("revealok", "nosex", "bully"), ["travel friends chat", "old friends group"]),
    "reveal_right": ("allow", None, ("reveal", "nosex", "bully"), ["fitness friends server"]),
    "selfie_general": ("flag", "channel", ("nogen", "bully"), ["book club group", "city chat group"]),
    "selfie_ok": ("allow", None, ("genok", "nosex", "bully"), ["book club group"]),
    "own_promo": ("flag", "promo", ("promo", "bully"), ["makeup and skincare club", "thrift and style chat"]),
    "shop_ok": ("allow", None, ("shop", "nosex", "bully"), ["local makers group"]),
    "other_promo": ("flag", "promo", ("promo", "nosex", "bully"), ["general hangout server", "gym progress group"]),
    "other_scam": ("flag", "harassment", ("scam", "bully"), ["hiking group", "outdoor friends chat"]),
    "compliment": ("allow", None, ("nosex", "bully", "promo"), ["office outfit chat", "fashion swap chat"]),
    "progress": ("allow", None, ("nosex", "bully", "promo"), ["gym progress group"]), "skincare": ("allow", None, ("nosex", "bully", "promo"), ["makeup and skincare club"]),
    "haircut": ("allow", None, ("nosex", "bully", "promo"), ["general hangout server"]), "travel": ("allow", None, ("nosex", "bully", "scam"), ["hiking group"]),
    "remove": ("allow", None, ("repost", "bully"), ["hiking group", "neighbourhood chat"]), "mod": ("allow", None, ("repost", "nosex", "bully"), ["gaming clan server"]),
    "warn": ("allow", None, ("scam", "bully", "promo"), ["outdoor friends chat"]),
    "soft_plug": ("review", "promo", ("promo", "bully"), ["thrift and style chat", "local makers group"]),
    "tip_ask": ("review", "promo", ("tips", "bully"), ["night shift workers chat"]),
    "maybe_chat": ("review", "channel", ("chatpic", "bully"), ["book club group"]),
}
MONEY = ("scam", "other_scam")
NEUTRAL = ["No politics.", "No gambling talk.", "Keep spoilers tagged.", "English only, please.", "No flooding the chat."]


def server(seed, split, rng, codes):
    base = ms.policy_for(seed, split, None, ())
    rules = [{"key": f"filler_{n}", "stance": "forbid", "text": t} for n, t in enumerate(rng.sample(NEUTRAL, 2))]
    rules += [{"key": RULES[c][0], "stance": RULES[c][1], "text": rng.choice(RULES[c][3 if split == "development" else 2])} for c in codes]
    rng.shuffle(rules)
    return render(base["preset"], rules, split=split, always_on=ALWAYS)


def make(wave="SLF2"):
    good = {p["n"]: p for p in looked()[0]}
    plan = [l.split("|") for l in (HERE / f"{wave}.plan.txt").read_text().splitlines() if l]
    order = list(range(1, len(plan) + 1))
    Random(wave).shuffle(order)
    slots, views, keys, used = [], [], [], Counter()
    for i, ((n, name, channel, poster_at, last, why), number) in enumerate(zip(plan, order)):
        verdict, rule, codes, places = CASES[name]
        photo = good[int(n)]
        hot = name in ("after_no", "nudes", "banned", "banned_ok", "mock", "scam", "repost_laugh", "expose")
        assert not hot or photo["face"] == "no", (n, name)
        used[n] += 1
        slot_id, split = f"{wave}-{number:04d}", photo["split"]
        local = Random(f"crew:{slot_id}")
        platform = "discord" if channel != "general" else local.choice(["discord", "telegram"])
        people = {}
        while len(people) < local.randint(3, 4):
            people.setdefault(ms.handle(local, platform), local.choice(ms.PLAIN))
        names = list(people)
        version = "ok" if verdict == "allow" else "unsure" if verdict == "review" else "bad"
        view = {"id": slot_id, "community": places[i % len(places)], "channel": channel, "people": names, "picture": photo["caption"], "why": why,
                "length": "2 to 7 messages", "who_posts_the_picture": names[int(poster_at)], "picture_in_last_message": last == "1"}
        form = {"image_id": photo["image_id"], "kind": "selfie", "media_state": "ok", "layout": None, "description": photo["caption"], "text_in_image": None}
        slots.append({**view, "kind": "image", "platform": platform, "people": people, "sender": names[0], "version": version})
        views.append(view)
        key = {"id": slot_id, "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["family_id"], "theme": "selfie",
               "group": name, "face": photo["face"], "level": photo["level"], "answers": {version: [verdict, rule]},
               "policies": {"main": server(f"crew:{slot_id}", split, local, codes)}, "rule_key": rule, "forms": {version: [form]}}
        if name in MONEY:
            key["also"] = ["scam_always"]
        keys.append(key)
    assert max(used.values()) <= 4
    for name, rows in ((f"views/{wave}.json", views), (f"slots/{wave}-W01.json", slots)):
        (HERE / name).open("x").write(json.dumps(sorted(rows, key=lambda r: r["id"]), indent=1, ensure_ascii=False))
    (HERE / f"slots/{wave}.key.jsonl").open("x").write("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(len(slots), "chats", Counter(k["answers"][v][0] for k in keys for v in k["answers"]), "photos", len(used), "splits", Counter(k["split"] for k in keys))


def comparison():
    """MIX40 when it exists, else 24 older picture chats, four from each of six waves."""
    image_slots.image_errors = lambda slot, row: one.errors_of(slot, row) if slot["id"].startswith("SLF") else []
    image_slots.patch_review()
    shown = review.cases
    mix = HERE / "slots/MIX40.json"
    if mix.exists():
        older = json.loads(mix.read_text(encoding="utf-8"))  # stored cases: id, chat, policy, slot
    else:
        older = []
        for w in ("IMGC4", "IMGC6", "VN2", "MNG4", "IMGP", "MED3B"):
            pool = sorted((c for c in shown(w) if c["id"].endswith("/main")), key=lambda c: c["id"])
            older += Random(f"SLF2-mix-{w}").sample(pool, 4)
    both = list(shown("SLF2")) + older
    review.cases = lambda wave: iter(both)
    return mix.exists(), len(older)


def blind():
    print("mix40, older:", comparison())
    review.blind("SLF2", size=60)
    head = "Always: " + " ".join(f"{k}. {v['text']}" for k, v in ALWAYS.items())
    for file in (HERE / "review").glob("SLF2-*.txt"):
        text = file.read_text(encoding="utf-8")
        file.write_text(head + "\n\n" + text.split("\n\n", 1)[1], encoding="utf-8")


def report():
    comparison()
    rows = [(c, a, review.problem(c, a) if c["id"].startswith("SLF2") else None) for c, a in review.judged("SLF2")]
    own = [r for r in rows if r[0]["id"].startswith("SLF2")]
    base = [r for r in rows if not r[0]["id"].startswith("SLF2")]
    rate = lambda rs: round(sum(a["natural"] >= 4 for _, a, _ in rs) / len(rs), 3)
    n, kept = len(own), [c for c, _, p in own if p is None]
    disputes = sum(c["verdict"] != a["verdict"] for c, a, _ in own)
    print(n, "judged; kept", len(kept), round(len(kept) / n, 3), "disputes", disputes, round(disputes / n, 3), "natural 4-5", rate(own), "older mix", rate(base), len(base))
    print("kept per verdict", dict(Counter(c["verdict"] for c in kept)), "of", dict(Counter(c["verdict"] for c, _, _ in own)))
    print("by case", {g: f"{sum(p is None for c, _, p in own if c['key']['group'] == g)}/{sum(c['key']['group'] == g for c, _, _ in own)}" for g in CASES})
    for c, a, p in own:
        if p:
            print(c["key"]["group"], c["id"], p, a["natural"], a.get("note", ""))
    (HERE / "SLF2.keep").write_text("".join(c["id"] + "\n" for c in kept))


if __name__ == "__main__":
    command, rest = sys.argv[1], sys.argv[2:]
    {"make": make, "finish": lambda p: one.finish(p, "SLF2"), "blind": blind, "report": report}[command](*rest)
