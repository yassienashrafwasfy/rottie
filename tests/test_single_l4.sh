#!/usr/bin/env bash
set -euo pipefail

project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/bin"

cat > "$scratch/bin/colab" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
command=$1
shift
printf '%s %s\n' "$command" "$*" >> "$STATE/events"
case "$command" in
    sessions)
        if [[ $SCENARIO == missing ]]; then echo pilot-other; else echo pilot; fi ;;
    stop) [[ $2 == pilot ]] ;;
    upload)
        [[ $2 == pilot ]]
        mkdir -p "$STATE/$(dirname "$4")"
        cp "$3" "$STATE/$4"
        if [[ $4 == *.tar.gz ]]; then
            tar -tzf "$3" > "$STATE/bundle"
            grep -Fxq './l4/batch_pilot.py' "$STATE/bundle"
            grep -Fxq './l4/preflight.py' "$STATE/bundle"
            if grep -Eq '(^\./run/|\.ipynb$|__pycache__)' "$STATE/bundle"; then exit 90; fi
            # Replace only the uploaded copy so the real detached launcher and backup run.
            mkdir "$STATE/unpack"
            tar -xzf "$3" -C "$STATE/unpack"
            cat > "$STATE/unpack/l4/preflight.py" <<'PY'
import argparse
import os
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--run-dir", required=True, type=Path)
parser.add_argument("--setup", action="store_true", required=True)
args = parser.parse_args()
failed = os.environ["SCENARIO"] == "vllm_preflight_fail"
(args.run_dir / "preflight.json").write_text('{"status":"FAIL"}\n' if failed else '{"status":"PASS"}\n')
if failed:
    (args.run_dir / "preflight_rejections.jsonl").write_text('{"model":"muse"}\n')
    logs = args.run_dir / "preflight-logs"
    (logs / "nested").mkdir(parents=True)
    (logs / "muse.server.log").write_text("fake server log\n")
    (logs / "nested" / "stderr.log").write_text("fake nested log\n")
print("fake preflight failed" if failed else "fake preflight passed", flush=True)
raise SystemExit(int(failed))
PY
            cat > "$STATE/unpack/l4/batch_pilot.py" <<'PY'
import argparse
import os
import sqlite3
import time
from pathlib import Path

parser = argparse.ArgumentParser()
for flag in ("schedule", "run-dir", "request-budget", "limit"):
    parser.add_argument(f"--{flag}", required=True)
parser.add_argument("--real-sample")
parser.add_argument("--backend", default="llama")
parser.add_argument("--reviewers")
args = parser.parse_args()
rows = len(Path(args.schedule).read_text().splitlines())
# The release family count follows the story kind shares, which the configs set.
assert (80000 < rows < 100000) if os.environ["SCENARIO"] == "release" else rows == 250
assert args.limit == "2"
if os.environ["SCENARIO"] == "vllm":
    assert args.backend == "vllm"
    assert Path(args.reviewers).read_text().strip() == '{"family": "muse"}'
    assert (Path(args.run_dir) / "preflight.json").read_text().strip() == '{"status":"PASS"}'
    (Path(args.run_dir) / "vllm_versions.json").write_text('{"vllm":"fake"}\n')
else:
    assert args.backend == "llama" and args.reviewers is None
if os.environ["SCENARIO"] == "real_sample":
    assert args.real_sample == "2" and args.request_budget == "49520"
    (Path(args.run_dir) / "real_reviewed.jsonl").write_text('{"id":"sample", "teacher_review": {}}\n')
else:
    assert args.real_sample is None and args.request_budget == "49500"
with sqlite3.connect(Path(args.run_dir) / "batch_state.sqlite") as db:
    db.execute("CREATE TABLE IF NOT EXISTS usage (requests INTEGER)")
    db.execute("INSERT INTO usage VALUES (1)")
(Path(args.run_dir) / "disputed.jsonl").write_text('{"id":"fixture"}\n')
print("fake progress", flush=True)
scenario = os.environ["SCENARIO"]
if scenario == "crash":
    raise RuntimeError("fake remote crash")
if scenario == "cap":
    time.sleep(30)
PY
            tar -czf "$STATE/$4" -C "$STATE/unpack" .
        fi ;;
    exec)
        [[ $2 == pilot ]]
        shift 4
        while [[ $1 == --env ]]; do
            if [[ $2 == ROTTIE_BATCH_ROOT=* ]]; then
                export "ROTTIE_BATCH_ROOT=$STATE/${2#*=}"
            else
                export "$2"
            fi
            shift 2
        done
        [[ $1 == --file ]]
        if [[ $SCENARIO == hanging && $ROTTIE_BATCH_ACTION == poll ]]; then
            exec /bin/sleep 300
        fi
        if [[ $SCENARIO == launch_retry && $ROTTIE_BATCH_ACTION == launch && ! -f $STATE/launch-dropped ]]; then
            touch "$STATE/launch-dropped"
            echo 'Connection was lost'
            exit 1
        fi
        python3 "$2" || :
        # Colab reports transport success even if remote Python failed.
        exit 0 ;;
    download)
        [[ $2 == pilot && $4 == *.tmp ]]
        cp "$STATE/$3" "$4" ;;
    *) exit 90 ;;
esac
FAKE
chmod +x "$scratch/bin/colab"
# Accelerate polling while preserving the shell's cap.
cat > "$scratch/bin/sleep" <<'FAKE'
#!/usr/bin/env bash
exec /bin/sleep .1
FAKE
chmod +x "$scratch/bin/sleep"
export PATH="$scratch/bin:$PATH"
unset KEEP_GPU KEEP_SESSION REQUEST_BUDGET RELEASE ONLY_KEYED BACKEND REVIEWERS_FILE
# Say which scenario failed and what the launcher printed.
trap 'echo "FAIL single-L4 ${SCENARIO:-setup} at line $LINENO"; tail -n 40 "${STATE:-$scratch}/console" 2>/dev/null || :' ERR

for scenario in success launch_retry cap missing crash release existing_plan real_sample keyed vllm vllm_preflight_fail; do
    export SCENARIO=$scenario STATE="$scratch/$scenario"
    mkdir -p "$STATE/out"
    release=0
    extra=()
    keyed=0
    backend=llama
    reviewers=
    case "$scenario" in
        release) release=1 ;;
        keyed) keyed=1 ;;
        real_sample) extra=(--real-sample 2) ;;
        vllm) backend=vllm
              reviewers="$STATE/reviewers.json"
              printf '%s\n' '{"family": "muse"}' > "$reviewers" ;;
        vllm_preflight_fail) backend=vllm ;;
        existing_plan)
            release=1
            cp "$scratch/success/out/pilot_plan.jsonl" "$STATE/out/pilot_plan.jsonl" ;;
    esac
    status=0
    keep_gpu=0
    if [[ $scenario == vllm ]]; then keep_gpu=1; fi
    # Only the cap scenario may run out of time. A few seconds is not enough on a busy machine.
    cap=60
    if [[ $scenario == cap ]]; then cap=10; fi
    KEEP_GPU=$keep_gpu RELEASE=$release ONLY_KEYED=$keyed BACKEND=$backend REVIEWERS_FILE=$reviewers bash "$project/l4/run_single_l4.sh" pilot "$STATE/out" "$cap" 2 "${extra[@]}" > "$STATE/console" 2>&1 || status=$?
    if [[ $scenario == release ]]; then
        [[ $status == 1 && ! -e $STATE/out/pilot_plan.jsonl ]]
        grep -q 'Extra wordings needed:' "$STATE/console"
        ! grep -q ROTTIE_BATCH_ACTION=launch "$STATE/events"
    elif [[ $scenario == missing ]]; then
        [[ $status == 75 ]]
        grep -q 'Session is missing' "$STATE/console"
    elif [[ $scenario == vllm_preflight_fail ]]; then
        [[ $status == 1 && ! -e $STATE/out/batch_state.sqlite ]]
        grep -Fxq 'fake preflight failed' "$STATE/out/progress.log"
        grep -Fxq '{"status":"FAIL"}' "$STATE/out/preflight.json"
        grep -Fxq '{"model":"muse"}' "$STATE/out/preflight_rejections.jsonl"
        grep -Fxq 'fake server log' "$STATE/out/preflight-logs/muse.server.log"
        grep -Fxq 'fake nested log' "$STATE/out/preflight-logs/nested/stderr.log"
    else
        if (( keep_gpu )); then
            if grep -q '^stop ' "$STATE/events"; then exit 1; fi
            grep -q 'ROTTIE_BATCH_ACTION=halt' "$STATE/events"
            grep -Fxq 'Kept session pilot' "$STATE/console"
        else
            grep -Fxq 'stop --session pilot' "$STATE/events"
        fi
        grep -Fxq 'fake progress' "$STATE/out/progress.log"
        grep -q 'Families processed: 0' "$STATE/out/quality.md"
        grep -Fxq '{"id":"fixture"}' "$STATE/out/disputed.jsonl"
        case "$scenario" in
            success|release|existing_plan|keyed) [[ $status == 0 && ! -e $STATE/out/batch_state.sqlite ]] ;;
            real_sample) [[ $status == 0 && -s $STATE/out/real_reviewed.jsonl ]] ;;
            vllm) [[ $status == 0 ]]
                  grep -Fxq '{"status":"PASS"}' "$STATE/out/preflight.json"
                  grep -Fxq '{"vllm":"fake"}' "$STATE/out/vllm_versions.json" ;;
            launch_retry) [[ $status == 0 && $(grep -c ROTTIE_BATCH_ACTION=launch "$STATE/events") == 2 ]] ;;
            cap) [[ $status == 124 && -s $STATE/out/batch_state.sqlite ]]
                 grep -q 'time cap' "$STATE/console"
                 kill -- "-$(cat "$STATE"/content/rottie-single-*/run/pid)" 2>/dev/null || : ;;
            crash) [[ $status == 1 && -s $STATE/out/batch_state.sqlite ]]
                   grep -q 'fake remote crash' "$STATE/out/progress.log" ;;
        esac
    fi
    if [[ $scenario == keyed ]]; then
        python3 - "$project" "$STATE/out/pilot_plan.jsonl" <<'PYTHON'
import json
from pathlib import Path
import sys
keys = {item["id"] for item in json.loads((Path(sys.argv[1]) / "configs/key_messages.json").read_text())["items"]}
rows = [json.loads(line) for line in Path(sys.argv[2]).read_text().splitlines()]
assert rows and all(row["mechanism_id"] in keys and row["language"] == "english" for row in rows)
PYTHON
    fi
    printf 'PASS single-L4 %s\n' "$scenario"
done

# Direct Popen lets Bash receive SIGINT even when this suite has no job control.
python3 - "$project" "$scratch" <<'PY'
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

project, scratch = map(Path, sys.argv[1:])
for sig in (signal.SIGTERM, signal.SIGINT):
    state = scratch / sig.name
    state.mkdir()
    env = dict(os.environ, STATE=str(state), SCENARIO="hanging", KEEP_SESSION="1",
               PS4="+${FUNCNAME[0]:-main}:${LINENO} ")
    with (state / "console").open("w") as console:
        # -x puts the launcher's last commands in the console for the failure message.
        proc = subprocess.Popen(["bash", "-x", project / "l4/run_single_l4.sh", "pilot",
                                 state / "out", "240", "2"], env=env, stdout=console, stderr=console)
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                events = state / "events"
                if events.exists() and "ROTTIE_BATCH_ACTION=poll" in events.read_text():
                    break
                assert proc.poll() is None
                time.sleep(.05)
            else:
                raise AssertionError("Fake exec never started")
            began = time.monotonic()
            proc.send_signal(sig)
            code = proc.wait(timeout=60)
            log = state / "out/colab.log"
            assert code == 128 + sig, (
                f"{sig.name}: launcher exited {code}, expected {128 + sig}\n"
                f"console:\n{(state / 'console').read_text()[-6000:]}\n"
                f"colab.log:\n{log.read_text()[-3000:] if log.exists() else '(none)'}\n"
                f"events:\n{events.read_text()}")
            lines = events.read_text().splitlines()
            assert lines.count("stop --session pilot") == 1, lines
            polls = [line for line in lines if "ROTTIE_BATCH_ACTION=poll" in line]
            assert len(polls) == 2 and "--timeout 30" in polls[-1], polls
            print(f"PASS single-L4 {sig.name} with hanging exec ({time.monotonic() - began:.1f}s)")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
PY
