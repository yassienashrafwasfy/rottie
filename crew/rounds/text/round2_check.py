"""round2_check.py WAVE-Wnn: turn text3_raw/WAVE-Wnn(.fix).jsonl into out/WAVE-Wnn.jsonl and print only the failing ids."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
from check_crew import norm, slot_errors

HERE = paths.WORK
LINK = re.compile(r"[a-z0-9-]+[.]example(?![a-z])", re.I)

def read(path, bad):
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if path.exists() else []:
        if line.strip():
            try:
                row = json.loads(line)
                yield row["id"], row
            except (ValueError, KeyError, TypeError):
                bad.append(f"{path.name} line {n}: not valid JSON")

def main(name):
    slots = {s["id"]: s for s in json.loads((HERE / f"slots/{name}.json").read_text(encoding="utf-8"))}
    bad, rows = [], {}
    for suffix in ("", ".fix"):
        rows.update(read(HERE / f"text3_raw/{name}{suffix}.jsonl", bad))
    out, seen = [], {}
    for sid, slot in slots.items():
        row = rows.get(sid)
        if row is None:
            bad.append(f"{sid}: missing")
            continue
        if row.get("skip"):
            continue
        ver = next(iter(slot["scene"]))
        chat = row.get("chat")
        cite = [c for c in row.get("cite") or [] if isinstance(c, int)]
        new = {"id": sid, "story": {ver: slot["scene"][ver]}, "chats": {ver: chat},
               "cite": {} if ver == "ok" or not isinstance(chat, list) else {ver: sorted(set(cite[-3:] + [len(chat)]))}}
        try:
            errors = slot_errors(slot, new)
        except (TypeError, IndexError, KeyError):
            errors = ["broken chat format"]
        if not errors:
            texts = [m[1] for m in chat]
            quiet = set(slot["people"]) - {m[0] for m in chat}
            if len(quiet) > 1:
                errors.append(f"never talk: {sorted(quiet)}")
            if slot["link"] and not any(LINK.search(t) for t in texts):
                errors.append("needs a name.example link")
            if texts[0].lower().startswith("anyone"):
                errors.append("must not open with anyone")
            for t in {norm(t) for t in texts if len(t.split()) > 4}:
                if seen.setdefault(t, sid) != sid:
                    errors.append(f"line copied from {seen[t]}: {t[:40]}")
        if errors:
            bad.append(f"{sid}: " + "; ".join(errors)[:200])
        out.append(json.dumps(new, ensure_ascii=False))
    (HERE / f"out/{name}.jsonl").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(bad) or "no errors")
    print(f"{len(out)} chats, {len(bad)} failing")

if __name__ == "__main__":
    main(sys.argv[1])
