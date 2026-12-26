#!/usr/bin/env bash
# Run l4/speed_bench.py detached on an existing Colab session and poll it with short execs.
# The session is never stopped, and no exec runs longer than a minute, because a long exec blocks the shared kernel.
# Usage: run_speed_bench.sh SESSION OUT_DIR
# Environment: FAMILIES (default run/stories-20261220-n/families.jsonl), REQUESTS (a prebuilt requests.json),
#              BUDGET_SECONDS (default 1500), POLL_SECONDS (default 30), PYTHON (default python3),
#              BACKEND (llama by default or vllm), ONLY (comma-separated configuration names to run, default all).
# Re-running with the same OUT_DIR resumes: finished configurations are not repeated.
set -euo pipefail

session=${1:?Usage: run_speed_bench.sh SESSION OUT_DIR}
out=${2:?Provide OUT_DIR}
budget=${BUDGET_SECONDS:-1500}
poll_seconds=${POLL_SECONDS:-30}
python=${PYTHON:-python3}
backend=${BACKEND:-llama}
if [[ $backend != llama && $backend != vllm ]]; then
    echo 'BACKEND must be llama or vllm' >&2
    exit 2
fi
if [[ ! $session =~ ^[a-zA-Z0-9_-]+$ || ! $budget =~ ^[1-9][0-9]*$ || ! $poll_seconds =~ ^[1-9][0-9]*$ ]]; then
    echo 'Provide a session name; BUDGET_SECONDS and POLL_SECONDS must be positive integers' >&2
    exit 2
fi
project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
families=${FAMILIES:-$project/run/stories-20261220-n/families.jsonl}
scratch=
launched=0
halted=0
active=

run_interruptibly() {
    local status=0
    "$@" &
    active=$!
    wait "$active" || status=$?
    active=
    return "$status"
}

interrupt() {
    if [[ -n $active ]]; then kill -TERM "$active" 2>/dev/null || :; fi
    exit "$1"
}

# Closing the benchmark closes its llama-servers. The session itself stays.
halt() {
    if (( launched && ! halted )); then
        halted=1
        remote_exec halt 45 || :
    fi
}

cleanup() {
    local status=$?
    trap - EXIT
    halt
    if [[ -n $scratch ]]; then rm -rf -- "$scratch"; fi
    exit "$status"
}
trap cleanup EXIT
trap 'interrupt 130' INT
trap 'interrupt 143' TERM

mkdir -p -- "$out"
out=$(cd "$out" && pwd)
scratch=$(mktemp -d)
run_interruptibly timeout --kill-after=1 30 colab sessions > "$scratch/sessions" || exit 75
if ! grep -Eq -- "(^|[^[:alnum:]_-])$session([^[:alnum:]_-]|$)" "$scratch/sessions"; then
    printf 'Session is missing from colab sessions: %s\n' "$session" >&2
    exit 75
fi

# The requests come from finished families, so the same prompts and options reach every configuration.
if [[ -n ${REQUESTS:-} ]]; then
    cp -- "$REQUESTS" "$out/requests.json"
elif [[ ! -s $out/requests.json ]]; then
    "$python" "$project/l4/speed_bench.py" build --families "$families" --out "$out/requests.json"
fi

remote="content/rottie-speed-${scratch##*.}"
cat > "$scratch/remote.py" <<'PY'
import os
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path

content = Path(os.environ.get("ROTTIE_CONTENT_DIR", "/content"))
remote = Path(os.environ["ROTTIE_SPEED_ROOT"])
root = remote if remote.is_absolute() else content / remote.name
run = root / "run"
action = os.environ["ROTTIE_SPEED_ACTION"]
if action == "launch":
    run.mkdir(parents=True)
    project = root / "project"
    project.mkdir()
    with tarfile.open(root.with_suffix(".tar.gz")) as archive:
        archive.extractall(project, filter="data")
    Path(f"{root}-requests.json").replace(run / "requests.json")
    previous = Path(f"{root}-results.json")
    if previous.exists():
        previous.replace(run / "results.json")
    check = subprocess.run([sys.executable, "l4/speed_bench.py", "preflight"], cwd=project,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30)
    if check.returncode:
        print("ROTTIE_SPEED_REFUSED", check.stdout.strip(), flush=True)
        sys.exit(0)
    command = [sys.executable, "-u", "l4/speed_bench.py", "run", "--requests", str(run / "requests.json"),
               "--out", str(run), "--budget-seconds", os.environ["ROTTIE_SPEED_BUDGET"], "--backend", os.environ["ROTTIE_SPEED_BACKEND"]]
    if os.environ.get("ROTTIE_SPEED_ONLY"):
        command += ["--only", os.environ["ROTTIE_SPEED_ONLY"]]
    supervisor = """
import subprocess, sys
from pathlib import Path
run = Path(sys.argv[1])
try:
    code = subprocess.call(sys.argv[2:])
except BaseException:
    code = 1
    raise
finally:
    (run / 'status.tmp').write_text(str(code))
    (run / 'status.tmp').replace(run / 'status')
"""
    with (run / "progress.log").open("w") as log:
        process = subprocess.Popen([sys.executable, "-c", supervisor, str(run), *command],
                                   cwd=project, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
    (run / "pid").write_text(str(process.pid))
    print("ROTTIE_SPEED_STARTED", flush=True)
elif action == "halt":
    try:
        os.killpg(int((run / "pid").read_text()), signal.SIGTERM)
    except (FileNotFoundError, ProcessLookupError):
        pass
    time.sleep(8)
    try:
        os.killpg(int((run / "pid").read_text()), signal.SIGKILL)
    except (FileNotFoundError, ProcessLookupError):
        pass
    # vLLM writes its PID before the server passes its health check.
    pids = set()
    for path in (run / "servers.pids", *run.glob("vllm-*.pid")):
        try:
            pids.update(path.read_text().split())
        except FileNotFoundError:
            pass
    for pid in pids:
        try:
            os.killpg(int(pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    print("ROTTIE_SPEED_HALTED", flush=True)
elif action == "poll":
    if not run.is_dir():
        print("ROTTIE_SPEED_MISSING", flush=True)
        sys.exit(0)
    status = run / "status"
    if status.exists():
        state = "FINISHED" if status.read_text() == "0" else "CRASHED"
    else:
        try:
            stat = Path(f"/proc/{(run / 'pid').read_text()}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except (FileNotFoundError, ProcessLookupError):
            stat = "Z"
        state = "CRASHED" if stat == "Z" else "RUNNING"
    for name in ("results.json", "table.txt", "progress.log"):
        if (run / name).is_file():
            print(f"ROTTIE_SPEED_FILE {name}", flush=True)
    lines = (run / "progress.log").read_text(errors="replace").splitlines() if (run / "progress.log").exists() else []
    print("ROTTIE_SPEED_LAST", " | ".join(lines[-2:])[:300], flush=True)
    print(f"ROTTIE_SPEED_{state}", flush=True)
PY

# Every exec is short. A configuration that takes minutes runs in the detached process, not in an exec.
exec_count=0
remote_result=
state=
remote_exec() {
    local output="$scratch/remote-$1-$((++exec_count))"
    run_interruptibly timeout --kill-after=1 "$2" colab exec --session "$session" --timeout "$2" \
        --env "ROTTIE_SPEED_ROOT=$remote" --env "ROTTIE_SPEED_ACTION=$1" --env "ROTTIE_SPEED_BUDGET=$budget" --env "ROTTIE_SPEED_ONLY=${ONLY:-}" --env "ROTTIE_SPEED_BACKEND=$backend" \
        --file "$scratch/remote.py" > "$output" 2>&1 || :
    remote_result=$(<"$output")
    printf '%s\n' "$remote_result" >> "$out/colab.log"
}

pull() {
    local name
    state=
    remote_exec poll 45
    if grep -Fxq ROTTIE_SPEED_MISSING <<< "$remote_result"; then state=missing; return 1; fi
    for name in results.json table.txt progress.log; do
        if grep -Fxq "ROTTIE_SPEED_FILE $name" <<< "$remote_result"; then
            rm -f -- "$out/.$name.tmp"
            run_interruptibly timeout --kill-after=1 60 colab download --session "$session" \
                "$remote/run/$name" "$out/.$name.tmp" >> "$out/colab.log" 2>&1 || continue
            mv -f -- "$out/.$name.tmp" "$out/$name"
        fi
    done
    if grep -Fxq ROTTIE_SPEED_FINISHED <<< "$remote_result"; then state=finished
    elif grep -Fxq ROTTIE_SPEED_CRASHED <<< "$remote_result"; then state=crashed
    elif grep -Fxq ROTTIE_SPEED_RUNNING <<< "$remote_result"; then state=running
    else return 1; fi
}

upload() {
    run_interruptibly timeout --kill-after=1 120 colab upload --session "$session" "$1" "$2" || exit 75
}
# g4_servers.py imports offline.py, which pulls in most of the project, so ship the whole project like the other launchers do.
source "$project/bundle_project.sh"
bundle_project "$project" "$scratch/bench.tar.gz"
upload "$scratch/bench.tar.gz" "$remote.tar.gz"
upload "$out/requests.json" "$remote-requests.json"
if [[ -s $out/results.json ]]; then upload "$out/results.json" "$remote-results.json"; fi

launched=1
confirmed=0
for _ in 1 2 3; do
    remote_exec launch 60
    if grep -Fxq ROTTIE_SPEED_STARTED <<< "$remote_result"; then confirmed=1; break; fi
    if grep -Fq ROTTIE_SPEED_REFUSED <<< "$remote_result"; then
        launched=0
        printf 'Benchmark refused to start: %s\n' "$(grep -A3 ROTTIE_SPEED_REFUSED <<< "$remote_result")" >&2
        exit 2
    fi
    # A lost launch reply: if the run exists it is already going.
    if pull; then confirmed=1; break; fi
done
if (( ! confirmed )); then
    echo 'Benchmark launch could not be confirmed. See colab.log' >&2
    exit 75
fi

# The benchmark stops itself at BUDGET_SECONDS. The margin covers loading and the last results.
deadline=$((SECONDS + budget + 420))
status=124
lost=0
while (( SECONDS < deadline )); do
    if pull; then
        lost=0
        case $state in
            finished) status=0; break ;;
            crashed) status=1; break ;;
        esac
    else
        ((lost+=1))
        if [[ $state == missing ]] || (( lost == 10 )); then status=75; break; fi
    fi
    run_interruptibly sleep "$poll_seconds"
done
if [[ $state != finished ]]; then halt; fi
# One last pull, so the table is complete even after a halt.
pull || :
if [[ -f $out/table.txt ]]; then
    cat -- "$out/table.txt"
fi
case $status in
    124) echo 'Benchmark passed its time limit and was halted' >&2 ;;
    1) echo 'Benchmark crashed. See progress.log' >&2 ;;
    75) echo 'Lost contact with Colab. Run again with the same OUT_DIR to resume' >&2 ;;
esac
exit "$status"
