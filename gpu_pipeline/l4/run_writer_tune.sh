#!/usr/bin/env bash
# Allocate one L4 and collect experiment output until completion or the time cap.
set -euo pipefail
project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
out=${1:?Usage: run_writer_tune.sh OUT}
cap=${CAP:-5400}
interval=${POLL_INTERVAL:-60}
window=${WINDOW:-1800}
for seconds in "$cap" "$interval" "$window"; do
    [[ $seconds =~ ^[1-9][0-9]*$ ]] || exit 2
done
mkdir -p -- "$out"
out=$(cd "$out" && pwd)
scratch=$(mktemp -d)
session=${S:-writer-tune-${scratch##*.}}
remote="content/writer-tune-${scratch##*.}"
rm -f -- "$out/DONE" "$out/allocation.log"
active=
allocating=0
allocated=0
launched=0
final_pull=0

child() {
    local code=0
    "$@" &
    active=$!
    wait "$active" || code=$?
    active=
    return "$code"
}

allocate() {
    trap '' INT TERM
    export COLAB_CLI_ASSIGN_RETRIES=1 COLAB_CLI_RETRY_BACKOFF=2
    colab new --gpu L4 --session "$session" && touch "$scratch/allocated"
}

interrupt() {
    trap '' INT TERM
    if [[ -n $active ]]; then
        if (( allocating )); then
            # A request can succeed even after local cancellation. Let it return.
            wait "$active" || :
        else
            kill -TERM "$active" 2>/dev/null || :
            wait "$active" || :
        fi
    fi
    exit "$1"
}

transport() {
    local limit=$1
    shift
    child timeout --kill-after=1 "$limit" colab "$1" --session "$session" "${@:2}" >> "$out/colab.log" 2>&1
}

pull() {
    local name remaining end=$((SECONDS + $1))
    state=
    for name in status results.jsonl summary.md; do
        remaining=$((end - SECONDS))
        (( remaining > 0 )) || return 1
        rm -f -- "$scratch/$name"
        if [[ $name == status ]] && (( remaining > 10 )); then remaining=10; fi
        if transport "$remaining" download "$remote/$name" "$scratch/$name"; then
            if [[ $name == status ]]; then
                state=$(<"$scratch/$name")
            else
                # The journal can end in a partial line while the VM appends.
                cp -- "$scratch/$name" "$out/.$name.tmp" || return 1
                mv -f -- "$out/.$name.tmp" "$out/$name" || return 1
            fi
        elif [[ $name != status ]]; then
            return 1
        fi
    done
}

finish() {
    local code=$? stopped=0 error
    trap - EXIT
    trap '' INT TERM
    if (( launched && ! final_pull )); then pull 30 || :; fi
    if [[ -f $out/allocation.log && ! -f $scratch/allocated ]]; then
        # A transport error can hide a grant. Stop by name without another request.
        error=$(<"$out/allocation.log")
        case "${error,,}" in
            *"connection was lost"*|*readtimeout*|*"gateway timeout"*|*"bad gateway"*) allocated=1 ;;
        esac
    fi
    if (( allocated )) || [[ -f $scratch/allocated ]]; then
        for _ in 1 2 3; do
            if transport 30 stop; then stopped=1; break; fi
        done
        if (( ! stopped )); then
            printf 'Could not stop L4 session %s\n' "$session" >&2
            code=1
        fi
    fi
    rm -rf -- "$scratch"
    touch "$out/DONE"
    exit "$code"
}

trap finish EXIT
trap 'interrupt 130' INT
trap 'interrupt 143' TERM

source "$project/bundle_project.sh"
exclude=()
if [[ $out == "$project/"* ]]; then
    exclude+=(--exclude="./${out#"$project/"}")
fi
bundle_project "$project" "$scratch/project.tar.gz" "${exclude[@]}"
end=$((SECONDS + window))
while (( SECONDS < end )); do
    allocating=1
    if child allocate > "$out/allocation.log" 2>&1; then
        allocated=1
        allocating=0
        break
    fi
    allocating=0
    error=$(<"$out/allocation.log")
    case "${error,,}" in
        *"service unavailable"*|*"allocation refused"*|*toomanyassignments*|*"too many"*)
            child sleep "${GAP:-2}" ;;
        *) exit 4 ;;
    esac
done
(( allocated )) || exit 3
deadline=$((SECONDS + cap))

cat > "$scratch/launch.py" <<'PY'
import os
import subprocess
import sys
import tarfile
from pathlib import Path

content = Path(os.environ.get("ROTTIE_CONTENT_DIR", "/content"))
root = content / Path(os.environ["WRITER_TUNE_ROOT"]).name
root.mkdir()
project = root / "project"
project.mkdir()
with tarfile.open(root.with_suffix(".tar.gz")) as archive:
    archive.extractall(project, filter="data")
previous = root.with_suffix(".jsonl")
if previous.exists():
    previous.replace(root / "results.jsonl")
(root / "results.jsonl").touch()
(root / "summary.md").touch()
supervisor = """
import os
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
backend = root / "backend"
env = {**os.environ, "ROTTIE_BACKEND_DIR": str(backend)}
status = 1
try:
    subprocess.run(["bash", "run_g4_smoke.sh", str(root), "--backend-only"], env=env, check=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "huggingface_hub==1.27.0",
                    "jsonschema==4.26.0", "pyarrow", "langid"], check=True)
    server = next(path for path in backend.rglob("llama-server") if path.is_file() and os.access(path, os.X_OK))
    cudart = next(path for path in backend.rglob("libcudart.so.12") if path.is_file())
    env["LD_LIBRARY_PATH"] = ":".join(filter(None, [str(server.parent), str(cudart.parent),
                                                       str(backend), env.get("LD_LIBRARY_PATH")]))
    status = subprocess.call([sys.executable, "-u", "l4/writer_tune.py", "--llama-server",
                              str(server), "--output", str(root)], env=env)
finally:
    temporary = root / "status.tmp"
    temporary.write_text(str(status))
    temporary.replace(root / "status")
"""
with (root / "progress.log").open("w") as log:
    subprocess.Popen([sys.executable, "-c", supervisor, str(root)], cwd=project, stdout=log,
                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
PY

within_cap() {
    local remaining=$((deadline - SECONDS))
    (( remaining > 0 )) || return 124
    transport "$((remaining < 60 ? remaining : 60))" "$@"
}

within_cap upload "$scratch/project.tar.gz" "$remote.tar.gz"
if [[ -s $out/results.jsonl ]]; then
    within_cap upload "$out/results.jsonl" "$remote.jsonl"
fi
launched=1
# The launch may have reached the VM even if this connection drops. Poll the
# same runtime instead of starting another writer or allocating a second L4.
# launch.py refuses an existing directory, so repeating it cannot start two writers.
for _ in 1 2 3 4; do
    within_cap exec --timeout 60 --env "WRITER_TUNE_ROOT=$remote" --file "$scratch/launch.py" || :
    if within_cap download "$remote/summary.md" "$scratch/launched"; then break; fi
done
[[ -e $scratch/launched ]] || exit 1
lost=0
code=124
while (( SECONDS < deadline )); do
    next=$((SECONDS + interval))
    remaining=$((deadline - SECONDS))
    if pull "$((remaining < interval ? remaining : interval))"; then
        lost=0
        if [[ -n $state ]]; then
            final_pull=1
            if [[ $state == 0 ]]; then exit 0; fi
            transport 15 download "$remote/progress.log" "$out/progress.log" || :
            exit 1
        fi
    else
        lost=$((lost + 1))
        if (( lost == 10 )); then code=1; break; fi
    fi
    (( next <= deadline )) || next=$deadline
    if (( SECONDS < next )); then child sleep "$((next - SECONDS))"; fi
done
exit "$code"
