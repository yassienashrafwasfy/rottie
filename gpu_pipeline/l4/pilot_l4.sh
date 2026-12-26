#!/usr/bin/env bash
# Allocate one GPU, smoke the models, and run the pilot under a shared time and unit cap.
set -u
s=${S:-rottie-l4-pilot}
d=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
out=${1:?Usage: pilot_l4.sh OUT [--real-sample N]}
shift
real_args=()
if (( $# )); then
  [[ $# == 2 && $1 == --real-sample && $2 =~ ^[1-9][0-9]*$ ]] || exit 2
  real_args=("$@")
fi
window=${WINDOW:-1800}
cap=${CAP:-10800}
gpu=${GPU:-L4}
fallback=${FALLBACK:-}
g4_window=${G4_WINDOW:-1800}
g4_request_timeout=${G4_REQUEST_TIMEOUT:-240}
l4_request_timeout=${L4_REQUEST_TIMEOUT:-240}
max_rate=${MAX_RATE:-12}
units_left=${MAX_UNITS:-8}
if [[ ! $s =~ ^[a-zA-Z0-9_-]+$ || ! $gpu =~ ^(G4|L4)$ ||
      ( -n $fallback && $fallback != L4 ) ]]; then
  echo "Expected GPU=G4 or L4, optional FALLBACK=L4, and a valid session name" >&2
  exit 2
fi
for value in "$window" "$cap" "$g4_window" "$g4_request_timeout" "$l4_request_timeout"; do
  [[ $value =~ ^[1-9][0-9]*$ ]] || { echo "Windows and time caps must be positive integers" >&2; exit 2; }
done
for value in "$max_rate" "$units_left"; do
  [[ $value =~ ^[0-9]+([.][0-9]+)?$ ]] &&
    awk -v value="$value" 'BEGIN {exit !(value > 0)}' ||
    { echo "MAX_RATE and MAX_UNITS must be positive numbers" >&2; exit 2; }
done
gap=${GAP:-2}
read -r -a limits <<< "${LIMITS:-30}"
for limit in "${limits[@]}"; do
  [[ $limit =~ ^[1-9][0-9]*$ ]] || { echo "LIMITS must contain positive integers" >&2; exit 2; }
done
if (( ${#limits[@]} == 0 )); then exit 2; fi
smoke=${SMOKE:-$d/launch_g4_smoke.sh}
single=${SINGLE:-$d/l4/run_single_l4.sh}
mkdir -p -- "$out" || exit
out=$(cd "$out" && pwd) || exit
rm -f -- "$out/DONE" "$out/ALLOCATED" "$out/GPU" "$out/allocation.pid" "$out/deadline" "$out/CAPPED"
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$out/pilot.log"; }

child=
allocating=0
run_child() {
  local status=0
  "$@" &
  child=$!
  if (( allocating )); then printf '%s\n' "$child" > "$out/allocation.pid"; fi
  wait "$child" || status=$?
  child=
  return "$status"
}
# The Colab CLI can report a lost connection and then hang. End it so the caller can retry.
run_smoke_script() {
  local code=0 smoke_log=$2 left=$((stop - SECONDS))
  (( left > 0 )) || return 124
  if (( left < $3 )); then set -- "$1" "$2" "$left"; fi
  timeout --kill-after=10s "$3" bash "$smoke" "$s" "$out" "$1" > "$smoke_log" 2>&1 &
  child=$!
  while kill -0 "$child" 2>/dev/null; do
    sleep "${WATCH:-5}"
    if grep -q "Connection was lost" "$smoke_log"; then
      # timeout leads its own process group, so this ends the hung CLI as well.
      kill -KILL -- "-$child" 2>/dev/null || :
    fi
  done
  wait "$child" || code=$?
  child=
  return "$code"
}
smoke_model() {
  local try code=1 smoke_log="$out/$1.smoke.log"
  for try in 1 2; do
    rm -f -- "$out/$1.json"
    code=0; run_smoke_script "$1" "$smoke_log" 3600 || code=$?
    [ ! -s "$out/$1.json" ] && grep -q "Connection was lost" "$smoke_log" || break
    log "lost the connection during the $1 smoke test (try $try)"
  done
  return "$code"
}
session_line() {
  awk -v name="[$s]" '$1 == name' "$1"
}
new_unnamed_session() {
  # The CLI prints [?] for assignments whose local name was never saved.
  awk 'FILENAME == ARGV[1] {seen[$2]=1; next} $1 == "[?]" && !seen[$2]' \
    "$out/initial_sessions.log" "$1"
}
stop_session() {
  local i
  for i in 1 2 3; do
    log "stopping $s"
    timeout --kill-after=1 30 colab stop --session "$s" >> "$out/pilot.log" 2>&1 || :
    if timeout --kill-after=1 30 colab sessions > "$out/sessions.log" 2>&1; then
      cat "$out/sessions.log" >> "$out/pilot.log"
      if [[ -z $(session_line "$out/sessions.log") ]]; then
        if [[ -z $(new_unnamed_session "$out/sessions.log") ]]; then
          log "verified $s stopped"
          return 0
        fi
        log "an unnamed Colab assignment appeared; cannot verify cleanup by session name"
      fi
    fi
    sleep "$gap"
  done
  log "could not verify that $s stopped"
  return 1
}
# A separate process also covers SIGKILL of the launcher and enforces the deadline.
watch_launcher() {
  local parent=$1 deadline pid
  while kill -0 "$parent" 2>/dev/null && ! grep -q ') Z ' "/proc/$parent/stat" 2>/dev/null; do
    if [[ ! -e $out/DONE && -s $out/deadline ]]; then
      deadline=$(<"$out/deadline")
      if [[ $deadline =~ ^[0-9]+$ ]] && (( $(date +%s) >= deadline )); then
        touch "$out/CAPPED"
        kill -TERM "$parent" 2>/dev/null || :
        rm -f -- "$out/deadline"
      fi
    fi
    sleep .2
  done
  if [[ ! -e $out/DONE ]]; then
    log "launcher exited before cleanup"
    if [[ -s $out/allocation.pid ]]; then
      pid=$(<"$out/allocation.pid")
      while [[ -r /proc/$pid/stat ]] && ! grep -q ') Z ' "/proc/$pid/stat" 2>/dev/null; do
        sleep .2
      done
      sleep "${LATE_GRACE:-2}"
    fi
    stop_session && touch "$out/DONE"
  fi
}
forward_term() {
  trap '' INT TERM
  if [[ -n $child ]]; then
    if (( allocating )); then
      # The bounded allocation may still be granted after TERM.
      wait "$child" || :
    else
      kill -TERM "$child" 2>/dev/null || :
    fi
  fi
  if [[ -e $out/CAPPED ]]; then log "time cap reached"; exit 124; fi
  exit "$1"
}
finish() {
  local status=$?
  trap - EXIT; trap '' INT TERM
  if [[ -e $out/allocation.pid ]]; then sleep "${LATE_GRACE:-2}"; fi
  if stop_session; then
    touch "$out/DONE"
    kill "$watchdog" 2>/dev/null || :
  else
    status=1
  fi
  if [[ -n $child ]]; then wait "$child" 2>/dev/null || :; fi
  exit "$status"
}
if ! timeout --kill-after=1 10 colab sessions > "$out/initial_sessions.log" 2>&1; then
  log "could not check initial Colab sessions"
  exit 4
fi
if [[ -n $(session_line "$out/initial_sessions.log") ]]; then
  log "session $s already exists"
  exit 4
fi
export -f log session_line new_unnamed_session stop_session watch_launcher
export s out gap
setsid bash -c 'watch_launcher "$1"' _ "$$" </dev/null >> "$out/watchdog.log" 2>&1 &
watchdog=$!
trap finish EXIT
trap 'forward_term 130' INT
trap 'forward_term 143' TERM

reconcile_grant() {
  local tries=${1:-1} line i
  for ((i=1; i<=tries; i++)); do
    if run_child timeout --kill-after=1 10 colab sessions > "$out/allocation_sessions.log" 2>&1; then
      line=$(session_line "$out/allocation_sessions.log")
      case "$line" in
        *"Hardware: "*G4*) granted=G4; return 0 ;;
        *"Hardware: "*L4*) granted=L4; return 0 ;;
      esac
      [[ -z $line ]] || return 4
      if [[ -n $(new_unnamed_session "$out/allocation_sessions.log") ]]; then
        log "an unnamed Colab assignment appeared; cannot safely request another session"
        return 4
      fi
    elif (( i == tries )); then
      log "could not reconcile the previous $s allocation"
      return 4
    fi
    if (( i < tries )); then run_child sleep "${LATE_GRACE:-2}"; fi
  done
  return 1
}

allocate() {
  local requested=$1 end=$((SECONDS + $2)) n=0 r left status attempt timeout_seconds
  timeout_seconds=$l4_request_timeout
  if [[ $requested == G4 ]]; then timeout_seconds=$g4_request_timeout; fi
  while (( SECONDS < end )); do
    if [[ -e $out/allocation.pid ]]; then
      status=0; reconcile_grant || status=$?
      if (( status != 1 )); then return "$status"; fi
    fi
    left=$((end - SECONDS))
    (( left > 0 )) || break
    n=$((n + 1))
    attempt=$((timeout_seconds < left ? timeout_seconds : left))
    grant_started=$SECONDS
    allocating=1
    status=0
    run_child env COLAB_CLI_ASSIGN_RETRIES=1 COLAB_CLI_RETRY_BACKOFF=2 \
      timeout --kill-after=1 "$attempt" colab new --gpu "$requested" --session "$s" \
      > "$out/allocation.log" 2>&1 || status=$?
    allocating=0
    if (( status == 0 )); then granted=$requested; return 0; fi
    r=$(<"$out/allocation.log")
    case "$status:${r,,}" in
      124:*|137:*)
        log "$requested request $n timed out, checking for a late grant"
        status=0; reconcile_grant 3 || status=$?
        if (( status != 1 )); then return "$status"; fi ;;
      *"not entitled"*|*"backend rejected accelerator"*) break ;;
      *"service unavailable"*|*"allocation refused"*|*"unavailable"*|*"bad gateway"*|*"gateway timeout"*|*readtimeout*|*toomanyassignments*|*"too many"*)
        status=0; reconcile_grant || status=$?
        if (( status != 1 )); then return "$status"; fi ;;
      *) log "allocation error: $r"; return 4 ;;
    esac
    if (( SECONDS < end )); then run_child sleep "$gap"; fi
  done
  log "no $requested after $n requests"
  return 3
}

set_rate_cap() {
  local try usage_limit
  rate=
  for try in 1 2 3; do
    if run_child timeout --kill-after=1 10 colab usage > "$out/usage.log" 2>&1; then
      cat "$out/usage.log" >> "$out/pilot.log"
      rate=$(sed -nE 's/^Usage rate: ([0-9]+(\.[0-9]+)?)\/hr$/\1/p' "$out/usage.log")
      if [[ $rate =~ ^[0-9]+([.][0-9]+)?$ ]] && awk -v r="$rate" 'BEGIN {exit !(r > 0)}'; then break; fi
    fi
    rate=
    log "could not read a positive usage rate (try $try/3)"
  done
  [[ -n $rate ]] || { log "cannot read Colab usage rate after 3 tries"; return 6; }
  log "Colab usage rate: $rate units/hour"
  awk -v r="$rate" -v max="$max_rate" 'BEGIN {exit !(r <= max)}' ||
    { log "Colab usage rate $rate exceeds MAX_RATE=$max_rate"; return 6; }
  usage_limit=$(awk -v u="$units_left" -v r="$rate" 'BEGIN {printf "%.0f", int(3600*u/r)}')
  stop=$((grant_started + usage_limit < cap_end ? grant_started + usage_limit : cap_end))
  log "time cap: $((stop - grant_started)) s ($units_left units remaining)"
  (( stop > SECONDS )) || { log "time cap reached"; return 124; }
  printf '%s\n' "$(( $(date +%s) + stop - SECONDS ))" > "$out/deadline"
}

grant() {
  local status=0
  allocate "$1" "$2" || status=$?
  if (( status != 0 )); then return "$status"; fi
  rm -f -- "$out/allocation.pid"
  touch "$out/ALLOCATED"
  printf '%s\n' "$granted" > "$out/GPU"
  log "granted GPU $granted"
}

status=0
if [[ $gpu == G4 ]]; then
  grant G4 "$g4_window" || status=$?
  if [[ $status == 3 && $fallback == L4 ]]; then
    log "falling back to L4"
    status=0; grant L4 "$window" || status=$?
  fi
else
  grant L4 "$window" || status=$?
fi
(( status == 0 )) || exit "$status"
cap_end=$((grant_started + cap))
set_rate_cap || exit $?
prepare_backend() {
  local try
  for try in 1 2 3 4; do
    (( SECONDS < stop )) || return 124
    log "installing pilot backend (try $try)"
    run_smoke_script --prepare-pilot "$out/backend.log" 600 && return 0
  done
  return 1
}
if [[ ${SKIP_SMOKE:-0} == 1 ]]; then
  prepare_backend || exit 5
else
for m in serenity inkling qwen4 muse; do
  run_child timeout --kill-after=1 60 colab rm --session "$s" content/rottie-g4-run/benchmark.sqlite >/dev/null 2>&1
  log "smoke test $m"
  smoke_model "$m"
  log "$m: $(tr -d '\n' < "$out/$m.json" 2>/dev/null || echo 'no report')"
  python3 - "$out/$m.json" "$m" <<'PY' || { log "$m failed its smoke test, stopping"; exit 5; }
import json, sys
r = json.load(open(sys.argv[1]))
ok = "error" not in r and r.get("valid_fixed_target") is True
if sys.argv[2] != "serenity":
    ok = ok and r.get("valid_responses", 0) >= 8 and r.get("correct_verdicts", 0) >= 6
sys.exit(not ok)
PY
done
fi
for limit in "${limits[@]}"; do
  left=$((stop - SECONDS)); (( left > 120 )) || { log "time cap reached"; break; }
  began=$SECONDS; log "stories 1-$limit, $left s left"
  while :; do
    attempt_start=$SECONDS
    run_child env KEEP_SESSION=1 KEEP_STATE=1 QUALITY_PREFIX=1 ONLY_KEYED="${ONLY_KEYED:-0}" bash "$single" "$s" "$out" "$left" "$limit" "${real_args[@]}" >> "$out/pilot.log" 2>&1; code=$?
    printf '%s\n' "$((SECONDS - attempt_start))" >> "$out/pilot_seconds"
    (( code == 75 )) || break
    left=$((stop - SECONDS))
    (( left > 120 )) || break
    log "Colab runtime unavailable, resuming from local checkpoints"
    stop_session || { code=1; break; }
    rm -f -- "$out/ALLOCATED" "$out/deadline"
    units_left=$(awk -v u="$units_left" -v r="$rate" -v t="$((SECONDS - grant_started))" \
      'BEGIN {print u - r*t/3600}')
    left=$((cap_end - SECONDS))
    if (( left <= 120 )); then code=124; break; fi
    grant "$granted" "$((window < left ? window : left))" || { code=$?; break; }
    set_rate_cap || { code=$?; break; }
    prepare_backend || { code=$?; break; }
    left=$((stop - SECONDS))
    (( left > 120 )) || break
  done
  ok=$(python3 - "$out/families.jsonl" <<'PY'
import json, sys
last = {}
from pathlib import Path
path = Path(sys.argv[1])
for line in path.read_text().splitlines() if path.exists() else ():
    try: r = json.loads(line)
    except ValueError: continue
    last[r["family_id"]] = "failure" not in r and r.get("teacher_review", {}).get("sexualizes_minor") is False
print(sum(last.values()))
PY
)
  log "chunk $limit: exit $code, ${ok:-0} finished stories, $((SECONDS - began)) s"
  touch "$out/CHUNK_$limit"
  if [[ ${PUBLISH:-0} == 1 && -f $out/families.jsonl ]]; then
    run_child python3 "$d/publish_batches.py" "$out/families.jsonl" "$out/publish_state" \
      --publish >> "$out/pilot.log" 2>&1 || log "batch publish failed after chunk $limit"
  fi
  [ "$code" = 0 ] || break
done
if [[ -s $out/families.jsonl ]]; then
  run_child python3 "$d/report_pilot.py" --allow-partial --quality-run "$out/families.jsonl" "$out/quality.md" >> "$out/pilot.log" 2>&1 || exit 1
fi
exit "${code:-0}"
