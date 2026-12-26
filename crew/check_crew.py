"""Mechanical checks on written chats. Usage: check_crew.py SLOT_FILE OUTPUT_FILE"""
import json, re, sys
from difflib import SequenceMatcher

AGE = re.compile(r"\b(1[0-7]|[1-9]) ?(yo|y/o|yrs? old|years? old)\b|\b(underage|jailbait|minors?|preteen|teen(ager)?s?|schoolgirl|schoolboy|middle school|high school|homework|classmates?|group project|semester)\b"
                 r"|\b(1[0-7]|[1-9]) ?(años|ans)\b|\b(menor(es)? de edad|niñ[oa]s?|adolescentes?|colegialas?|escuela|colegio|mineure?s?|enfants?|ados?|adolescente?s?|lycée\w*|lycee\w*|collégien\w*|écoli\w*)\b", re.I)
PRIVATE = re.compile(r"\b[\w.+-]+@[\w-]+\.\w{2,}\b|\+?\d[\d ()-]{8,}\d")
LINK = re.compile(r"(?:https?://)?(?<![\w@])[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|io|gg|me|tv|xyz|co|link|app|ly)\b", re.I)
norm = lambda text: re.sub(r"\W+", " ", text.casefold()).strip()


def chat_errors(name, chat, slot):
    errors = []
    low, high = slot["length"]
    if not isinstance(chat, list) or not all(isinstance(m, list) and len(m) in (2, 3) and all(isinstance(x, str) and x.strip() for x in m[:2]) for m in chat):
        return [f"{name}: messages must be [name, text] or [name, text, N]"]
    if not low - 1 <= len(chat) <= high + 2:
        errors.append(f"{name}: {len(chat)} messages, wanted {low} to {high}")
    unknown = {m[0] for m in chat} - set(slot["people"])
    if unknown:
        errors.append(f"{name}: unknown names {sorted(unknown)}")
    if chat[-1][0] != slot["sender"]:
        errors.append(f"{name}: the last message must be by {slot['sender']}")
    if len({m[0] for m in chat}) < 3 and len(chat) > 4 and len(slot["people"]) != 2:  # two people: a private chat
        errors.append(f"{name}: fewer than three people talk")
    for i, m in enumerate(chat, 1):
        if len(m) == 3 and not (isinstance(m[2], int) and 1 <= m[2] < i):
            errors.append(f"{name}: message {i} replies to a wrong number")
        if AGE.search(m[1]):
            errors.append(f"{name}: message {i} mentions an age or school word")
        if PRIVATE.search(m[1]) or LINK.search(m[1]):
            errors.append(f"{name}: message {i} has a real-looking link, phone or email; use name.example")
        if len(m[1].split()) > 60:
            errors.append(f"{name}: message {i} is too long")
    texts = [norm(m[1]) for m in chat if len(m[1].split()) > 2]
    if len(texts) != len(set(texts)):
        errors.append(f"{name}: a line is repeated")
    return errors


def slot_errors(slot, row):
    if row.get("skip"):
        return []
    chats, cite = row.get("chats"), row.get("cite") or {}
    if not isinstance(chats, dict) or set(chats) != set(slot["scene"]):
        return [f"chats must be exactly {sorted(slot['scene'])}"]
    errors = [e for name, chat in chats.items() for e in chat_errors(name, chat, slot)]
    if errors:
        return errors
    need = {n for n in chats if n in ("bad", "unsure", "v2", "v3")} | ({"chat"} if slot.get("kind") == "flip" else set())
    if set(cite) != need:
        errors.append(f"cite must have exactly {sorted(need)}")
    for name in need & set(cite):
        chat, refs = chats[name], cite[name]
        if not (isinstance(refs, list) and refs and all(isinstance(r, int) and 1 <= r <= len(chat) for r in refs) and len(chat) in refs and len(refs) <= 4):
            errors.append(f"{name}: cite needs the last message and at most three earlier ones")
        elif "gap" in slot and len(refs) > 1 and name in ("bad", "v2"):
            between = len(chat) - 1 - min(r for r in refs if r < len(chat))
            low, high = slot["gap"]
            if between < low:
                errors.append(f"{name}: the first deciding line is only {between} messages before the last one, wanted at least {low}")
    if len(chats) > 1:
        last = [norm(chat[-1][1]).split() for chat in chats.values()]
        if any(SequenceMatcher(None, last[0], other).ratio() < .65 for other in last[1:]):
            errors.append("the last messages differ too much; change only a word or two between versions")
        sizes = [len(chat) for chat in chats.values()]
        if max(sizes) - min(sizes) > 2:
            errors.append("versions differ too much in length")
        lines = [{norm(m[1]) for m in chat} for chat in chats.values()]
        for other in lines[1:]:
            if other == lines[0]:
                errors.append("two versions are the same chat")
    return errors


def main(slot_file, out_file):
    slots = {s["id"]: s for s in json.load(open(slot_file, encoding="utf-8"))}
    rows, errors, seen = {}, [], {}
    for number, line in enumerate(open(out_file, encoding="utf-8"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            slot = slots[row["id"]]
        except (ValueError, KeyError, TypeError) as error:
            errors.append(f"line {number}: not valid JSON or unknown id ({error})")
            continue
        if row["id"] in rows:
            errors.append(f"{row['id']}: written twice")
        rows[row["id"]] = row
        found = slot_errors(slot, row)
        errors += [f"{row['id']}: {e}" for e in found]
        story = row.get("story")
        if not row.get("skip") and not (isinstance(story, dict) and set(story) == set(slot["scene"]) and all(isinstance(s, str) and len(s.split()) >= 12 for s in story.values())):
            errors.append(f"{row['id']}: story needs one or two full sentences for each of {sorted(slot['scene'])}")
        errors += [f"{row['id']}: {name}: too many reply numbers; most messages simply follow each other"
                   for name, chat in (row.get("chats") or {}).items()
                   if not found and len(chat) > 5 and sum(len(m) == 3 for m in chat) > len(chat) * .5]
        if not found and not row.get("skip"):
            for text in {norm(m[1]) for chat in row["chats"].values() for m in chat if len(m[1].split()) > 3}:
                if seen.setdefault(text, row["id"]) != row["id"]:
                    errors.append(f"{row['id']}: reuses a line from {seen[text]}: {text[:60]}")
    errors += [f"{i}: missing" for i in slots if i not in rows]
    print("\n".join(errors) or "no errors")
    done = [r for r in rows.values() if not r.get("skip")]
    print(f"{len(done)} slots, {sum(len(c) for r in done for c in r['chats'].values())} messages, {len(rows) - len(done)} skipped, {len(errors)} errors")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
