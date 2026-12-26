"""Show a row's server rules in many styles (code only). The A1 to A3 block stays word for word and every rule keeps its P-number.

restyle(row) -> the row with a new policy text; the style comes from the scene id alone, never from the verdict or version.
read_rules(policy) -> {"P1": text, ...} from any style.
"""
import hashlib, re
from random import Random

SPLIT = "\nServer rules\n"
ID = re.compile(r"(?:^|\s)(?:[•\-*▸🔹] ?)?[(\[]?(P\d+)[.):\]]+[ \t]+")

CHANNELS = ["#announcements", "#introductions", "#help-desk", "#off-topic", "#suggestions", "#events", "#media", "#lounge"]
FILLER = [
    "Roles: pick a colour and a notification role in {c}.",
    "Events: movie night is every other Friday, details in {c}.",
    "New here? Say hi in {c} and tell us how you found us.",
    "Links: the server calendar and the playlist are pinned in {c}.",
    "Level roles unlock as you chat.",
    "The monthly art and photo challenge winners are posted in {c}.",
    "Want a new channel? Drop the idea in {c}.",
    "Game night sign-ups open on Mondays in {c}.",
    "Boosters get a custom name colour, thank you for supporting us.",
    "Birthdays are collected by the bot in {c}.",
]


def split_policy(policy):
    head, body = policy.split(SPLIT, 1)
    return head, body


def read_rules(policy):
    """Rules of an original or restyled policy. A rule ends at the next P-number, a blank line or the end of its block."""
    body = policy.split("\n", 4)[4]  # note + A1..A3
    found = list(ID.finditer(body))
    rules = {}
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(body)
        rules[m[1]] = body[m.end():end].split("\n")[0].strip()
    assert len(rules) == len(found), "repeated rule id"
    return rules


def filler(rng, n):
    return [line.format(c=rng.choice(CHANNELS)) for line in rng.sample(FILLER, n)]


def original(r, rng):
    return "Server rules\n" + "\n".join(f"{n}. {t}" for n, t in r)


def numbered(r, rng):
    title, mark = rng.choice(["Rules", "Server rules", "Please follow these"]), rng.choice(["{n}) {t}", "[{n}] {t}", "{n}: {t}"])
    return title + ":\n" + "\n".join(mark.format(n=n, t=t) for n, t in r)


def bullets(r, rng):
    b = rng.choice(["•", "-", "*", "▸"])
    return "Server rules\n" + "\n".join(f"{b} ({n}) {t}" for n, t in r)


def emoji(r, rng):
    title = rng.choice(["📜 SERVER RULES 📜", "✨ House rules ✨", "🛡️ Rules 🛡️", "📌 Read before chatting"])
    groups = chunks(r, rng)
    heads = rng.sample(["🌟", "💬", "📎", "🧭", "🎈"], len(groups))
    names = rng.sample(["The basics", "While you chat", "Also", "Good to know", "Last bits"], len(groups))
    return title + "".join(f"\n\n{e} {h}\n" + "\n".join(f"🔹 {n}. {t}" for n, t in g) for e, h, g in zip(heads, names, groups))


def chunks(r, rng):
    size = max(1, -(-len(r) // rng.randint(2, 3)))
    return [r[i:i + size] for i in range(0, len(r), size)]


def inline(n, t):
    return f"({n}) {t}" + ("" if t[-1] in ".!?" else ".")


def prose(r, rng):
    start = rng.choice(["Here is how things work around here.", "We keep this short so please actually read it.",
                        "Everyone who joins agrees to the following.", "A few things the mods ask of you."])
    end = rng.choice(["Thanks for reading.", "Mods have the final word.", "Enjoy your stay.", "That's it, have fun."])
    return "Server rules\n" + " ".join([start, *(inline(n, t) for n, t in r)]) + "\n" + end


def welcome(r, rng):
    hello = rng.choice(["Welcome in! Glad you found us.", "hey and welcome 👋", "Welcome to the server, make yourself at home."])
    cut = rng.randint(1, len(r))
    mid = rng.choice(["Oh and a couple more:", "Also please remember:", "while you're at it:"])
    parts = [hello, filler(rng, 1)[0], "Our rules: " + " ".join(inline(n, t) for n, t in r[:cut])]
    if r[cut:]:
        parts.append(mid + " " + " ".join(inline(n, t) for n, t in r[cut:]))
    return "\n".join(parts + [filler(rng, 1)[0]])


def capitals(r, rng):
    return "SERVER RULES\n" + "\n".join(f"{n}. {t.upper()}" for n, t in r)


def sections(r, rng):
    groups = chunks(r, rng)
    names = rng.sample(["GENERAL", "CHAT", "EVERYDAY", "OTHER", "PLEASE NOTE"], len(groups))
    return "Server rules" + "".join(f"\n== {h} ==\n" + "\n".join(f"{n}. {t}" for n, t in g) for h, g in zip(names, groups))


def busy(r, rng):
    lines = filler(rng, rng.randint(3, 6))
    cut = rng.randint(1, len(lines) - 1)
    return "\n".join(["SERVER INFO", *lines[:cut], "", "Server rules", *(f"{n}. {t}" for n, t in r), "", *lines[cut:]])


STYLES = {f.__name__: f for f in (original, numbered, bullets, emoji, prose, welcome, capitals, sections, busy)}


def style_of(scene_id):
    return list(STYLES)[int(hashlib.sha1(f"style:{scene_id}".encode(), usedforsecurity=False).hexdigest(), 16) % len(STYLES)]


def render(policy, style, seed):
    head, body = split_policy(policy)
    rules = list(read_rules(policy).items())
    return head + "\n" + STYLES[style](rules, Random(f"{seed}:{style}"))


def restyle(row, style=None):
    style = style or style_of(row["scene_id"])
    return {**row, "policy": render(row["policy"], style, row["scene_id"])}
