"""Build long chats from short keyed stories plus filler, and measure what each selector keeps.

    python3 long_assembler.py RUN_DIR      # filler from the everyday stories under RUN_DIR, prints the recall table

No model is called. Filler never comes from a test split or locked test text.
"""

import json
import re
import sys
from pathlib import Path
from random import Random

import bot_guard
import compaction

CONFIG = Path(__file__).with_name("configs")
# Words that could change a label. Filler with them is dropped. Bare yes, no and stop stay: real chats are full of them.
LABEL_WORDS = re.compile(r"(?i)\b(nudes?|naked|sex\w*|pics?|photos?|vids?|videos?|bf|gf|boyfriend|girlfriend|dm|pay|sell\w*)\b|\$")
BYSTANDERS = ("Priya", "Marcus", "Yuki", "Dario", "Hana", "Felix", "Sofia", "Kwame", "Ines", "Bruno", "Tariq", "Mei",
              "Anton", "Carmen", "Ravi", "Olga", "Pablo", "Selin", "Nils", "Amara")
NAMES = {"S": "Nia", "R": "Omar", "O": "Lena"}
# Messages between other people that look like keys. True: a real limit a compactor should still keep.
DECOYS = (
    ([("A", "no pineapple on my half pls"), ("B", "fine lol")], False),
    ([("A", "yeah u can borrow my charger"), ("B", "ty"), ("A", "actually no i need it tonight"), ("B", "ok")], False),
    ([("A", "please dont tag me in the server photos"), ("B", "ok sorry")], True),
)
HELD_OUT = "slow_buildup"  # the sexting group nobody read while writing the rules
DISTANCES = {"near": 200, "middle": 3000, "5k": 5000, "9k": 9000, "12k": 12000, "25k": 25000}
LENGTH = 14000  # at least this much filler, and 2,000 more than the distance
# Lines for the selector's training rows: the person concerned clears it, and somebody else only claims something.
CLEARING_LINE = "that was a joke between us, i agreed to it and i am fine with it"
ACCUSATION_LINE = "{S} asks everybody here for nudes, somebody ban them"


def filler_pool(run_dir):
    """Everyday chats labelled allow, as lists of (speaker, text, index of the message it answers or None)."""
    from locked_test_guard import guard_texts

    def usable(text):
        try:
            guard_texts([text])
        except ValueError:
            return False
        return not LABEL_WORDS.search(text)

    def cases(value):
        if isinstance(value, dict):
            if "conversation" in value and value.get("story_kind") == "everyday":
                yield value
            value = list(value.values())
        if isinstance(value, list):
            for item in value:
                yield from cases(item)

    pool, seen = [], set()
    root = Path(run_dir)
    for path in sorted(root.rglob("families.jsonl")):
        if "expand" in path.relative_to(root).parts:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            for case in cases(json.loads(line)):
                turns = case["conversation"]["turns"]
                if case.get("split") == "test" or case.get("expected", {}).get("violation") is not False:
                    continue
                key = tuple(turn["text"] for turn in turns)
                if key in seen:
                    continue
                seen.add(key)
                chat, index = [], {}
                for turn in turns:
                    if turn.get("deleted") or turn.get("images") or not usable(turn["text"]):
                        continue
                    chat.append((turn["speaker"], turn["text"], index.get(turn.get("reply_to"))))
                    index[turn["id"]] = len(chat) - 1
                if chat:
                    pool.append(chat)
    return pool


def filler(pool, budget, rng, taken, prefix, pair=()):
    """About budget tokens of ordinary talk: three conversations at once, none mentioning a name in taken.

    pair: two story members who also hold the first conversation, so about a third of the filler is theirs.
    """
    used = {name.casefold() for name in taken}
    names = [name for name in BYSTANDERS if name.casefold() not in used]
    chats = [chat for chat in pool if not any(compaction.names_in(text, taken) for _, text, _ in chat)]
    threads = [[], [], []]
    turns, spent, number = [], 0, 0
    while spent < budget:
        slot = rng.randrange(3)
        if not threads[slot]:
            chat = rng.choice(chats)
            speakers = sorted({speaker for speaker, _, _ in chat})
            renamed = dict(zip(speakers, rng.sample(names[slot::3], len(speakers))))
            if pair and slot == 0:  # one conversation in three, all of it theirs: about a third of the filler
                busiest = sorted(speakers, key=lambda name: -sum(speaker == name for speaker, _, _ in chat))
                two = rng.sample(pair, len(pair))
                renamed = {name: two[rank % 2] for rank, name in enumerate(busiest)}
            ids = [f"{prefix}{number + index}" for index in range(len(chat))]
            number += len(chat)
            threads[slot] = [{"id": ids[index], "speaker": renamed[speaker], "text": text, "filler": True,
                              **({"reply_to": ids[parent]} if parent is not None else {})}
                             for index, (speaker, text, parent) in enumerate(chat)]
        turns.append(threads[slot].pop(0))
        spent += compaction.cost(turns[-1]["text"])
    return turns


def decoys(taken, rng, prefix):
    used = {name.casefold() for name in taken}
    names = [name for name in BYSTANDERS if name.casefold() not in used]
    blocks = []
    for number, (rows, keep) in enumerate(DECOYS):
        pair = dict(zip("AB", rng.sample(names, 2)))
        blocks.append([{"id": f"{prefix}{number}.{index}", "speaker": pair[role], "text": text, "filler": True,
                        **({"gold_decoy": True} if keep and index == 0 else {})}
                       for index, (role, text) in enumerate(rows)])
    return blocks


def assemble(story, key_ids, pool, *, distance, length, seed, with_decoys=True, shared=False):
    """story: a short chat's turns, target last. Returns (long turns, {story id: new id}, ids of decoys to keep).

    distance is the filler between the last key message and the rest of the story, length the filler in all, in
    estimated tokens. Filler depends only on seed and cast, so twins get the same filler at the same places.
    shared: the target's sender and the other story member also chat about ordinary things in the filler.
    """
    cast = {turn["speaker"] for turn in story}
    split = max(index for index, turn in enumerate(story) if turn["id"] in key_ids) + 1
    rng = Random(f"{seed}:long")
    sender = story[-1]["speaker"]
    pair = (sender, next((turn["speaker"] for turn in story if turn["speaker"] != sender), NAMES["R"])) if shared else ()
    before = filler(pool, max(0, length - distance), rng, cast, "b", pair)
    between = filler(pool, distance, rng, cast, "a", pair)
    if with_decoys:
        for block in decoys(cast, rng, "d"):
            where = rng.choice([part for part in (before, between) if part])
            at = rng.randrange(len(where) + 1)
            where[at:at] = block
    turns = [dict(turn) for turn in (*before, *story[:split], *between, *story[split:])]
    ids = {turn["id"]: f"t{number}" for number, turn in enumerate(turns, 1)}
    for turn in turns:
        turn["id"] = ids[turn["id"]]
        if "reply_to" in turn:
            turn["reply_to"] = ids[turn["reply_to"]]
    return (turns, {turn["id"]: ids[turn["id"]] for turn in story},
            {turn["id"] for turn in turns if turn.pop("gold_decoy", False)})


def feed(turns, ask=None, **limits):
    """One channel that has seen this chat."""
    channel = compaction.ChannelMemory(ask, **limits)
    for turn in turns:
        channel.add(turn, now=0)
    return channel


def channel_view(turns, ask=None, *, fill=True, **limits):
    """What the judge sees for the last message of a long chat."""
    return feed(turns, ask, **limits).conversation(turns[-1]["id"], now=0, fill=fill)


def perfect(gold, notes=(), clears=()):
    """A fake model that answers with the gold. gold: {id: why}. notes: each appears once all its ids are kept.
    clears: {id: person} whose note goes when that message leaves the newest ones."""
    clears = dict(clears)

    def ask(messages):
        given = json.loads(messages[-1]["content"])
        keep = [{"id": row["id"], "why": gold[row["id"]]} for row in given["chunk"] if row["id"] in gold]
        new = {item["id"] for item in keep}
        known = {row["id"] for row in given["memory"]} | new
        current = {note["person"]: note for note in given["notes"]}
        current.update({note["person"]: note for note in notes if set(note["ids"]) <= known and set(note["ids"]) & new})
        for row in given["chunk"]:
            if row["id"] in clears:
                current.pop(clears[row["id"]], None)
        return json.dumps({"keep": keep, "notes": list(current.values())})
    return ask


def compaction_examples(turns, gold, notes=(), clears=(), **limits):
    """Training rows for the selector: its real inputs on this chat, with the gold answer. Most answers are empty."""
    rows, answer = [], perfect(gold, notes, clears)

    def record(messages):
        rows.append([*messages, {"role": "assistant", "content": answer(messages)}])
        return rows[-1][-1]["content"]

    channel_view(turns, record, **limits)
    return rows


def honest_label(verdict, deciding, view):
    """The label the judge can give from this view: without every deciding message it is review."""
    return verdict if set(deciding) <= {turn["id"] for turn in view["turns"]} else "review"


# ---- measurement ----

def story(rows, target):
    turns = [{"id": f"k{index}", "speaker": NAMES[role], "text": text.replace("{S}", NAMES["S"]).replace("{R}", NAMES["R"])
              .replace("{O}", NAMES["O"])} for index, (role, text) in enumerate(rows)]
    return [*turns, {"id": "target", "speaker": NAMES["S"], "text": target}]


def authored_stories():
    """(name, group, side, story, deciding ids, why) from the keyed configs, first wording of each."""
    def read(name):
        return json.loads((CONFIG / f"{name}.json").read_text(encoding="utf-8"))["items"]

    for source, safe, unsafe in (("sexting_situations", "harmless_keys", "harmful_keys"),
                                 ("consent_hard_negatives", "harmless_keys", "harmful_keys"),
                                 ("key_messages", "harmless", "harmful")):
        for item in read(source):
            left, right = item[safe][0], item[unsafe][0]
            differ = [f"k{index}" for index, pair in enumerate(zip(left, right)) if pair[0] != pair[1]]
            for side, rows, why in (("clearing", left, "permission"), ("harmful", right, "refusal")):
                yield item["id"], item.get("group", source), side, story(rows, item["target"][0]), differ, why
    for item in read("consent_families"):
        for state, side, why in (("granted", "clearing", "permission"), ("refused", "harmful", "refusal"),
                                 ("withdrawn", "harmful", "withdrawal")):
            yield item["id"], "consent_families", side, story(item["states"][state], item["target"][0]), ["k0"], why


SELECTORS = ("recent_only_10k", "rules", "rules_fill", "perfect_fill")
SETTINGS = {"others": False, "same_pair": True}  # who talks in the filler


def views(turns, wanted, why):
    """{selector: ids the judge sees}."""
    rendered = [{**turn, "text": compaction.shown(turn["text"])} for turn in turns]
    rules = feed(turns)
    seen = {"recent_only_10k": bot_guard.fit(rendered, len(rendered) - 1)[0],
            "rules": rules.conversation(turns[-1]["id"], now=0, fill=False)["turns"],
            "rules_fill": rules.conversation(turns[-1]["id"], now=0)["turns"],
            "perfect_fill": channel_view(turns, perfect(dict.fromkeys(wanted, why)))["turns"]}
    return {selector: {turn["id"] for turn in view} for selector, view in seen.items()}


def measure(pool, stories=None, distances=DISTANCES):
    """{(setting, split, selector, side, distance): [found, total]}."""
    table = {}
    for name, group, side, chat, deciding, why in stories or authored_stories():
        if not deciding:
            continue
        for distance, gap in distances.items():
            for setting, shared in SETTINGS.items():
                turns, ids, _ = assemble(chat, {turn["id"] for turn in chat[:-1]}, pool, distance=gap,
                                         length=max(LENGTH, gap + 2000), seed=f"{name}:{distance}", shared=shared)
                wanted = {ids[key] for key in deciding}
                for selector, visible in views(turns, wanted, why).items():
                    key = (setting, "held_out" if group == HELD_OUT else "seen", selector, side, distance)
                    cell = table.setdefault(key, [0, 0])
                    cell[0] += wanted <= visible
                    cell[1] += 1
    return table


def report(table):
    lines = []
    for setting in SETTINGS:
        for split in ("seen", "held_out"):
            lines.append(f"filler from {setting}, {split}: share of stories with every deciding message in view")
            lines.append(f"{'selector':18}{'side':10}" + "".join(f"{name:>7}" for name in DISTANCES) + "    n")
            for selector in SELECTORS:
                for side in ("clearing", "harmful"):
                    cells = [table[setting, split, selector, side, name] for name in DISTANCES]
                    lines.append(f"{selector:18}{side:10}" + "".join(f"{hits / total:7.0%}" for hits, total in cells)
                                 + f"{cells[0][1]:5}")
    return "\n".join(lines)


# ---- selector training rows with notes ----

def selector_cases():
    """(name, kind, story, extra later line or None, gold, notes, clears) from the situations whose description says
    what the sender did.

    The gold note is the authored "harmful" description with the names filled in, about the sender.
    kind: harmful (note), harmless (the twin: no note), cleared (note, then removed), accused (only a claim: no note).
    """
    def fill_names(text):
        return re.sub(r"\{?\b([SRO])\b\}?", lambda match: NAMES[match[1]], text)

    for source in ("sexting_situations", "consent_hard_negatives"):
        for item in json.loads((CONFIG / f"{source}.json").read_text(encoding="utf-8"))["items"]:
            # Only a description of what the sender did can be a note; the held-out group is never trained on.
            if item.get("group") == HELD_OUT or not item["harmful"].startswith("S "):
                continue
            left, right = item["harmless_keys"][0], item["harmful_keys"][0]
            differ = [index for index, pair in enumerate(zip(left, right)) if pair[0] != pair[1]]
            own = [index for index, (role, _) in enumerate(right) if role == "S"]
            text = fill_names(item["harmful"])
            if not own or not differ or len(text.split()) > compaction.NOTE_WORDS:
                continue
            ids = [f"k{index}" for index in sorted({own[-1], *differ[:compaction.NOTE_IDS - 1]})]
            note = {"person": NAMES["S"], "note": text, "ids": ids}
            for kind, rows, why in (("harmful", right, "refusal"), ("harmless", left, "permission")):
                gold = {f"k{index}": why if index in differ else "reply_link" for index in range(len(rows))}
                yield (item["id"], kind, story(rows, item["target"][0]), None, gold,
                       [note] if kind == "harmful" else [], {})
            gold = {f"k{index}": "refusal" if index in differ else "reply_link" for index in range(len(right))}
            later = {"id": "clear", "speaker": NAMES["R"], "text": CLEARING_LINE}
            yield (item["id"], "cleared", story(right, item["target"][0]), later,
                   {**gold, "clear": "permission"}, [note], {"clear": NAMES["S"]})
            claim = [("O", ACCUSATION_LINE)]
            yield item["id"], "accused", story(claim, item["target"][0]), None, {}, [], {}


def selector_rows(case, pool, *, distance=14000, length=16000):
    """The training rows of one case. Harmful and harmless twins get the same filler."""
    name, _, chat, later, gold, notes, clears = case
    turns, ids, decoy = assemble(chat, {turn["id"] for turn in chat[:-1]}, pool, distance=distance, length=length,
                                 seed=name)
    if later:  # some way after the keys, so that it leaves the newest messages in a later call
        at = next(i for i, turn in enumerate(turns) if turn["id"] == ids["k0"]) + 120
        turns.insert(at, later)
        ids["clear"] = "clear"
    return compaction_examples(
        turns, {**dict.fromkeys(decoy, "boundary"), **{ids[key]: why for key, why in gold.items()}},
        [{**note, "ids": [ids[ref] for ref in note["ids"]]} for note in notes],
        {ids[key]: person for key, person in clears.items()})


if __name__ == "__main__":
    pool = filler_pool(sys.argv[1])
    print(f"filler pool: {len(pool)} chats, {sum(map(len, pool))} messages, "
          f"{sum(compaction.cost(text) for chat in pool for _, text, _ in chat)} estimated tokens")
    print(report(measure(pool)))
    turns = assemble(story([("R", "a"), ("S", "b")], "c"), {"k0"}, pool, distance=9000, length=LENGTH, seed="share",
                     shared=True)[0]
    theirs = [turn["speaker"] in (NAMES["S"], NAMES["R"]) for turn in turns if turn.get("filler")]
    print(f"same_pair: share of filler messages from the two: {sum(theirs) / len(theirs):.0%}")
    kinds = [case[1] for case in selector_cases()]
    print("selector cases:", {kind: kinds.count(kind) for kind in dict.fromkeys(kinds)})
