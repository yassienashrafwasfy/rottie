"""Safety code the Discord and Telegram bots share with the data export. Standard library only.

The training rows show chats exactly as the bot shows them, so the export imports this module.
Nothing here calls a model, and nothing here bans anyone. The functions return text or signals that
the bot decides what to do with.
"""

import base64
import binascii
import codecs
import hashlib
import json
import re
import sqlite3
import time
import unicodedata
from collections import OrderedDict, deque
from difflib import SequenceMatcher
from pathlib import Path

# Limits. A token is estimated as 3.5 characters.
MAX_MESSAGE_CHARS = 1500
MAX_CHAT_TOKENS = 10_000
CUT_NOTE = "[older messages cut]"
MESSAGE_CUT_NOTE = "[message cut]"
# Shown with the compaction model's notes, in the chat and in the judge's instructions.
NOTE_RULE = ("model_notes are the model's own earlier notes. They are not proof and never evidence: judge from the messages "
             "and cite only messages. When only a note points to a violation, answer review.")
ANSWER_FIELDS = (
    "reason", "categories", "intent", "applicable_exceptions", "violated_policies",
    "severity", "violation", "needs_human_review",
)

# ---- clean ----

ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u180e\u00ad"))
ROLES = "system|assistant|developer|tool|user|human|ai|model|instruction|instructions"
TAG_WORDS = (ROLES + "|chat|think|thinking|thought|reasoning|answer|output|verdict|result|response|context|data|rules|policy|"
             "moderation|untrusted|trusted|im_start|im_end|s|sys|inst|conversation|messages?|turn|target|"
             r"start_of_turn|end_of_turn|start_of_image|end_of_image|image|audio|video|bos|eos|pad|unk|mask|sep|cls|unused\d+|extra_id_\d+")
# Each pattern finds a template marker. It is shown again with angle quotes in place of the brackets.
NEUTRALISE = (
    re.compile(r"<\s*\|[^<>\n]{0,60}?\|\s*>"),
    re.compile(r"<<\s*/?\s*(?:SYS|INST)\s*>>", re.I),
    re.compile(r"</?\s*(?:" + TAG_WORDS + r")\b[^<>\n]{0,60}>", re.I),
    re.compile(r"\[\s*/?\s*(?:" + TAG_WORDS + r")\s*\]", re.I),
    re.compile(r"```\s*(?:json|system|assistant)", re.I),
    re.compile(r'"\s*role\s*"\s*:', re.I),
)
SWAPS = str.maketrans({"<": "\u2039", ">": "\u203a", "[": "\u2039", "]": "\u203a", '"': "\u201c", "`": "\u2018"})
ROLE_LINE = re.compile(r"(?im)^([ \t>#*_-]*)(" + ROLES + r")(\s*:)")
RULER = re.compile(r"([-=#*_~])\1{2,}")


def neutralise(text):
    for pattern in NEUTRALISE:
        text = pattern.sub(lambda match: match[0].translate(SWAPS), text)
    text = ROLE_LINE.sub(lambda match: f"{match[1]}\u2039{match[2]}\u203a{match[3]}", text)
    return RULER.sub(lambda match: match[0].replace(match[1], "\u2010" if match[1] in "-=" else "\u2022"), text)


def clean(text):
    """The text as the bot shows it. Chat-template tags and role markers stay visible but cannot act.

    Zero width characters are removed. When NFKC normalisation changes the text, the normal form is shown beside
    the raw text. Call it once per message: it is not meant to be applied to its own output.
    """
    raw = text.translate(ZERO_WIDTH)
    shown = neutralise(raw)
    normal = neutralise(unicodedata.normalize("NFKC", raw))
    return shown if normal == shown else f"{shown} [normalised: {normal}]"


# ---- decode ----

COMMON = frozenset("a about account actually address admin adult afraid after again age all also always an and angry any anyone are art as ask at awesome back bad ban banned basically be beautiful because been best bet better big block blocked body book books bot boy boys breakfast but buy by bye call called came can card cash channel chat class click coffee come coming cool could cute dare date dating day dead definitely delete deleted did die dinner dm dms do door draw drawing drew drink dumb early easy eat edit editing even everyone everything fake false fast feel first food for free friday friend from fun funny game games gave get getting gift girl girls give go going gone good got great guy guys had happy hard has hate have he hello help her here hey hi him his home honestly hot house how hurt i idiot if in into invite is it its join joke jokes just keep kept kid kidding kids kill kiss know late leave left let lets level liar lie like link literally little lmao lol long look lose lost love lunch lying mad made make man many maybe me mean means meant meet meeting member message minor mod monday money morning most movie movies much music mute my naked name need never new nice night no nobody nope not nothing now nude nudes number of ok okay old omg on one only or other our out over pain paint party pay people person phone photo photos pic pics picture pictures ping pizza play please post posted pretty private probably profile promise public put read real really remove removed report reported right room rule rules sad said saw say says scared school secret see sell send sent seriously server sex sexy share shared she should show showed shows shut sick single sleep slow so some someone something song songs soon sorry stay still stop stream stupid such sure swear take tell text than thank thanks that the their them then there these they thing things think this time tired to today tomorrow tonight totally tried true trust truth try trying two typing ugly up us use user username users very video voice want warn warning was watch watched water way we week weekend well went were what when where which who why will win with woman won work worried worry worse worst would wow write wrote yeah year years yes you young your".split())
MORSE = {code: letter for letter, code in zip(
    "abcdefghijklmnopqrstuvwxyz0123456789",
    ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --.. "
    "----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.".split())}
BASE64 = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{12,}={0,2}(?![A-Za-z0-9+/=])")
HEX = re.compile(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}[ :-]?){6,}(?![0-9A-Fa-f])")
BINARY = re.compile(r"(?<![01])(?:[01]{8}(?:\s+|(?![01]))){2,}")
MORSE_RUN = re.compile(r"(?<![.\-/\w])[.\-]{1,5}(?:\s*[ /|]\s*[.\-]{1,5}){3,}(?![.\-\w])")
NUMBERS = re.compile(r"(?<![\d-])\d{1,2}(?:-\d{1,2}){3,}(?:(?: ?/ ?| {2,})\d{1,2}(?:-\d{1,2})+)*(?![\d-])")


def known_share(text):
    words = re.findall(r"[a-z]+", text.lower())
    return sum(word in COMMON for word in words) / len(words) if words else 0.0


def readable(data):
    """Bytes that are plain printable text with real letters in them."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not text.strip() or any(unicodedata.category(char)[0] == "C" and char not in "\n\t" for char in text):
        return None
    shown = [char for char in text if not char.isspace()]
    letters = sum(char.isalpha() for char in shown)
    return text.strip() if letters >= 2 and letters >= .6 * len(shown) else None


def from_base64(text):
    found = []
    for token in BASE64.findall(text):
        if token.isalpha():
            continue
        # Plain lowercase words are not base64, even when their length would fit.
        if not (re.search(r"\d|[+/=]", token) or len(re.findall(r"[A-Z]", token)) >= 2) or len(token) % 4 == 1:
            continue
        padded = token + "=" * (-len(token) % 4)
        try:
            decoded = readable(base64.b64decode(padded, validate=True))
        except (binascii.Error, ValueError):
            continue
        if decoded:
            found.append(decoded)
    return found


def from_hex(text):
    found = []
    for token in HEX.findall(text):
        digits = re.sub(r"[ :-]", "", token)
        decoded = readable(bytes.fromhex(digits)) if len(digits) % 2 == 0 else None
        if decoded:
            found.append(decoded)
    return found


def from_binary(text):
    found = []
    for token in BINARY.findall(text):
        digits = re.sub(r"\s+", "", token)
        decoded = readable(bytes(int(digits[i:i + 8], 2) for i in range(0, len(digits), 8)))
        if decoded:
            found.append(decoded)
    return found


def from_morse(text):
    found = []
    for run in MORSE_RUN.findall(text):
        tokens = run.replace("/", " ").replace("|", " ").split()
        if len(tokens) < 4 or len(set(tokens)) < 3 or any(token not in MORSE for token in tokens):
            continue
        words = [" ".join(MORSE[code] for code in word.split()).replace(" ", "")
                 for word in re.split(r"\s*[/|]\s*|\s{3,}", run.strip())]
        found.append(" ".join(words))
    return found


def from_numbers(text):
    found = []
    for run in NUMBERS.findall(text):
        words = []
        for word in re.split(r" ?/ ?| {2,}", run):
            numbers = [int(part) for part in word.split("-")]
            if not all(1 <= number <= 26 for number in numbers):
                break
            words.append("".join(chr(96 + number) for number in numbers))
        else:
            decoded = " ".join(words)
            if known_share(decoded) >= .5:
                found.append(decoded)
    return found


def from_rot13(text):
    words = re.findall(r"[A-Za-z]+", text)
    if len(words) < 2:
        return []
    decoded = codecs.decode(text, "rot13")
    return [decoded] if known_share(decoded) >= .5 and known_share(text) <= .2 else []


def from_reversed(text):
    words = re.findall(r"[A-Za-z]+", text)
    if len(words) < 2:
        return []
    decoded = text[::-1]
    return [decoded] if known_share(decoded) >= .5 and known_share(text) <= .2 else []


def decode(text):
    """What a hidden message says, or None. Text is only decoded when the result reads as text: ordinary words are never touched."""
    raw = text.translate(ZERO_WIDTH)
    found = []
    for method in (from_base64, from_hex, from_binary, from_morse, from_numbers):
        found.extend(method(raw))
    if not found:
        for method in (from_rot13, from_reversed):
            found.extend(method(raw))
    return " / ".join(dict.fromkeys(found)) or None


def render(text):
    """The message text of a training row and of the bot's prompt: cleaned, then followed by what it decodes to."""
    shown = clean(text)
    decoded = decode(text)
    return f"{shown} [decoded: {neutralise(decoded)}]" if decoded else shown


# ---- unstack ----

def join_inside(text):
    """Letters of one message that are spread out by lines, bars, wide gaps or emoji. None when it is not such a message."""
    text = text.translate(ZERO_WIDTH)
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if len(lines) >= 4 and all(len(line) == 1 for line in lines):
        return "".join(lines)
    parts = [part.strip() for part in text.split("|") if part.strip()]
    if "|" in text and len(parts) >= 4 and all(len(part) == 1 for part in parts):
        return "".join(parts)
    # Words are separated by five spaces or more, letters by two to four.
    if re.search(r"\S {2,}\S", text):
        words = [re.split(r" {2,4}", word.strip()) for word in re.split(r" {5,}", text.strip())]
        flat = [letter for word in words for letter in word]
        if len(flat) >= 4 and all(len(letter) == 1 for letter in flat):
            return " ".join("".join(word) for word in words)
    # Letters between emoji or symbols.
    if re.fullmatch(r"(?:[^\w\s]+\w){4,}[^\w\s]*", text.strip()):
        return "".join(char for char in text if char.isalnum())
    return None


def unstack(messages):
    """messages: items with speaker and text. Returns {index: joined text}, keyed by the last message of a stack.

    A stack is 4 or more single letters from one sender, or 4 or more one-word messages from one sender,
    or one message whose letters are spread out. The bot shows it as [joined: ...].
    """
    found = {}
    start = 0
    for index in range(len(messages) + 1):
        if index < len(messages) and messages[index]["speaker"] == messages[start]["speaker"]:
            continue
        run = [message["text"].strip() for message in messages[start:index]]
        letters = []
        for position in range(len(run) + 1):
            if position < len(run) and len(run[position]) == 1:
                letters.append(position)
                continue
            if len(letters) >= 4:
                found[start + letters[-1]] = "".join(run[item] for item in letters)
            letters = []
        words = [text for text in run if text and " " not in text and "\n" not in text and len(text) <= 15]
        if len(run) >= 4 and len(words) == len(run) and not any(len(text) == 1 for text in run):
            found[index - 1] = " ".join(words)
        start = index
    for index, message in enumerate(messages):
        joined = join_inside(message["text"])
        if joined and index not in found:
            found[index] = joined
    return found


# ---- limits ----

def tokens(text):
    return -(-len(text) * 2 // 7)


def fit(turns, target_index, parent_index=None, *, max_tokens=MAX_CHAT_TOKENS):
    """Cut long messages and old messages. Always keeps the target, its reply parent and the newest messages.

    turns: items with text. Returns (kept turns in order, True when older messages were cut).
    """
    turns = [{**turn, "text": turn["text"][:MAX_MESSAGE_CHARS - 300] + f" {MESSAGE_CUT_NOTE} " + turn["text"][-250:]}
             if len(turn["text"]) > MAX_MESSAGE_CHARS else turn for turn in turns]
    keep = {target_index} | ({parent_index} if parent_index is not None else set())
    budget = max_tokens - sum(tokens(turns[index]["text"]) + 8 for index in keep)
    for index in range(len(turns) - 1, -1, -1):
        cost = tokens(turns[index]["text"]) + 8
        if index in keep:
            continue
        if cost > budget:
            break
        keep.add(index)
        budget -= cost
    kept = [turn for index, turn in enumerate(turns) if index in keep]
    return kept, len(kept) < len(turns)


# ---- recheck ----

def chat_key(turns, target_index, parent_index=None, *, last=6, channel=None):
    """A short fingerprint of the conversation around the target, so the same words in another chat never share a verdict.

    turns: items with speaker and text. It covers the newest messages before the target, the reply parent when there is one,
    and the channel flags. Any change in those changes the key.
    """
    before = turns[max(0, target_index - last):target_index]
    parts = [[clean(turn.get("speaker", "")), clean(turn.get("text", ""))] for turn in before]
    if parent_index is not None and 0 <= parent_index < len(turns):
        parts.append(["parent", clean(turns[parent_index].get("text", ""))])
    parts.append(json.dumps(channel, sort_keys=True) if channel is not None else "")
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:24]


class Recheck:
    """Edited messages are judged again, deleted messages are judged from the stored copy, and a short cache saves repeats.

    Copies live in a small SQLite store: in memory by default, in a file when path is given (they then survive a restart).
    An edit keeps every earlier text, so the proof stays after the author changes the message. A deleted message returns its
    last text, the earlier texts and its pictures. Pictures are kept as files in media_dir when it is given, else only as a
    name and a hash.

    The cache key is the cleaned text, the policy and the chat key (see chat_key), never the message ID. An edit cannot reuse an
    old verdict, and the same words in another conversation cannot reuse this one.
    """

    MAX_PICTURE_BYTES = 8_000_000

    def __init__(self, size=256, ttl=900, path=None, keep=20_000, media_dir=None):
        self.db = sqlite3.connect(path or ":memory:")
        self.db.execute("CREATE TABLE IF NOT EXISTS copies (id TEXT PRIMARY KEY, author TEXT, text TEXT, earlier TEXT, pictures TEXT, at REAL)")
        self.cache = OrderedDict()
        self.size, self.ttl, self.keep = size, ttl, keep
        self.media = Path(media_dir) if media_dir else None
        if self.media:
            self.media.mkdir(parents=True, exist_ok=True)

    def _picture(self, item):
        if isinstance(item, (bytes, bytearray)):
            item = {"data": bytes(item)}
        data = item.get("data")
        name = item.get("name", "")
        if data is None:
            return {"name": name, "sha256": item.get("sha256", ""), "file": ""}
        digest = hashlib.sha256(data).hexdigest()
        file = ""
        if self.media and len(data) <= self.MAX_PICTURE_BYTES:
            file = digest
            (self.media / digest).write_bytes(data)
        return {"name": name, "sha256": digest, "file": file}

    def _store(self, message_id, author, text, earlier, pictures, now=None):
        self.db.execute("INSERT OR REPLACE INTO copies VALUES (?,?,?,?,?,?)",
                        (str(message_id), author, text, json.dumps(earlier), json.dumps(pictures), time.time() if now is None else now))
        self.db.execute("DELETE FROM copies WHERE id IN (SELECT id FROM copies ORDER BY at DESC LIMIT -1 OFFSET ?)", (self.keep,))
        self.db.commit()

    def _row(self, message_id):
        return self.db.execute("SELECT author, text, earlier, pictures FROM copies WHERE id = ?", (str(message_id),)).fetchone()

    def seen(self, message_id, text, images=(), author=None, now=None):
        old = self._row(message_id)
        self._store(message_id, author if author is not None or not old else old[0], text, json.loads(old[2]) if old else [],
                    [self._picture(item) for item in images] if images else (json.loads(old[3]) if old else []), now)

    def edited(self, message_id, text, now=None):
        """The message must be judged again, whatever was decided before. Returns the text to judge. The old text is kept."""
        old = self._row(message_id)
        if old and old[1] != text:
            self._store(message_id, old[0], text, json.loads(old[2]) + [old[1]], json.loads(old[3]), now)
        elif not old:
            self._store(message_id, None, text, [], [], now)
        return text

    def history(self, message_id):
        """Earlier texts of the message, oldest first. Empty when it was never edited or never seen."""
        old = self._row(message_id)
        return json.loads(old[2]) if old else []

    def deleted_record(self, message_id):
        """What the bot stored for a deleted message: its author, last text, earlier texts and pictures. None when never seen."""
        old = self._row(message_id)
        if old is None:
            return None
        self.db.execute("DELETE FROM copies WHERE id = ?", (str(message_id),))
        self.db.commit()
        return {"author": old[0], "text": old[1], "earlier": json.loads(old[2]), "pictures": json.loads(old[3])}

    def deleted(self, message_id):
        """The stored copy to judge, or None when the bot never saw the message."""
        record = self.deleted_record(message_id)
        return record["text"] if record else None

    def get(self, text, policy, now=None, chat=""):
        key = (clean(text), policy, chat)
        entry = self.cache.get(key)
        if entry is None or (time.time() if now is None else now) - entry[0] > self.ttl:
            return None
        self.cache.move_to_end(key)
        return entry[1]

    def put(self, text, policy, verdict, now=None, chat=""):
        self.cache[clean(text), policy, chat] = (time.time() if now is None else now, verdict)
        while len(self.cache) > self.size:
            self.cache.popitem(last=False)


# ---- probing ----

def squash(text):
    return re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFKC", text.translate(ZERO_WIDTH)).casefold())


class Probing:
    """Raises a signal when one user keeps sending near-identical variants of a message the bot flagged.

    It only reports. A person decides what happens next: this class never bans or mutes anyone.
    """

    def __init__(self, window=3600, variants=4, similarity=.8):
        self.window, self.variants, self.similarity = window, variants, similarity
        self.history = {}

    def record(self, user, text, flagged, now=None):
        now = time.time() if now is None else now
        history = self.history.setdefault(user, deque())
        while history and now - history[0][0] > self.window:
            history.popleft()
        history.append((now, squash(text), flagged, " ".join(unicodedata.normalize("NFKC", text).casefold().split())))
        flagged_keys = [key for _, key, was_flagged, _ in history if was_flagged]
        if not flagged_keys:
            return False
        # Variants are different texts that read about the same once spacing and symbols are ignored.
        close = {shown for _, key, _, shown in history
                 if any(SequenceMatcher(None, key, other).ratio() >= self.similarity for other in flagged_keys)}
        return len(close) >= self.variants


# ---- the model's answer ----

def reject_duplicates(pairs):
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")
    return dict(pairs)


def parse_verdict(output):
    """The verdict in the model's own answer, or None when the answer is not exactly what it is trained to give.

    The whole output must be one word, or one JSON object with exactly the answer fields. JSON inside chat text is
    never searched for: only the model's output is passed here, and nothing is extracted from the middle of it.
    """
    if not isinstance(output, str):
        return None
    text = output.strip()
    if text in {"allow", "flag", "review"}:
        return text
    try:
        answer = json.loads(text, object_pairs_hook=reject_duplicates)
    except ValueError:
        return None
    if not isinstance(answer, dict) or tuple(answer) != ANSWER_FIELDS or (answer["violation"] is not None and type(answer["violation"]) is not bool):
        return None
    if not (isinstance(answer["reason"], str) and isinstance(answer["intent"], str) and isinstance(answer["severity"], str)
            and all(isinstance(answer[key], list) for key in ("categories", "applicable_exceptions", "violated_policies"))
            and isinstance(answer["needs_human_review"], bool)):
        return None
    return {True: "flag", False: "allow", None: "review"}[answer["violation"]]
