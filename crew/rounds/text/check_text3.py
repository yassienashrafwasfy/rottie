"""check_crew plus the realism asks of a text3 slot. Usage: check_text3.py SLOT_FILE OUTPUT_FILE"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from check_crew import main

LINK = re.compile(r"\b[\w-]+\.example\b")

if __name__ == "__main__":
    bad = main(*sys.argv[1:])
    slots = {s["id"]: s for s in json.load(open(sys.argv[1], encoding="utf-8"))}
    for line in open(sys.argv[2], encoding="utf-8"):
        row = json.loads(line) if line.strip() else {"skip": 1}
        if row.get("skip"):
            continue
        slot = slots[row["id"]]
        for name, chat in row["chats"].items():
            quiet = set(slot["people"]) - {m[0] for m in chat}
            found = []
            if len(quiet) > 1:
                found.append(f"these people never talk: {sorted(quiet)}")
            if slot["link"] and not any(LINK.search(m[1]) for m in chat):
                found.append("wants one name.example link")
            if chat[0][1].lower().startswith("anyone"):
                found.append("must not open with 'anyone'")
            for e in found:
                print(f"{row['id']}: {name}: {e}")
                bad = True
    raise SystemExit(bad)
