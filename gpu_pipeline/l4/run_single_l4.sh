#!/usr/bin/env bash
set -euo pipefail

session=${1:?Usage: run_single_l4.sh SESSION OUT_DIR CAP_SECONDS [LIMIT]}
out=${2:?Provide OUT_DIR}
cap=${3:?Provide CAP_SECONDS}
limit=${4:-}
if [[ $limit == --real-sample ]]; then
    limit=
    shift 3
else
    shift "$(( $# >= 4 ? 4 : 3 ))"
fi
backend=${BACKEND:-llama}
if [[ $backend != llama && $backend != vllm ]]; then
    echo 'BACKEND must be llama or vllm' >&2
    exit 2
fi
real_sample=
if (( $# )); then
    [[ $# == 2 && $1 == --real-sample && $2 =~ ^[1-9][0-9]*$ ]] || exit 2
    real_sample=$2
fi
if [[ ! $session =~ ^[a-zA-Z0-9_-]+$ || ! $cap =~ ^[1-9][0-9]*$ || ( -n $limit && ! $limit =~ ^[1-9][0-9]*$ ) ]]; then
    echo 'Provide a session name and positive integers for CAP_SECONDS and LIMIT' >&2
    exit 2
fi
project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
scratch=
launched=0
clean=0
pulled=0
active=
interrupted=0
cleaning=0

# Waiting on a background command lets Bash dispatch TERM and INT immediately.
run_interruptibly() {
    local status=0
    "$@" &
    active=$!
    wait "$active" || status=$?
    active=
    return "$status"
}

interrupt() {
    interrupted=$1
    if [[ -n $active ]]; then
        kill -TERM "$active" 2>/dev/null || :
    fi
    if (( ! cleaning )); then exit "$1"; fi
}

stop_session() {
    # KEEP_GPU keeps a scarce GPU for the next run: end only our batch on it.
    if [[ ${KEEP_GPU:-0} == 1 ]]; then
        if (( launched )); then
            timeout --kill-after=1 60 colab exec --session "$session" --timeout 60 \
                --env "ROTTIE_BATCH_ROOT=$remote" --env "ROTTIE_BATCH_ACTION=halt" \
                --file "$scratch/remote.py" >> "$out/colab.log" 2>&1 || :
        fi
        echo "Kept session $session" >&2
        return 0
    fi
    # Return with a status: a bare return inside a trap can report the status from before the trap.
    if (( interrupted )); then
        timeout --signal=KILL 30 colab stop --session "$session"
        return "$?"
    fi
    for _ in 1 2 3; do
        if run_interruptibly timeout --kill-after=1 30 colab stop --session "$session"; then
            return 0
        fi
        if (( interrupted )); then
            timeout --signal=KILL 30 colab stop --session "$session"
            return "$?"
        fi
    done
    echo "Could not stop session $session after three tries" >&2
    return 1
}

cleanup() {
    local status=$?
    trap - EXIT
    cleaning=1
    if (( launched && ! pulled )); then
        pulled=1
        pull 30 || :
    fi
    if [[ ${KEEP_SESSION:-0} == 1 ]] && (( clean && ! interrupted )); then
        local result
        remote_exec clear 30
        result=$remote_result
        if (( interrupted )) || ! grep -Fxq ROTTIE_BATCH_CLEARED <<< "$result"; then
            stop_session || status=1
        fi
    else
        stop_session || { if (( status != 75 )); then status=1; fi; }
    fi
    if (( clean )) && [[ ${KEEP_STATE:-0} != 1 ]]; then
        rm -f -- "$out/batch_state.sqlite" || status=1
    fi
    if [[ -f $out/families.jsonl ]]; then
        python3 "$project/report_pilot.py" --allow-partial "$out/families.jsonl" "$out/quality.md" || status=1
    fi
    if [[ -n $scratch ]]; then
        rm -rf -- "$scratch"
    fi
    if (( interrupted && status != 1 )); then status=$interrupted; fi
    exit "$status"
}
trap cleanup EXIT
trap 'interrupt 130' INT
trap 'interrupt 143' TERM

mkdir -p -- "$out"
out=$(cd "$out" && pwd)
scratch=$(mktemp -d)
run_interruptibly timeout --kill-after=1 30 colab sessions > "$scratch/sessions" || exit 75
listing=$(<"$scratch/sessions")
if ! grep -Eq -- "(^|[^[:alnum:]_-])$session([^[:alnum:]_-]|$)" <<< "$listing"; then
    printf 'Session is missing from colab sessions: %s\n' "$session" >&2
    exit 75
fi

remote="content/rottie-single-${scratch##*.}"
cat > "$scratch/remote.py" <<'PY'
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from contextlib import closing
from fcntl import LOCK_EX, flock
from pathlib import Path

content = Path(os.environ.get("ROTTIE_CONTENT_DIR", "/content"))
remote = Path(os.environ["ROTTIE_BATCH_ROOT"])
root = remote if remote.is_absolute() else content / remote.name
run = root / "run"
action = os.environ["ROTTIE_BATCH_ACTION"]
if action == "launch":
    run.mkdir(parents=True)
    project = root / "project"
    project.mkdir()
    with tarfile.open(root.with_suffix(".tar.gz")) as archive:
        archive.extractall(project, filter="data")
    for name in ("families.jsonl", "disputed.jsonl", "batch_state.sqlite", "real_input.jsonl", "real_reviewed.jsonl", "real_sample.sqlite"):
        upload = Path(f"{root}-{name}")
        if upload.exists():
            upload.replace(run / name)
    (run / "families.jsonl").touch()
    command = [sys.executable, "-u", "l4/batch_pilot.py", "--schedule", f"{root}-plan.jsonl",
               "--run-dir", str(run), "--request-budget", os.environ["ROTTIE_BATCH_BUDGET"]]
    if os.environ.get("BACKEND") == "vllm":
        command.extend(("--backend", "vllm"))
    reviewers = Path(f"{root}-reviewers.json")
    if reviewers.is_file():
        command.extend(("--reviewers", str(reviewers)))
    if limit := os.environ["ROTTIE_BATCH_LIMIT"]:
        command.extend(("--limit", limit))
    if sample := os.environ.get("ROTTIE_BATCH_REAL_SAMPLE"):
        command.extend(("--real-sample", sample))
    supervisor = """
import subprocess, sys
from pathlib import Path
run = Path(sys.argv[1])
try:
    command = sys.argv[2:]
    code = 0
    if "--backend" in command and command[command.index("--backend") + 1] == "vllm":
        code = subprocess.call([sys.executable, "-u", "l4/preflight.py", "--setup", "--run-dir", str(run)])
    if code == 0:
        code = subprocess.call(command)
except BaseException:
    code = 1
    raise
finally:
    temporary = run / 'status.tmp'
    temporary.write_text(str(code))
    temporary.replace(run / 'status')
"""
    with (run / "progress.log").open("w") as log:
        process = subprocess.Popen([sys.executable, "-c", supervisor, str(run), *command],
                                   cwd=project, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
    (run / "pid").write_text(str(process.pid))
    print("ROTTIE_BATCH_STARTED", flush=True)
elif action == "halt":
    import signal
    import time
    groups = []
    for pid_file in (run / "pid", run / "vllm.pid", *run.glob("vllm-*.pid"),
                     *(run / "preflight-logs").glob("vllm-*.pid")):
        try:
            pid = int(pid_file.read_text())
            os.killpg(pid, signal.SIGTERM)
            groups.append(pid)
        except (FileNotFoundError, ProcessLookupError):
            pass
    if groups:
        time.sleep(5)
    for pid in groups:
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    print("ROTTIE_BATCH_HALTED", flush=True)
elif action == "clear":
    for previous in root.glob("snapshot-*"):
        shutil.rmtree(previous)
    print("ROTTIE_BATCH_CLEARED", flush=True)
elif action == "poll":
    if not run.is_dir():
        print("ROTTIE_BATCH_MISSING", flush=True)
        sys.exit(0)
    # Read status before copying so a finished marker implies a final snapshot.
    status = run / "status"
    stat = None
    if not status.exists():
        try:
            pid = (run / "pid").read_text()
            stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except (FileNotFoundError, ProcessLookupError):
            stat = "Z"
    if status.exists():
        state = "FINISHED" if status.read_text() == "0" else "CRASHED"
    else:
        state = "CRASHED" if stat == "Z" else "RUNNING"

    snapshot = root / os.environ["ROTTIE_BATCH_SNAPSHOT"]
    for previous in root.glob("snapshot-*"):
        shutil.rmtree(previous)
    snapshot.mkdir()
    with (run / "checkpoint.lock").open("a") as lock:
        flock(lock, LOCK_EX)
        shutil.copyfile(run / "families.jsonl", snapshot / "families.jsonl")
        if (run / "disputed.jsonl").is_file():
            shutil.copyfile(run / "disputed.jsonl", snapshot / "disputed.jsonl")
            print("ROTTIE_BATCH_FILE disputed.jsonl", flush=True)
        db = run / "batch_state.sqlite"
        if db.exists():
            with closing(sqlite3.connect(db, timeout=30)) as source:
                # The initial database can exist before schema creation commits.
                if source.execute("SELECT 1 FROM sqlite_master WHERE name='usage'").fetchone():
                    with closing(sqlite3.connect(snapshot / db.name)) as target:
                        source.backup(target)
                    print("ROTTIE_BATCH_DB", flush=True)
    for name in ("real_input.jsonl", "real_reviewed.jsonl", "real_sample.sqlite", "vllm_versions.json",
                 "preflight.json", "preflight_rejections.jsonl"):
        if (run / name).is_file():
            if name.endswith(".sqlite"):
                with closing(sqlite3.connect(run / name, timeout=30)) as source:
                    with closing(sqlite3.connect(snapshot / name)) as target:
                        source.backup(target)
            else:
                shutil.copyfile(run / name, snapshot / name)
            print(f"ROTTIE_BATCH_FILE {name}", flush=True)
    logs = run / "preflight-logs"
    if state == "CRASHED" and logs.is_dir():
        with tarfile.open(snapshot / "preflight-logs.tar.gz", "w:gz") as archive:
            archive.add(logs, arcname=logs.name)
        print("ROTTIE_BATCH_FILE preflight-logs.tar.gz", flush=True)
    shutil.copyfile(run / "progress.log", snapshot / "progress.log")
    print(f"ROTTIE_BATCH_{state}", flush=True)
PY

remote_exec() {
    local output="$scratch/remote-$1-$poll_id"
    run_interruptibly timeout --kill-after=1 "$2" colab exec --session "$session" --timeout "$2" \
        --env "ROTTIE_BATCH_ROOT=$remote" --env "ROTTIE_BATCH_ACTION=$1" \
        --env "ROTTIE_BATCH_SNAPSHOT=snapshot-$poll_id" --env "BACKEND=$backend" \
        --env "ROTTIE_BATCH_LIMIT=$limit" --env "ROTTIE_BATCH_REAL_SAMPLE=$real_sample" \
        --env "ROTTIE_BATCH_BUDGET=${REQUEST_BUDGET:-$((49500 + 10 * ${real_sample:-0}))}" \
        --file "$scratch/remote.py" > "$output" 2>&1 || :
    remote_result=$(<"$output")
    printf '%s\n' "$remote_result" >> "$out/colab.log"
}

poll_id=0
state=
pull() {
    local result name remaining evidence_failed=0 timeout_seconds=$1 end=$((SECONDS + $1))
    local -a files
    ((poll_id+=1))
    state=
    remote_exec poll "$timeout_seconds"
    result=$remote_result
    if grep -Fxq ROTTIE_BATCH_MISSING <<< "$result"; then
        state=missing
        return 1
    elif grep -Fxq ROTTIE_BATCH_FINISHED <<< "$result"; then
        state=finished
    elif grep -Fxq ROTTIE_BATCH_CRASHED <<< "$result"; then
        state=crashed
    elif grep -Fxq ROTTIE_BATCH_RUNNING <<< "$result"; then
        state=running
    else
        return 1
    fi
    # Keep failed preflight evidence even when another checkpoint file cannot be downloaded.
    if [[ $state == crashed ]]; then
        for name in preflight_rejections.jsonl preflight-logs.tar.gz; do
            if ! grep -Fxq "ROTTIE_BATCH_FILE $name" <<< "$result"; then
                continue
            fi
            remaining=$((end - SECONDS))
            if (( remaining <= 0 )) ||
                ! run_interruptibly timeout --kill-after=1 "$remaining" colab download --session "$session" \
                    "$remote/snapshot-$poll_id/$name" "$scratch/.$name.tmp" >> "$out/colab.log" 2>&1; then
                evidence_failed=1
                continue
            fi
            if [[ $name == preflight-logs.tar.gz ]]; then
                python3 -m tarfile --filter data -e "$scratch/.$name.tmp" "$out" || evidence_failed=1
            else
                mv -f -- "$scratch/.$name.tmp" "$out/$name" || evidence_failed=1
            fi
        done
        if (( evidence_failed )); then
            echo 'Could not retrieve all preflight evidence. See colab.log' >&2
            return 1
        fi
    fi
    files=(families.jsonl progress.log)
    if grep -Fxq ROTTIE_BATCH_DB <<< "$result"; then
        files+=(batch_state.sqlite)
    fi
    for name in disputed.jsonl real_input.jsonl real_reviewed.jsonl real_sample.sqlite vllm_versions.json preflight.json preflight_rejections.jsonl; do
        if [[ $state == crashed && $name == preflight_rejections.jsonl ]]; then continue; fi
        if grep -Fxq "ROTTIE_BATCH_FILE $name" <<< "$result"; then files+=("$name"); fi
    done
    for name in "${files[@]}"; do
        rm -f -- "$out/.$name.tmp"
        remaining=$((end - SECONDS))
        (( remaining > 0 )) || return 1
        run_interruptibly timeout --kill-after=1 "$remaining" colab download --session "$session" \
            "$remote/snapshot-$poll_id/$name" "$out/.$name.tmp" >> "$out/colab.log" 2>&1 || return 1
    done
    # Install output first. The runner reconciles a newer output with an older DB on resume.
    for name in "${files[@]}"; do
        mv -f -- "$out/.$name.tmp" "$out/$name" || return 1
    done
    if [[ $state == finished ]]; then clean=1; fi
}

upload() {
    run_interruptibly timeout --kill-after=1 120 colab upload --session "$session" "$1" "$2" || exit 75
}
source "$project/bundle_project.sh"
exclude=()
if [[ $out == "$project/"* ]]; then
    exclude+=(--exclude="./${out#"$project/"}")
fi
bundle_project "$project" "$scratch/project.tar.gz" "${exclude[@]}"
upload "$scratch/project.tar.gz" "$remote.tar.gz"
if [[ ! -f $out/pilot_plan.jsonl ]]; then
    plan_options=(--seed 314)
    if [[ ${QUALITY_PREFIX:-0} == 1 ]]; then
        plan_options+=(--quality-prefix)
    fi
    if [[ ${RELEASE:-0} == 1 ]]; then
        plan_options+=(--release)
    fi
    if [[ ${ONLY_KEYED:-0} == 1 ]]; then
        plan_options+=(--only-keyed)
    fi
    python3 "$project/plan_pilot.py" "${plan_options[@]}" "$scratch/pilot_plan.jsonl"
    mv -- "$scratch/pilot_plan.jsonl" "$out/pilot_plan.jsonl"
fi
upload "$out/pilot_plan.jsonl" "$remote-plan.jsonl"
if [[ -n ${REVIEWERS_FILE:-} ]]; then
    upload "$REVIEWERS_FILE" "$remote-reviewers.json"
fi
for name in families.jsonl disputed.jsonl batch_state.sqlite real_input.jsonl real_reviewed.jsonl real_sample.sqlite; do
    if [[ -f $out/$name ]]; then
        upload "$out/$name" "$remote-$name"
    fi
done
touch "$out/families.jsonl"
launched=1
deadline=$((SECONDS + cap))
confirmed=0
# Keep the same remote directory across retries. mkdir refuses a duplicate launch.
for _ in 1 2 3 4; do
    remaining=$((deadline - SECONDS))
    (( remaining > 0 )) || break
    remote_exec launch "$((remaining < 60 ? remaining : 60))"
    if grep -Fxq ROTTIE_BATCH_STARTED <<< "$remote_result"; then
        confirmed=1
        break
    fi
    remaining=$((deadline - SECONDS))
    (( remaining > 0 )) || break
    if pull "$((remaining < 30 ? remaining : 30))"; then
        confirmed=1
        break
    fi
done
if (( ! confirmed )); then
    echo 'Remote pilot launch could not be confirmed. See colab.log' >&2
    exit 75
fi

lost=0
status=124
while (( SECONDS < deadline )); do
    remaining=$((deadline - SECONDS))
    if pull "$((remaining < 60 ? remaining : 60))"; then
        lost=0
        case $state in
            finished) status=0; break ;;
            crashed) status=1; break ;;
        esac
    else
        ((lost+=1))
        if [[ $state == missing ]] || (( lost == 10 )); then
            status=75
            break
        fi
    fi
    remaining=$((deadline - SECONDS))
    if (( remaining > 0 )); then
        run_interruptibly sleep "$((remaining < 60 ? remaining : 60))"
    fi
done
if pull 30; then
    pulled=1
    case $state in
        finished) status=0 ;;
        crashed) status=1 ;;
    esac
fi
case $status in
    124) echo 'Pilot reached the time cap' >&2 ;;
    1) echo 'Pilot crashed. See progress.log and colab.log' >&2 ;;
    75) echo 'Pilot lost contact with Colab. Local checkpoints are available for resume' >&2 ;;
esac
exit "$status"
