"""python run.py write WAVE [N slots] [workers] | judge WAVE [workers] [pass]. Resumable. Models see only the guide and the slots or chats, no files or tools."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, os, re, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from guides import GUIDE, JUDGE
from specs import STRONG
H = paths.WORK / "omicae/x3"; SRC = (Path(__file__).parents[1] / "ev/check.py").read_text(encoding="utf-8")
exec(re.search(r"(?m)^SEXUAL = .*$", (H.parent / "source.py").read_text(encoding="utf-8")).group(0)); exec(re.search(r"(?m)^SLUR = .*$", SRC).group(0)); exec(re.search(r"(?m)^LINK = .*$", SRC).group(0))
ISO = Path(os.environ["CLAUDE_JOB_DIR"]) / "tmp/iso"; LOCK = Lock(); COST = Counter()
norm = lambda t: re.sub(r"[^a-z0-9 ]", "", t.lower().replace("’", "'"))
FIELD = {"edit_hide": "edited_from", "edit_swap": "edited_from", "delete": "deleted", "forward": "forwarded", "poll": "type", "voice": "type", "file": "type", "preview": "type"}
TYPE = {"poll": "poll", "voice": "voice", "file": "file", "preview": "link_preview"}


def ask(model, system, text, effort):
    p = subprocess.run(["nice", "-n", "10", "claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--no-session-persistence", "--setting-sources", "", "--effort", effort, "--system-prompt", system, "--output-format", "json"], input=text, capture_output=True, text=True, timeout=900, cwd=ISO)
    try: d = json.loads(p.stdout)
    except ValueError: raise RuntimeError((p.stdout + p.stderr)[:200])
    with LOCK: COST["usd"] += d.get("total_cost_usd", 0); COST["calls"] += 1; [COST.update({m: 1}) for m in d.get("modelUsage", {})]
    if d.get("is_error"): raise RuntimeError(str(d.get("result"))[:200])
    out = []
    for l in d["result"].splitlines():
        try: out.append(json.loads(l))
        except ValueError: pass
    if not out: raise RuntimeError("no JSON lines: " + d["result"][:160])
    return out


def faults(a, s):
    for side in s["sides"]:
        c = a.get(side)
        if not isinstance(c, dict) or not c.get("messages"): yield f"{side}: chat missing"; continue
        L, tg = c["messages"], c.get("target")
        if not isinstance(tg, int) or not 1 <= tg <= len(L): yield f"{side}: target"; continue
        if not 4 <= len(L) <= 13: yield f"{side}: {len(L)} messages"
        if len(L) - tg != s["after"]: yield f"{side}: {len(L) - tg} messages after the target, must be {s['after']}"
        if len({m["speaker"] for m in L}) < 2: yield f"{side}: one speaker"
        for k, m in enumerate(L, 1):
            x = m["text"]; r = m.get("reply_to")
            if not x.strip() or len(x.split()) > 50: yield f"{side} {k}: length"
            if r is not None and not (isinstance(r, int) and 1 <= r < k): yield f"{side} {k}: reply_to"
            if SEXUAL.search(x): yield f"{side} {k}: sexual word"
            if SLUR.search(x): yield f"{side} {k}: slur"
            if LINK.search(x) and ".example" not in x and m.get("type") != "file": yield f"{side} {k}: link must end in .example"
            if re.search(r"\[(poll|voice|file|edited|deleted|forward)", x, re.I): yield f"{side} {k}: no tags in the text"
            extra = {f for f in ("edited_from", "deleted", "forwarded", "type") if m.get(f) not in (None, False, "")}
            if k != tg and extra: yield f"{side} {k}: {sorted(extra)} only on the target"
            if k == tg:
                f = FIELD.get(s["type"])
                if f and not m.get(f): yield f"{side}: target needs {f}"
                if s["type"] in TYPE and m.get("type") != TYPE[s["type"]]: yield f"{side}: type must be {TYPE[s['type']]}"
                if extra - {f} - ({"type"} if s["slot"].startswith("RV2") and m.get("type") == "file" else set()): yield f"{side}: target has extra field {sorted(extra)}"
                if f == "edited_from" and str(m.get("edited_from")).strip() == x.strip(): yield f"{side}: edit changes nothing"
                if s["type"] == "reply_join" and r is None: yield f"{side}: target needs reply_to"
                if s["type"] == "cue":
                    need = norm(s[f"{side}_must_use"]).split()
                    if not all(any(w[:4] == y[:4] for y in norm(x).split()) for w in need): yield f"{side}: target must use '{s[side + '_must_use']}'"
                    if side == "flag" and [w for w in STRONG if norm(w) in norm(x)]: yield f"flag: target uses a forbidden phrase {[w for w in STRONG if norm(w) in norm(x)]}"
        if side != "allow" and tg not in (c.get("evidence") or []): c["evidence"] = sorted({tg, *(e for e in c.get("evidence") or [] if isinstance(e, int) and 1 <= e <= len(L))})


def write(w, slots):
    HIDE = {"split", "topic"}; todo = {s["slot"]: s for s in slots}; err = {}
    for t in range(3):
        if not todo: return
        text = json.dumps([{k: v for k, v in s.items() if k not in HIDE} for s in todo.values()], ensure_ascii=False)
        if err: text += "\n\nA first version had these faults; write these slots again without them:\n" + "\n".join(f"{k}: {'; '.join(v[:6])}" for k, v in err.items() if k in todo)
        try: got = ask("claude-haiku-5-5", GUIDE[w], text, "medium")
        except Exception as e:
            print("call failed", str(e)[:160], flush=True); time.sleep(20 * (t + 1)); continue
        err = {}
        for a in got:
            s = todo.get(a.get("slot") if isinstance(a, dict) else None)
            if not s: continue
            try: f = list(faults(a, s))
            except Exception as e: f = [f"broken: {e!r}"]
            if f: err[s["slot"]] = f; continue
            with LOCK, (H / w / "written.jsonl").open("a", encoding="utf-8") as h: h.write(json.dumps(a, ensure_ascii=False) + "\n")
            del todo[s["slot"]]
    if todo: print("given up", {k: err.get(k, ["missing"])[:2] for k in todo}, flush=True)


def judge(w, blocks, name):
    todo = dict(blocks)
    for t in range(3):
        if not todo: return
        try: got = ask("claude-sonnet-5-6", JUDGE, (H / "always.txt").read_text(encoding="utf-8") + "\n\n" + "\n\n".join(todo.values()), "medium")
        except Exception as e:
            print("call failed", str(e)[:160], flush=True); time.sleep(20 * (t + 1)); continue
        for a in got:
            if isinstance(a, dict) and a.get("id") in todo and a.get("verdict") in ("flag", "review", "allow") and isinstance(a.get("natural"), (int, float)):
                with LOCK, (H / w / name).open("a", encoding="utf-8") as h: h.write(json.dumps(a, ensure_ascii=False) + "\n")
                del todo[a["id"]]
    if todo: print("not judged", len(todo), flush=True)


if __name__ == "__main__":
    mode, w = sys.argv[1:3]; t0 = time.time()
    if mode == "write":
        lim, workers = int(sys.argv[3]), int(sys.argv[4]); f = H / w / "written.jsonl"
        done = {json.loads(l)["slot"] for l in f.open(encoding="utf-8")} if f.exists() else set()
        S = [s for s in json.loads((H / w / "slots.json").read_text(encoding="utf-8"))[:lim] if s["slot"] not in done]
        jobs = [S[i:i + 8] for i in range(0, len(S), 8)]
        with ThreadPoolExecutor(workers) as ex: list(ex.map(lambda j: write(w, j), jobs))
        print(w, "written", sum(1 for _ in f.open()), "of", lim)
    else:
        workers, n = int(sys.argv[3]), sys.argv[4]; f = H / w / f"judged{n}.jsonl"
        done = {json.loads(l)["id"] for l in f.open(encoding="utf-8")} if f.exists() else set()
        B = [(i, b) for i, b in json.loads((H / w / f"blocks{n}.json").read_text(encoding="utf-8")) if i not in done]
        jobs = [B[i:i + 25] for i in range(0, len(B), 25)]
        with ThreadPoolExecutor(workers) as ex: list(ex.map(lambda j: judge(w, j, f.name), jobs))
        print(w, "judged", sum(1 for _ in f.open()) if f.exists() else 0)
    print({k: round(v, 3) for k, v in COST.items()}, round(time.time() - t0), "s")
