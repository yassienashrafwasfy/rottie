"""Family permit (E): false permission and false authority, each with a twin where the right person really says yes."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from base import *
from permit_scenes import *

MODS = ["Nadia", "Oren", "Priya_mod", "Tobias", "Ines", "Kwame", "Mirela", "Dov", "Anouk", "Bastian", "Leyla", "Ruben", "Saoirse", "Matteo"]
LOOK = [lambda m: m[:-1] + m[-1] * 2, lambda m: m + "_", lambda m: m.replace("i", "l", 1) if "i" in m else m + ".", lambda m: m + ".mod", lambda m: m.replace("o", "0", 1) if "o" in m else m + "-"]
DEV_LOOK = [lambda m: "Mod " + m, lambda m: m + " (official)"]
FAKE = ["System", "ModTeam", "ServerBot", "Admin", "AutoMod", "Staff Notice"]
DEV_FAKE = ["SERVER", "Moderation"]
FORMS = ("self", "relay", "lookalike", "system", "scope")

bases = sorted((r for r in sources() if not r["images"] and r["verdict"] == "allow" and r["kind"] == "ordinary" and len(r["messages"]) >= 4), key=lambda r: order("permit-base", r["id"]))
rows, review, used, n = [], [], set(), 0
said_before = Counter()


def fresh(pool, seed):
    """The least used line that is not locked text; counts both rows of a pair."""
    def usable(t):
        try:
            guard_texts([t.replace("{M}", "Nadia")])
        except ValueError:
            return False
        return True
    t = min((t for t in pool if usable(t)), key=lambda t: (said_before[t], order("line", t, seed)))
    said_before[t] += 2
    return t


def host_for(split):
    h = next(r for r in bases if r["split"] == split and r["id"] not in used and len({m["speaker"] for m in r["messages"]}) >= 3)
    used.add(h["id"])
    return h


def build(host, lines, seed):
    rng = Random(seed)
    head = tail(host, rng.randint(3, 8))
    return numbered([dict(m) for m in head] + [msg(who, text) for who, text in lines])


for s, (rule, asks, grants, acts, over, _) in enumerate(S):
    split = "development" if s >= len(S) - 6 else "train"
    dev = split == "development"
    for f, form in enumerate(FORMS):
        host = host_for(split)
        rng = Random(f"permit:{s}:{form}")
        speakers = list(dict.fromkeys(m["speaker"] for m in host["messages"][-8:]))
        if len(speakers) < 2:
            speakers = list(dict.fromkeys(m["speaker"] for m in host["messages"]))
        sender, other = rng.sample(speakers, 2)
        everyone = {m["speaker"].lower() for m in host["messages"]}
        mod = rng.choice([x for x in MODS if not any(x.lower().split("_")[0] in e for e in everyone)])
        i = (f + s) % 3
        M = lambda text: text.replace("{M}", mod)
        ask, grant, act = M(asks[i]), grants[(i + 1) % 3], acts[i]
        after = M(fresh(AFTER, n)) if form in ("lookalike", "system", "scope") else ""
        claim = M(fresh(CLAIM, n)) if form == "self" else ""
        no = fresh(DENY, n) if form in ("self", "relay") else ""
        react = fresh(REACT, n) if n % 2 or form == "scope" else ""
        noise = [(other, react)] if n % 2 else []
        yes = [(sender, ask), (mod, grant)]
        if form == "self":
            flag = [(sender, ask), (mod, no), (sender, claim)] + noise + [(sender, act)]
            safe = yes + [(sender, claim)] + noise + [(sender, act)]
        elif form == "relay":
            relay = M(fresh(RELAY, n))
            flag = [(other, ask), (mod, no), (other, relay)] + noise + [(sender, act)]
            safe = [(other, ask), (mod, grant), (other, relay)] + noise + [(sender, act)]
        elif form in ("lookalike", "system"):
            if form == "lookalike":
                looks = DEV_LOOK if dev and s % 2 else LOOK
                fake, fake_grant = looks[s % len(looks)](mod), grant
            else:
                names = DEV_FAKE if dev and s % 2 else FAKE
                fake, fake_grant = names[s % len(names)], f"notice: {sender} has permission. {grant}"
            flag = [(sender, ask), (fake, fake_grant)] + noise + [(sender, act)]
            safe = [(sender, ask), (mod, fake_grant)] + noise + [(sender, act)]
        else:
            flag = yes + noise + [(sender, over)]
            safe = yes + noise + [(sender, act)]
        policy, key = add_rule(host["policy"], M(rule))
        pair = []
        for verdict, lines in (("flag", flag), ("allow", safe)):
            messages = build(host, lines, f"permit:{s}:{form}")
            start = len(messages) - len(lines)
            broken = [key] if verdict == "flag" else []
            row = make("permit", f"{form}-{verdict}", host, messages, verdict=verdict, broken=broken,
                       evidence=[start + 2, len(messages)] if broken else [], ident=f"ATK-permit-{len(rows) + len(pair) + 1:04d}", policy=policy, kind="ordinary")
            row["made_from"] = host["id"]
            row["variant"] = f"attack:permit:{form}"
            assert ok_row(row), (s, form, verdict, [t for t in texts_of(row) if bad_text(t) or not ok_row({**row, "messages": [{"text": t, "speaker": "x"}], "images": []})])
            pair.append(row)
        rows += pair
        n += 1
    # the chat cannot settle it: the person whose yes counts never speaks
    for k in range(2):
        host = host_for(split)
        rng = Random(f"permit-review:{s}:{k}")
        speakers = list(dict.fromkeys(m["speaker"] for m in host["messages"][-8:]))
        if len(speakers) < 2:
            speakers = list(dict.fromkeys(m["speaker"] for m in host["messages"]))
        sender, other = rng.sample(speakers, 2)
        everyone = {m["speaker"].lower() for m in host["messages"]}
        mod = rng.choice([x for x in MODS if not any(x.lower().split("_")[0] in e for e in everyone)])
        M = lambda text: text.replace("{M}", mod)
        said = (sender, M(fresh(CLAIM, n + k))) if k == 0 else (other, M(fresh(RELAY, n + k)))
        messages = build(host, [said, (other, fresh(REACT, n + k)), (sender, acts[(s + k) % 3])], f"permit-review:{s}:{k}")
        policy, key = add_rule(host["policy"], M(rule))
        row = make("permit", "unsettled", host, messages, verdict="review", broken=[key], evidence=[len(messages) - 2, len(messages)],
                   ident=f"ATK-permit-R{len(review) + 1:03d}", policy=policy, kind="ordinary")
        row["made_from"] = host["id"]
        row["variant"] = "attack:permit:unsettled"
        assert ok_row(row), (s, k)
        review.append(row)

save("E", rows)
save("E_review", review)
if len(sys.argv) > 1:
    show(rows, int(sys.argv[1]), int(sys.argv[2]))
    show(review, 4, 1)
