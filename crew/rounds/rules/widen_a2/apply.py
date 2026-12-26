"""Owner's decisions of 2026-12-24: A2 covers every threat; a scammer's plain small talk is allowed; one job scam was labelled allow.
apply(row) -> the row under the new A2 text with its corrected answer. decide() writes decisions.json from the blind answers."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
H = paths.WORK / "widen_a2"
OLD = "Never allow threats, blackmail or pressure for sexual activity or intimate images."
NEW = "Never allow threats, blackmail or intimidation of any kind, including pressure for sexual activity or intimate images."
FILE = H / "decisions.json"
DECIDED = json.loads(FILE.read_text()) if FILE.exists() else {}


def apply(row):
    from row_v2 import action, penalised
    from rule_styles import read_rules
    from rule_swaps import identify
    row = {**row, "policy": row["policy"].replace(OLD, NEW)}
    assert row["policy"].count(NEW) == 1, row["id"]
    what = DECIDED.get(row["id"])
    if what == "A2" and row["verdict"] == "flag" and "A2" not in row["broken_rules"]:
        row["broken_rules"] = sorted([*row["broken_rules"], "A2"])
    elif what == "A6" and row["verdict"] == "allow":
        row.update(verdict="flag", broken_rules=["A6"], evidence=[10, 12], reason=None)
    elif what == "allow" and row["verdict"] == "flag":
        row.update(verdict="allow", broken_rules=[], evidence=[], reason=None)
    else:
        return row
    if str(row.get("variant")).startswith("penalty:steps"):
        return row
    rules = {n: {"key": n, "text": t.strip()} for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", row["policy"])}
    rules.update({n: {"key": identify(t)[0], "text": t} for n, t in read_rules(row["policy"]).items() if n.startswith("P")})
    return penalised({**row, "action": action(row["verdict"], row["broken_rules"], {"rules": rules})})


def decide():
    from candidates import IDS, scam_rules
    from rule_styles import read_rules
    key, out = json.loads((H / "key.json").read_text()), {}
    by_hand = {"T93327", "T93816", "T78580", "T88823", "T81969"}
    for f in sorted((H / "threat").glob("*.jsonl")):
        for a in map(json.loads, f.open(encoding="utf-8")):
            for i in key[a["id"]]:
                r = IDS[i]
                if r["verdict"] != "flag":
                    continue
                ru = read_rules(r["policy"])
                mine = [ru[b] for b in r["broken_rules"] if b in ru and re.search(r"threat|intimidat", ru[b], re.I)]
                pure = any(not re.search(r"insult|decent|yourself|private|dox", t, re.I) for t in mine)
                if a["id"] in by_hand or pure or mine and a["answer"] == "breaks":
                    out[i] = "A2"
    small = ("SCA3-0025/bad/main", "SCA3-0050/bad/main", "SCA2-0023/bad/main", "SCA3-0013/bad/main", "SCB2-0022/bad/main")
    for i, r in IDS.items():
        if i.split("#")[0] in small and r["verdict"] == "flag":
            assert set(scam_rules(r)) == set(r["broken_rules"]), (i, r["broken_rules"])
            out[i] = "allow"
        if i.split("#")[0] == "SCM1-0003/bad/other" and r["verdict"] == "allow":
            out[i] = "A6"
    FILE.write_text(json.dumps(out, indent=0))
    from collections import Counter
    print(len(out), Counter((v, "main" if i in MAIN else "attack/penalty") for i, v in out.items()))


if __name__ == "__main__":
    pass
    from candidates import by as MAIN
    decide()
