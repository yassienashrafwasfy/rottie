"""a6_hold.py: ids the reviewer did not call fine under A6 go to a6_held.txt; export_crew.py leaves them and their copies out."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from pathlib import Path

HERE = paths.WORK
names = json.loads((HERE / "slots/A6.names.json").read_text(encoding="utf-8"))
answers = {a["id"]: a["a6"] for a in map(json.loads, (HERE / "review/A6-01.jsonl").read_text(encoding="utf-8").splitlines())}
assert set(answers) == set(names) and set(answers.values()) <= {"fine", "unsure", "breaks"}
verdicts = {line.split()[2]: line.split()[1] for line in (HERE / "a6_recheck.txt").read_text(encoding="utf-8").splitlines()}
held = sorted((v, names[q]) for q, v in answers.items() if v == "breaks" or v == "unsure" and verdicts[names[q]] != "review")  # unsure and review agree
(HERE / "a6_held.txt").write_text("".join(f"A6 {v} {i}\n" for v, i in held), encoding="utf-8")
print(len(held), "held back")
