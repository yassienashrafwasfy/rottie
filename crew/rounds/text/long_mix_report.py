"""long_mix_report.py blind | report: blind files for LNG1 (6 chats a file) and the test numbers, next to the stitched long rows."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import glob, json, sys
from collections import Counter
from pathlib import Path
sys.dont_write_bytecode = True
HERE = paths.WORK
import review
from check_crew import AGE, LINK, PRIVATE, slot_errors

WAVE = "LNG1"
TOKENIZER = glob.glob(str(Path.home()) + "/.cache/huggingface/hub/models--Qwen--Qwen3.5-2B/snapshots/*/tokenizer.json")


def group(n):
    return "25-80" if n <= 82 else "80-160" if n <= 162 else "160-300"


def counter():
    if TOKENIZER:
        from tokenizers import Tokenizer
        t = Tokenizer.from_file(TOKENIZER[0])
        return lambda s: len(t.encode(s).ids), "Qwen3.5-2B tokenizer"
    return lambda s: round(len(s) / 3.5), "estimate: 3.5 characters a token"


def mean(x):
    return round(sum(x) / len(x), 1) if x else None


def shape(chats):
    """chats: (messages, replies, evidence); messages are (speaker, text), replies are (n, to)."""
    sizes = sorted(len(m) for m, _, _ in chats)
    gaps = [n - to for _, r, _ in chats for n, to in r]
    far = [len(m) - min(e) for m, _, e in chats if e]
    return {"chats": len(chats), "messages min/median/max": (sizes[0], sizes[len(sizes) // 2], sizes[-1]) if sizes else None,
            "speakers": mean([len({x[0] for x in m}) for m, _, _ in chats]),
            "reply share": mean([100 * len(r) / len(m) for m, r, _ in chats]), "reply distance mean/max": (mean(gaps), max(gaps, default=0)),
            "evidence distance mean/max": (mean(far), max(far, default=0))}


def report():
    count, how = counter()
    keys = {k["id"]: k for k in map(json.loads, (HERE / f"slots/{WAVE}.key.jsonl").open(encoding="utf-8"))}
    slots = {s["id"]: s for f in sorted((HERE / "slots").glob(f"{WAVE}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}
    written, errors = {}, {}
    for f in sorted((HERE / "out").glob(f"{WAVE}-W*.jsonl")):
        for line in f.open(encoding="utf-8"):
            if line.strip():
                row = json.loads(line)
                written[row["id"]] = row
    for i, row in written.items():
        if not row.get("skip"):
            errors[i] = slot_errors(slots[i], row)
    print("slots", len(slots), "written", len(errors), "skipped", sum(bool(r.get("skip")) for r in written.values()), "missing", sorted(set(slots) - set(written)))
    for i, e in errors.items():
        if e:
            print("  checker fails", i, keys[i]["band"], next(iter(slots[i]["scene"])), e[:3])
    judged = {c["id"].split("/")[0]: (c, a, review.problem(c, a)) for c, a in review.judged(WAVE)} if (HERE / f"slots/{WAVE}.names.json").exists() else {}
    tokens, table, new = {}, {}, []
    for i, row in written.items():
        if row.get("skip"):
            continue
        name, chat = next(iter(row["chats"].items()))
        g = group(slots[i]["length"][1])
        policy = keys[i]["policies"]["main"]["rendered"]
        tokens[i] = count(policy + "\n" + "\n".join(f"{n}. {m[0]}: {m[1]}" for n, m in enumerate(chat, 1)))
        verdict = keys[i]["answers"][name][0]
        t = table.setdefault(g, Counter())
        t["written"] += 1
        t[f"written {verdict}"] += 1
        t["tokens"] += tokens[i]
        t["messages"] += len(chat)
        if i in judged:
            case, answer, problem = judged[i]
            t["judged"] += 1
            t["kept"] += problem is None
            t[f"kept {verdict}"] += problem is None
            t["verdict disagreed"] += answer["verdict"] != case["verdict"]
            new.append((chat, [(n, m[2]) for n, m in enumerate(chat, 1) if len(m) == 3], case["cite"]))
            print(f"  {i} {g} {len(chat)} msgs {tokens[i]} tok plan {verdict} judge {answer['verdict']} natural {answer['natural']} topics {answer.get('topics')} {problem or 'KEPT'}")
    print("tokens by", how, "| max", max(tokens.values(), default=0), "| over 10000:", [i for i, n in tokens.items() if n >= 10000])
    for g, t in sorted(table.items()):
        print(g, dict(t), "tokens a chat", t["tokens"] // t["written"])
    texts = [m[1] for r in written.values() if not r.get("skip") for c in r["chats"].values() for m in c]
    print("export guards (age, private, link) hit:", [t for t in texts if AGE.search(t) or PRIVATE.search(t) or LINK.search(t)][:5])
    old = [json.loads(x) for x in (HERE / "long_run/long.jsonl").open(encoding="utf-8")]
    stitched = [([(m["speaker"], m["text"]) for m in r["messages"]], [(m["n"], m["reply_to"]) for m in r["messages"] if m["reply_to"]], r["evidence"]) for r in old]
    print("new", shape(new))
    print("stitched", shape(stitched))
    print("stitched tokens mean/max", mean([count(r["policy"] + "\n".join(m["speaker"] + ": " + m["text"] for m in r["messages"])) for r in old]),
          max(count(r["policy"] + "\n".join(m["speaker"] + ": " + m["text"] for m in r["messages"])) for r in old))


if __name__ == "__main__":
    review.blind(WAVE, 6) if sys.argv[1] == "blind" else report()
