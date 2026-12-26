#!/usr/bin/env bash
set -euo pipefail

project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/bin"
cat > "$scratch/bin/colab" <<'FAKE'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$EVENTS"
state=$EVENTS.gpu
case $1 in
    new)
        if [[ $3 == G4 && ${UNAVAILABLE:-0} == 1 ]]; then
            echo 'Service unavailable'
            exit 1
        fi
        if [[ $3 == G4 && ${LATE:-0} == 1 ]]; then
            trap 'echo G4 > "$state"; exit' TERM
            while :; do sleep .1; done
        fi
        echo "$3" > "$state"
        ;;
    sessions)
        if [[ -s $state ]]; then
            echo "[rottie-l4-pilot] endpoint | Hardware: $(cat "$state") | Variant: GPU"
        else
            echo '[colab] No active sessions found on server.'
        fi
        ;;
    usage) echo "Usage rate: ${RATE:-6.00}/hr" ;;
    stop) rm -f "$state" ;;
esac
FAKE
cat > "$scratch/smoke" <<'FAKE'
#!/usr/bin/env bash
if [[ $3 == --prepare-pilot ]]; then
    touch "$2/backend-installed"
    exit 0
fi
printf '%s\n' '{"valid_fixed_target":true,"valid_responses":9,"correct_verdicts":7}' > "$2/$3.json"
FAKE
cat > "$scratch/single" <<'FAKE'
#!/usr/bin/env bash
set -eu
printf '%s %s\n' "$3" "$4" >> "$2/limits"
if (( $# == 6 )); then printf '%s %s\n' "$5" "$6" > "$2/real-option"; fi
if [[ ${DROP:-0} == 1 ]]; then
    if [[ ! -e $2/batch_state.sqlite ]]; then
        printf 'checkpoint\n' > "$2/batch_state.sqlite"
        exit 75
    fi
    [[ $(<"$2/batch_state.sqlite") == checkpoint && $KEEP_STATE == 1 ]]
fi
for i in {1..6}; do
    printf '{"family_id":"%s","teacher_review":{"sexualizes_minor":false}}\n' "$i"
done > "$2/families.jsonl"
if [[ ${HANG:-0} == 1 ]]; then
    trap 'touch "$2/forwarded"; exit 143' TERM
    touch "$2/waiting"
    while [[ -e $EVENTS.gpu ]]; do sleep .1; done
fi
FAKE
real_python=$(command -v python3)
cat > "$scratch/bin/python3" <<'FAKE'
#!/usr/bin/env bash
if [[ $1 == */report_pilot.py ]]; then
    exit 0
fi
if [[ $1 == */publish_batches.py ]]; then
    [[ $# == 4 && $2 == */families.jsonl && $3 == */publish_state && $4 == --publish ]] || exit 90
    printf '%s\n' "$2" >> "$PUBLISH_CALLS"
    exit 1
fi
exec "$REAL_PYTHON" "$@"
FAKE
chmod +x "$scratch/bin/colab" "$scratch/bin/python3"
export REAL_PYTHON="$real_python" PUBLISH_CALLS="$scratch/publish_calls"
export WATCH=.05
export PATH="$scratch/bin:$PATH" EVENTS="$scratch/events" SMOKE="$scratch/smoke" SINGLE="$scratch/single"
unset LIMITS PUBLISH RELEASE
if bash "$project/l4/pilot_l4.sh" > "$scratch/missing" 2>&1; then exit 1; fi
[[ ! -e $EVENTS ]]
bash "$project/l4/pilot_l4.sh" "$scratch/default" > "$scratch/default.log" 2>&1
[[ -e $scratch/default/CHUNK_30 && -e $scratch/default/DONE ]]
[[ $(awk '{print $2}' "$scratch/default/limits") == 30 ]]
[[ ! -e $PUBLISH_CALLS ]]
SKIP_SMOKE=1 bash "$project/l4/pilot_l4.sh" "$scratch/skip" > "$scratch/skip.log" 2>&1
[[ -e $scratch/skip/backend-installed && -e $scratch/skip/CHUNK_30 ]]
[[ ! -e $scratch/skip/serenity.json ]]
SKIP_SMOKE=1 bash "$project/l4/pilot_l4.sh" "$scratch/real" --real-sample 2 > "$scratch/real.log" 2>&1
[[ $(<"$scratch/real/real-option") == "--real-sample 2" ]]
PUBLISH=1 LIMITS="12 48" bash "$project/l4/pilot_l4.sh" "$scratch/extended" > "$scratch/extended.log" 2>&1
[[ $(awk '{print $2}' "$scratch/extended/limits") == $'12\n48' ]]
[[ $(wc -l < "$PUBLISH_CALLS") == 2 ]]
[[ $(grep -c 'batch publish failed after chunk' "$scratch/extended/pilot.log") == 2 ]]
[[ -s $scratch/extended/families.jsonl ]]
DROP=1 bash "$project/l4/pilot_l4.sh" "$scratch/resume" > "$scratch/resume.log" 2>&1
[[ $(awk '{print $2}' "$scratch/resume/limits") == $'30\n30' ]]
grep -q 'resuming from local checkpoints' "$scratch/resume/pilot.log"
CAP=120 bash "$project/l4/pilot_l4.sh" "$scratch/capped" > "$scratch/capped.log" 2>&1
[[ ! -e $scratch/capped/limits ]]
HANG=1 bash "$project/l4/pilot_l4.sh" "$scratch/hang" > "$scratch/hang.log" 2>&1 &
pid=$!
for _ in {1..100}; do
    [[ ! -e $scratch/hang/waiting ]] || break
    sleep .05
done
kill -TERM "$pid"
status=0
wait "$pid" || status=$?
[[ $status == 143 && -e $scratch/hang/forwarded && -e $scratch/hang/DONE ]]
grep -Fxq 'stop --session rottie-l4-pilot' "$EVENTS"
[[ ! -e $EVENTS.gpu ]]
export SKIP_SMOKE=1 LATE_GRACE=.05
GPU=G4 bash "$project/l4/pilot_l4.sh" "$scratch/g4" >/dev/null
[[ $(<"$scratch/g4/GPU") == G4 && ! -e $EVENTS.gpu ]]
GPU=G4 FALLBACK=L4 G4_WINDOW=1 GAP=1 UNAVAILABLE=1 \
    bash "$project/l4/pilot_l4.sh" "$scratch/fallback" >/dev/null
[[ $(<"$scratch/fallback/GPU") == L4 && ! -e $EVENTS.gpu ]]
status=0
GPU=G4 G4_WINDOW=1 GAP=1 UNAVAILABLE=1 \
    bash "$project/l4/pilot_l4.sh" "$scratch/unavailable" >/dev/null || status=$?
[[ $status == 3 && -e $scratch/unavailable/DONE && ! -e $EVENTS.gpu ]]
before=$(grep -c '^new ' "$EVENTS")
GPU=G4 LATE=1 G4_REQUEST_TIMEOUT=1 \
    bash "$project/l4/pilot_l4.sh" "$scratch/late" >/dev/null
[[ $(<"$scratch/late/GPU") == G4 && $(grep -c '^new ' "$EVENTS") == $((before + 1)) ]]
grep -q 'timed out, checking for a late grant' "$scratch/late/pilot.log"
for rate in 12.01 unknown; do
    status=0
    RATE=$rate bash "$project/l4/pilot_l4.sh" "$scratch/rate-$rate" >/dev/null || status=$?
    [[ $status == 6 && ! -e $EVENTS.gpu && ! -e $scratch/rate-$rate/limits ]]
done
grep -q 'exceeds MAX_RATE=12' "$scratch/rate-12.01/pilot.log"
grep -q 'cannot read Colab usage rate after 3 tries' "$scratch/rate-unknown/pilot.log"
MAX_UNITS=0.5 bash "$project/l4/pilot_l4.sh" "$scratch/units" >/dev/null
grep -q 'time cap: 300 s' "$scratch/units/pilot.log"
awk '$1 <= 300 && $1 > 120 {ok=1} END {exit !ok}' "$scratch/units/limits"
MAX_UNITS=0.005 SMOKE="$scratch/slow-smoke" bash -c '
    printf "#!/usr/bin/env bash\nsleep 30\n" > "$SMOKE"
    exec bash "$1/l4/pilot_l4.sh" "$2/timeout"
' _ "$project" "$scratch" > "$scratch/timeout.log" 2>&1 && exit 1
[[ ! -e $EVENTS.gpu && -e $scratch/timeout/DONE ]]
HANG=1 bash "$project/l4/pilot_l4.sh" "$scratch/killed" > "$scratch/killed.log" 2>&1 &
pid=$!
for _ in {1..100}; do
    [[ ! -e $scratch/killed/waiting ]] || break
    sleep .05
done
[[ -e $scratch/killed/waiting && -e $EVENTS.gpu ]]
kill -KILL "$pid"
wait "$pid" 2>/dev/null || :
for _ in {1..100}; do
    [[ ! -e $scratch/killed/DONE ]] || break
    sleep .05
done
[[ -e $scratch/killed/DONE && ! -e $EVENTS.gpu ]]
grep -q 'verified rottie-l4-pilot stopped' "$scratch/killed/pilot.log"
echo 'PASS pilot launcher defaults, resume, G4, L4 fallback, failed allocation, late grant, rate and unit limits, timeout, TERM and SIGKILL cleanup'
