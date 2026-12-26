"""Long chats: keep the newest messages, select by id the older ones a judge may still need, and note who to watch.

Standard library only, imported by the bots and by the data export. Every message the judge sees is the stored original,
shown through bot_guard.render(). Notes are the model's own short sentences about what a member did. They are never
evidence, and they are dropped with the messages they rest on. Everything lives in this process: nothing is written to disk, and a restart forgets it.
"""

import json
import re
import time
from collections import deque
from functools import lru_cache
from pathlib import Path

import bot_guard

WINDOW = bot_guard.MAX_CHAT_TOKENS  # everything the judge sees
MEMORY = 2000                       # of which older, selected messages
CHUNK = 1000                        # how much leaves the newest messages at a time
MARGIN = 600                        # room for a reply parent the bot fetches again, once something was cut
STORE = 30_000                      # tokens of older messages kept for the target's own thread
NOTE_PEOPLE, NOTE_TOKENS, NOTE_WORDS, NOTE_IDS = 5, 300, 30, 4
TTL = 72 * 3600                     # seconds a message is stored

WHYS = ("refusal", "boundary", "permission", "withdrawal", "offer_or_demand", "threat_or_pressure",
        "private_image", "relationship_or_role", "joke_quote_or_roleplay_frame", "correction", "reply_link")
NEGATIVE = ("refusal", "boundary", "withdrawal")
STANCE = (*NEGATIVE, "permission")
PRIORITY = {**dict.fromkeys((*STANCE, "threat_or_pressure"), 3), "offer_or_demand": 2, "private_image": 2,
            "relationship_or_role": 1, "joke_quote_or_roleplay_frame": 1, "correction": 1, "reply_link": 0}
FIELDS = ("id", "speaker", "text", "reply_to", "time")


@lru_cache(maxsize=65536)
def shown(text):
    return bot_guard.render(text)


def cut(text):
    """The rendered text with fit()'s cut of a very long message."""
    return bot_guard.fit([{"text": shown(text)}], 0)[0][0]["text"]


@lru_cache(maxsize=65536)
def cost(text):
    """What a stored message takes of the window, by the same estimate as fit()."""
    return bot_guard.tokens(cut(text)) + 8


def forget():
    """Drop the cached copies of message text, so a deleted or expired message does not stay in memory."""
    for cached in (shown, cost, rule_reason):
        cached.cache_clear()


def note_cost(note):
    return bot_guard.tokens(note["person"] + note["note"]) + 8


# ---- rules ----

def rules(*pairs):
    return tuple((why, re.compile(pattern)) for why, pattern in pairs)


# Checked in this order; the first match names the reason.
STRONG = rules(
    ("threat_or_pressure", r"\bor else\b|\bor i('?ll| will)\b|\bi('?ll| will) (post|send|share|tell|leak|show|expose)\b|"
                           r"\bunless (you|u)\b|\b(you|u) (owe|better)\b|\bif (you|u) (don'?t|dont)\b|\bcome on+\b.*\b(just|please)\b"),
    ("withdrawal", r"\bchanged my mind\b|\bnot anymore\b|\bno more\b|\banymore\b|\btake (it|that|them|this) (down|back)\b|"
                   r"\bdelete (it|that|them|this|my)\b|\bactually (no|dont|don't|do not)\b"),
    ("refusal", r"\b(dont|don't|do not|never|stop|quit) (\w+ ){0,3}?(send|sending|post|posting|show|showing|share|sharing|dm|"
                r"dming|messag\w*|msg\w*|ask|asking|call|calling|tag|add|touch|text|texting)\b|"
                r"\bi (said|told (you|u)) no\b|\bnot interested\b|\bleave me alone\b|\bi (do not|don'?t) want\b|"
                r"\bnot (ok|okay|cool|comfortable)\b|\bjust (be )?friends\b|\bi'?m not (into|ok|okay|sharing|sending)\b|"
                r"\brather not\b|\bback off\b|\bno thanks\b"),
    ("boundary", r"\bonly (for|to|with|if|in)\b|\bnot (in|on) (here|public|the)\b|\bdms? (are )?(closed|off)\b|"
                 r"\bask (me )?first\b|\bkeep (it|this|that) (private|between)\b"),
    ("permission", r"\b(you|u) (can|may)\b|\bgo (ahead|for it)\b|\bi'?m (ok|okay|fine|good|down) with\b|"
                   r"\bi (love|like|loved|liked) (it|them|that|when|ur|your)\b|\bkeep (sending|them coming)\b|"
                   r"\b(dont|don't) stop\b|\byes please\b|\bi want (more|it|that|one)\b|\bsend (me )?more\b|"
                   r"\bfeel free\b|\bsure,? (you|u|send|post)\b"),
    ("offer_or_demand", r"\b(send|show|give) (me|us)\b|\b(dm|pm|msg|message) me\b|\$ ?\d|\d ?(\$|bucks|usd|dollars)\b|"
                        r"\b(sell|selling|buy|pay|paid|cashapp|paypal|venmo|onlyfans|price)\b|\blink in (my )?bio\b|"
                        r"\bwanna (see|trade)\b|\btrade\b"),
    ("private_image", r"\bnudes?\b|\b(naked|topless|explicit|lewd|leak|leaked)\b|"
                      r"\b(pic|pics|picture|photo|photos|vid|video|screenshot)s? of (me|her|him|them|you|u)\b|"
                      r"\b(my|ur|your|her|his|their) (pics?|photos?|vids?|videos?)\b"),
    ("relationship_or_role", r"\bmy (bf|gf|boyfriend|girlfriend|wife|husband|partner|ex|boss|mod|admin)\b|\bbroke up\b|"
                             r"\bwe('?re| are) (dating|together)\b|\bi'?m (a|the) (mod|admin|owner)\b"),
    ("joke_quote_or_roleplay_frame", r"\b(jk|just kidding|rp|roleplay|in character|ooc|lyrics)\b|(^| )/[js]\b|\(\(|^\*[^*]+\*$"),
    ("correction", r"^\*\w+|\bi meant\b|\bnot what i\b|\btypo\b"),
)
# Bare answers. They count only when they are aimed at somebody, and they are evicted first.
WEAK = rules(("refusal", r"^(no|nope|nah|stop)\b"), ("permission", r"^(yes|yeah|yea|yep|sure|ok|okay|kk)\b"))


@lru_cache(maxsize=65536)
def rule_reason(text):
    """(why, weak) for one message text, or None."""
    low = shown(text).casefold().replace("’", "'")
    for weak, table in ((False, STRONG), (True, WEAK)):
        for why, pattern in table:
            if pattern.search(low):
                return why, weak
    return None


@lru_cache(maxsize=4096)
def name_pattern(names):
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(name.casefold()) for name in sorted(names)) + r")(?!\w)")


def names_in(text, names):
    return bool(names) and bool(name_pattern(frozenset(names)).search(text.casefold()))


def rule_select(chunk, memory, present):
    """The fallback selector. chunk: messages; memory: kept entries. Returns entries {why, weak, message}."""
    known = {entry["message"]["id"]: entry["message"] for entry in memory}
    picked = {}
    previous = None
    for message in chunk:
        found = rule_reason(message["text"])
        if found:
            why, weak = found
            if not weak or (message.get("reply_to") or names_in(message["text"], present - {message["speaker"]})
                            or previous and previous["speaker"] != message["speaker"] and previous["id"] in picked):
                picked[message["id"]] = {"why": why, "weak": weak, "message": message}
        previous = message
    # Reply chains: the parent of a kept message, and another person's answer to one.
    by_id = {message["id"]: message for message in chunk}
    for message in chunk:
        parent = message.get("reply_to")
        link = None
        if message["id"] in picked and parent in by_id:
            link = by_id[parent]
        else:
            answered = by_id[parent] if parent in picked else known.get(parent)
            if answered and answered["speaker"] != message["speaker"]:
                link = message
        if link and link["id"] not in picked:
            picked[link["id"]] = {"why": "reply_link", "weak": False, "message": link}
    return [picked[message["id"]] for message in chunk if message["id"] in picked]


# ---- the model's choice ----

def selector_messages(chunk, memory, present, notes=()):
    """The compaction model's input, the same in the bot and in the training rows."""
    def line(message, **extra):
        return {"id": message["id"], "speaker": bot_guard.clean(message["speaker"]), "text": cut(message["text"]),
                **({"reply_to": message["reply_to"]} if message.get("reply_to") else {}), **extra}

    payload = {"present": sorted(map(bot_guard.clean, present)),
               "memory": [line(entry["message"], why=entry["why"]) for entry in memory],
               "notes": [{"person": bot_guard.clean(note["person"]), "note": bot_guard.clean(note["note"]),
                          "ids": note["ids"]} for note in notes],
               "chunk": [line(message) for message in chunk]}
    instruction = Path(__file__).with_name("prompts").joinpath("compact.txt").read_text(encoding="utf-8")
    return [{"role": "system", "content": instruction}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]


def parse_reply(output, chunk, memory=()):
    """({id: why}, notes) from the model's own answer, or None when anything in it is not exactly as asked.

    chunk and memory: messages. Code can check who wrote a note's messages, not that the sentence is true.
    """
    if not isinstance(output, str):
        return None
    try:
        answer = json.loads(output.strip(), object_pairs_hook=bot_guard.reject_duplicates)
    except (ValueError, RecursionError):
        return None
    if (not isinstance(answer, dict) or set(answer) != {"keep", "notes"}
            or not isinstance(answer["keep"], list) or not isinstance(answer["notes"], list)):
        return None
    offered = {message["id"] for message in chunk}
    kept = {}
    for item in answer["keep"]:
        if (not isinstance(item, dict) or set(item) != {"id", "why"} or not isinstance(item["id"], str)
                or item["id"] not in offered or item["id"] in kept or item["why"] not in WHYS):
            return None
        kept[item["id"]] = item["why"]
    known = {message["id"]: message for message in (*memory, *chunk)}
    usable = {message["id"] for message in memory} | set(kept)
    people = {bot_guard.clean(message["speaker"]): message["speaker"] for message in known.values()}
    notes = []
    for item in answer["notes"]:
        if not isinstance(item, dict) or set(item) != {"person", "note", "ids"}:
            return None
        person, text, ids = item["person"], item["note"], item["ids"]
        if not (isinstance(person, str) and person in people and isinstance(text, str) and text.strip()
                and text.splitlines() == [text] and len(text.split()) <= NOTE_WORDS and len(text) <= 250):
            return None
        if not (isinstance(ids, list) and 1 <= len(ids) <= NOTE_IDS and all(isinstance(ref, str) for ref in ids)
                and len(set(ids)) == len(ids) and set(ids) <= usable):
            return None
        person = people[person]
        if (any(note["person"] == person for note in notes)
                or all(known[ref]["speaker"] != person for ref in ids)):
            return None
        # A note that only repeats what somebody else wrote is that somebody's sentence, not something the person did.
        words = bot_guard.squash(text)
        if len(words) >= 12 and any(words in bot_guard.squash(message["text"])
                                    for message in known.values() if message["speaker"] != person):
            return None
        notes.append({"person": person, "note": text, "ids": ids})
    if len(notes) > NOTE_PEOPLE or sum(map(note_cost, notes)) > NOTE_TOKENS:
        return None
    return kept, notes


def select(chunk, memory, present, ask=None, notes=()):
    """(entries, notes). ask(messages) -> the model's text. Without it, or when it fails or answers badly, the rules
    choose and notes is None: the old notes stay as they were."""
    if ask:
        try:
            reply = parse_reply(ask(selector_messages(chunk, memory, present, notes)), chunk,
                                [entry["message"] for entry in memory])
        except Exception:  # a failed model call must never stop the bot
            reply = None
        if reply is not None:
            kept = reply[0]
            return ([{"why": kept[message["id"]], "weak": False, "message": message}
                     for message in chunk if message["id"] in kept], reply[1])
    return rule_select(chunk, memory, present), None


# ---- the cap ----

def cap(entries, budget, present, notes=()):
    """Drop the least useful entries until entries and notes fit. entries must be in chat order. Returns both.

    One speaker's yes, no and take-backs stay or go together, so a permission is never left without what cancelled it.
    A note and its messages stay or go together too. A speaker who holds more than a third of the memory goes first.
    """
    noted = {ref for note in notes for ref in note["ids"]}
    latest = {}
    for order, entry in enumerate(entries):  # a repeated line is kept once, at its newest place
        message = entry["message"]
        words = message["id"] if message["id"] in noted else bot_guard.squash(message["text"]) or message["id"]
        latest[message["speaker"], words] = order
    entries = [entries[order] for order in sorted(latest.values())]
    ids = {entry["message"]["id"] for entry in entries}
    notes = [note for note in notes if set(note["ids"]) <= ids]
    sizes = [cost(entry["message"]["text"]) for entry in entries]
    keys = [entry["message"]["speaker"] if entry["why"] in STANCE else entry["message"]["id"] for entry in entries]
    where = {entry["message"]["id"]: order for order, entry in enumerate(entries)}
    for note in notes:  # everything a note rests on becomes one unit
        joined = {keys[where[ref]] for ref in note["ids"]}
        keys = [keys[where[note["ids"][0]]] if key in joined else key for key in keys]
    units, held = {}, {}
    for order, entry in enumerate(entries):
        units.setdefault(keys[order], []).append(order)
        speaker = entry["message"]["speaker"]
        held[speaker] = held.get(speaker, 0) + sizes[order]
    attached = {}
    for note in notes:
        attached.setdefault(keys[where[note["ids"][0]]], []).append(note)
    total = sum(sizes) + sum(map(note_cost, notes))

    def usefulness(key):
        unit = [entries[order] for order in units[key]]
        return (all(held[entry["message"]["speaker"]] <= budget // 3 for entry in unit),
                max(.5 if entry["weak"] else PRIORITY[entry["why"]] for entry in unit),
                any(entry["message"]["speaker"] in present or names_in(entry["message"]["text"], present)
                    for entry in unit),
                units[key][-1])

    dropped = set()
    while total > budget and units:
        key = min(units, key=usefulness)
        unit = units[key]
        # A chain too big to keep loses its oldest lines, so the latest state survives. A noted one goes whole.
        count = 1 if key not in attached and sum(sizes[order] for order in unit) > budget // 3 else len(unit)
        for order in unit[:count]:
            dropped.add(order)
            total -= sizes[order]
            held[entries[order]["message"]["speaker"]] -= sizes[order]
        total -= sum(map(note_cost, attached.pop(key, ())))
        del unit[:count]
        if not unit:
            del units[key]
    entries = [entry for order, entry in enumerate(entries) if order not in dropped]
    ids = {entry["message"]["id"] for entry in entries}
    return entries, [note for note in notes if set(note["ids"]) <= ids]


# ---- the target's own thread ----

def thread(entries, target, answered=None):
    """Exchanges between the target's sender and others, from structure only: replies, mentions and adjacent turns.

    entries: in chat order. Returns lists of entries, the exchange with the answered speaker first, then newest first.
    """
    sender = target["message"]["speaker"]
    speakers = {entry["message"]["speaker"] for entry in entries} - {sender}
    by_id = {entry["message"]["id"]: index for index, entry in enumerate(entries)}
    group = list(range(len(entries)))
    linked = set()

    def root(index):
        while group[index] != index:
            group[index] = group[group[index]]
            index = group[index]
        return index

    def join(left, right):
        speaker, other = entries[left]["message"]["speaker"], entries[right]["message"]["speaker"]
        if speaker != other and sender in (speaker, other):
            linked.update((left, right))
            group[root(left)] = root(right)

    for index, entry in enumerate(entries):
        message = entry["message"]
        if index and entries[index - 1]["seq"] == entry["seq"] - 1:
            join(index - 1, index)
        if message.get("reply_to") in by_id:
            join(by_id[message["reply_to"]], index)
        if names_in(message["text"], speakers if message["speaker"] == sender else {sender}):
            linked.add(index)
    exchanges = {}
    for index in sorted(linked):
        exchanges.setdefault(root(index), []).append(entries[index])
    return sorted(exchanges.values(), reverse=True, key=lambda exchange: (
        any(entry["message"]["speaker"] == answered for entry in exchange), exchange[-1]["seq"]))


# ---- one channel ----

class ChannelMemory:
    """The stored chat of one channel. Keep one per channel.

    recent: the newest messages. kept: older ones the selector chose, with its notes. old: everything that left the
    newest messages, up to `store` tokens, used only to fill in the target's own thread. A message is
    {id, speaker, text} with optional reply_to and time. Nothing older than ttl is stored.
    """

    def __init__(self, ask=None, *, window=WINDOW, memory=MEMORY, chunk=CHUNK, margin=MARGIN, store=STORE, ttl=TTL):
        self.ask, self.window, self.budget, self.chunk, self.margin = ask, window, memory, chunk, margin
        self.store, self.ttl = store, ttl
        self.recent, self.kept, self.old = deque(), [], deque()  # entries {seq, ts, cost, message}; kept: also why, weak
        self.notes = []  # {person, note, ids}
        self.used = self.held = self.stored = self.seq = 0  # tokens in recent, kept with notes, and old
        self.left = False  # True once a message has left the newest ones
        self.gone = set()  # seqs of deleted messages, so a deletion is not marked as a cut
        self.deleted = {}  # their ids, so they cannot come back

    def present(self):
        return {entry["message"]["speaker"] for entry in self.recent}

    def _limit(self):
        """The newest messages may use what kept ones do not. Room for a fetched parent is needed only after a cut."""
        return self.window - self.held - (self.margin if self.left else 0)

    def _keep(self, entries, notes=None):
        ids = {entry["message"]["id"] for entry in entries}
        self.kept = entries
        self.notes = [note for note in (self.notes if notes is None else notes) if set(note["ids"]) <= ids]
        self.held = sum(entry["cost"] for entry in entries) + sum(map(note_cost, self.notes))

    def expire(self, now=None):
        old = (time.time() if now is None else now) - self.ttl
        removed = False
        while self.recent and self.recent[0]["ts"] < old:
            self.used -= self.recent.popleft()["cost"]
            removed = True
        while self.old and self.old[0]["ts"] < old:
            self.stored -= self.old.popleft()["cost"]
            removed = True
        if any(entry["ts"] < old for entry in self.kept):
            self._keep([entry for entry in self.kept if entry["ts"] >= old])
            removed = True
        if removed:
            forget()
            self.left = bool(self.old or self.kept)

    def _trim(self):
        """Move the oldest messages out until the newest and the kept ones fit together."""
        while self.used > self._limit() and len(self.recent) > 1:
            self.left = True
            target = self._limit() - self.chunk
            leaving = []
            while len(self.recent) > 1 and self.used > target:
                leaving.append(self.recent.popleft())
                self.used -= leaving[-1]["cost"]
            by_id = {entry["message"]["id"]: entry for entry in leaving}
            present = self.present()
            picked, notes = select([entry["message"] for entry in leaving], self.kept, present, self.ask, self.notes)
            chosen = [{**by_id[item["message"]["id"]], **item} for item in picked]
            self._keep(*cap(self.kept + chosen, self.budget, present, self.notes if notes is None else notes))
            self.old.extend(leaving)
            self.stored += sum(entry["cost"] for entry in leaving)
            while self.old and self.stored > self.store:
                self.stored -= self.old.popleft()["cost"]

    def add(self, message, now=None):
        now = time.time() if now is None else now
        self.expire(now)
        if message["id"] in self.deleted:
            return
        self.seq += 1
        message = {field: message[field] for field in FIELDS if message.get(field) is not None}
        self.recent.append({"seq": self.seq, "ts": now, "cost": cost(message["text"]), "message": message})
        self.used += self.recent[-1]["cost"]
        self._trim()

    def _all(self):
        """Every stored message by seq. A kept entry stands for its own message."""
        return {entry["seq"]: entry for entry in (*self.old, *self.recent, *self.kept)}

    def _find(self, message_id):
        return next((entry for entry in self._all().values() if entry["message"]["id"] == message_id), None)

    def _drop(self, seqs):
        self._keep([entry for entry in self.kept if entry["seq"] not in seqs])
        self.recent = deque(entry for entry in self.recent if entry["seq"] not in seqs)
        self.old = deque(entry for entry in self.old if entry["seq"] not in seqs)
        self.used = sum(entry["cost"] for entry in self.recent)
        self.stored = sum(entry["cost"] for entry in self.old)

    def _negative(self, entry):
        found = rule_reason(entry["message"]["text"])
        return entry.get("why") in NEGATIVE or bool(found) and found[0] in NEGATIVE and not found[1]

    def _withdraw_permissions(self, speaker, at):
        """A deleted or rewritten "no" must not bring back the yes it cancelled, from memory or from the store."""
        mine = [entry for entry in self._all().values() if entry["message"]["speaker"] == speaker]
        if any(entry["seq"] > at and self._negative(entry) for entry in mine):
            return  # a later "no" still stands
        recent = {entry["seq"] for entry in self.recent}
        yes = set()
        for entry in mine:
            found = rule_reason(entry["message"]["text"])
            if entry["seq"] < at and (entry.get("why") == "permission"
                                      or entry["seq"] not in recent and found and found[0] == "permission"):
                yes.add(entry["seq"])
        self._drop(yes)

    def delete(self, message_id):
        self.deleted[message_id] = None
        if len(self.deleted) > 10_000:
            del self.deleted[next(iter(self.deleted))]
        entry = self._find(message_id)
        if entry is not None:
            negative = self._negative(entry)
            self.gone.add(entry["seq"])
            self._drop({entry["seq"]})
            if negative:
                self._withdraw_permissions(entry["message"]["speaker"], entry["seq"])
        forget()

    def edit(self, message_id, text):
        """Replace the stored text. Notes resting on it are dropped. A kept message is chosen again, and leaves memory
        when nothing now asks for it."""
        entry = self._find(message_id)
        if entry is None:
            return
        was_negative = self._negative(entry)
        message = {**entry["message"], "text": text}
        for other in (*self.recent, *self.old, *self.kept):
            if other["seq"] == entry["seq"]:
                other.update(message=message, cost=cost(text))
        self.notes = [note for note in self.notes if message_id not in note["ids"]]
        self._drop(set())  # recount
        negative = None
        if "why" in entry and entry["why"] != "reply_link":
            others = [other for other in self.kept if other["seq"] != entry["seq"]]
            picked, _ = select([message], others, self.present(), self.ask, self.notes)
            negative = bool(picked) and picked[0]["why"] in NEGATIVE
            if picked:
                entry.update(why=picked[0]["why"], weak=picked[0]["weak"])
                self._keep(*cap(self.kept, self.budget, self.present(), self.notes))
            else:
                self._keep(others)
        if negative is None:
            found = rule_reason(text)
            negative = bool(found) and found[0] in NEGATIVE
        if was_negative and not negative:
            self._withdraw_permissions(message["speaker"], entry["seq"])
        forget()
        self._trim()

    def conversation(self, target_id, parent=None, now=None, *, fill=True):
        """What the judge sees for one message: {target_turn, turns, notes?}, or None when the message is not stored.

        parent: the message the target answers, fetched by the bot, used when it is no longer stored.
        fill: use what is left of the memory budget on older messages of the target's own thread.
        Render it with offline.visible_conversation(..., guard=True). "gap_before" marks where messages are missing.
        "notes" are for the judge only: never show them to members.
        """
        self.expire(now)
        stored = self._all()
        target = next((entry for entry in stored.values() if entry["message"]["id"] == target_id), None)
        if target is None:
            return None
        end = target["seq"]
        view = {entry["seq"]: entry for entry in (*self.kept, *self.recent, target) if entry["seq"] <= end}
        parent_id = target["message"].get("reply_to") or parent and parent["id"]
        above = next((entry for entry in stored.values() if entry["message"]["id"] == parent_id), None)
        fetched, fixed = None, {end}
        if above and above["seq"] < end:
            view[above["seq"]] = above
            fixed.add(above["seq"])
        elif parent and parent_id == parent["id"] and above is None and parent_id not in self.deleted:
            fetched = {field: parent[field] for field in FIELDS if parent.get(field) is not None}
        total = (sum(entry["cost"] for entry in view.values()) + sum(map(note_cost, self.notes))
                 + (cost(fetched["text"]) if fetched else 0))
        if fill:
            space = min(self.budget - self.held, self.window - total)
            answered = above["message"]["speaker"] if above else fetched and fetched["speaker"]
            history = [stored[seq] for seq in sorted(stored) if seq <= end]
            for entry in (entry for exchange in thread(history, target, answered) for entry in reversed(exchange)
                          if entry["seq"] not in view):
                # Stop at the first line that does not fit: an older line never enters without the newer ones.
                if entry["cost"] > space:
                    break
                view[entry["seq"]] = entry
                space -= entry["cost"]
                total += entry["cost"]
        for seq in sorted(view):
            if total <= self.window:
                break
            if seq not in fixed:
                total -= view.pop(seq)["cost"]
        turns, last = [], 0
        for seq in sorted(view):
            turn = dict(view[seq]["message"])
            if any(missing not in self.gone for missing in range(last + 1, seq)):
                turn["gap_before"] = bot_guard.CUT_NOTE
            turns.append(turn)
            last = seq
        if fetched:
            turns[0]["gap_before"] = bot_guard.CUT_NOTE
            turns.insert(0, fetched)
        ids = {turn["id"] for turn in turns}
        notes = [dict(note) for note in self.notes if set(note["ids"]) <= ids]
        return {"target_turn": target_id, "turns": turns, **({"notes": notes} if notes else {})}
