#!/usr/bin/env bash
# Ask for a G4 with overlapping requests, take the first, and keep it until the balance reaches FLOOR or OUT/STOP exists. Runs share it through KEEP_GPU=1.
set -u
prefix=${S:?session prefix}; s=; workers=${WORKERS:-3}; out=${1:?OUT}; floor=${FLOOR:?lowest balance allowed}; window=${WINDOW:-7200}
mkdir -p "$out"; rm -f "$out/READY" "$out/WIN" "$out/SESSION" "$out/OFF" "$out/STOP"
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$out/keep.log"; }
here() { timeout 30 colab sessions 2>/dev/null | grep -F "[$s]"; }
# Names of our own G4 sessions, oldest listing first.
ours() { timeout 30 colab sessions 2>/dev/null | grep -oE "^\[${prefix}[a-z0-9-]*\]" | tr -d '[]'; }
worker() {
  local name=$prefix-$1 n=0 code
  sleep "$(( ($1 - 1) * 15 ))"
  while (( SECONDS < end )) && [[ ! -e $out/WIN && ! -e $out/STOP ]]; do
    n=$((n + 1)); began=$SECONDS
    COLAB_CLI_ASSIGN_RETRIES=1 COLAB_CLI_RETRY_BACKOFF=2 timeout --kill-after=2 400 colab new --gpu G4 --session "$name" > "$out/alloc-$1.log" 2>&1
    code=$?
    echo "$(date -u +%T) worker $1 request $n: exit $code after $((SECONDS - began)) s $(grep -oE 'Service Unavailable|refused|Too ?Many[A-Za-z ]*|READY|timed out' "$out/alloc-$1.log" | tail -1)" >> "$out/requests.log"
    (( code == 0 )) && return
    sleep 2
  done
}
end=$((SECONDS + window))
for ((i=1; i<=workers; i++)); do worker "$i" & done
while (( SECONDS < end + 400 )); do
  s=$(ours | head -1); [[ -n $s ]] && break
  [[ -z $(jobs -rp) ]] && break
  sleep 5
done
[[ -n $s ]] || s=$(ours | head -1)
[[ -n $s ]] || { log "no G4 after $(wc -l < "$out/requests.log") requests"; touch "$out/OFF"; exit 3; }
touch "$out/WIN"; log "granted: $(here)"
timeout 40 colab usage 2>&1 | tail -3 | tee -a "$out/keep.log"
echo "$s" > "$out/SESSION"; touch "$out/READY"
# Requests already in flight may still be granted. Turn those extras off.
( for ((j=0; j<90; j++)); do
    for x in $(ours); do [[ $x == "$s" ]] || { log "stopping extra $x"; timeout 60 colab stop --session "$x" >> "$out/keep.log" 2>&1; }; done
    sleep 5
  done
  log "after the request window: $(timeout 40 colab usage 2>/dev/null | tail -1)" ) &
printf 'print("alive")\n' > "$out/ping.py"
gone=0; tick=0
while :; do
  balance=$(timeout 40 colab usage 2>/dev/null | sed -nE 's/^Current balance: ([0-9.]+).*/\1/p')
  if [[ -e $out/STOP ]] || { [[ -n $balance ]] && awk -v b="$balance" -v f="$floor" 'BEGIN{exit !(b<=f)}'; }; then
    log "stopping: balance ${balance:-unknown}, floor $floor"
    for i in 1 2 3 4 5; do
      timeout 60 colab stop --session "$s" >> "$out/keep.log" 2>&1
      sleep 3
      timeout 30 colab sessions 2>/dev/null | grep -q "No active" && { log "verified off"; break; }
    done
    touch "$out/OFF"; exit 0
  fi
  if here > /dev/null; then gone=0; else gone=$((gone + 1)); fi
  (( gone >= 5 )) && { log "Colab took the G4 back"; touch "$out/OFF"; exit 4; }
  tick=$((tick + 1))
  # Runs talk to the session every minute themselves. Ping only when it is idle.
  if (( tick % 4 == 0 )) && [[ ! -e $out/BUSY ]]; then
    timeout 60 colab exec --session "$s" --timeout 50 --file "$out/ping.py" > "$out/ping.log" 2>&1 || log "ping failed"
    log "idle, balance $balance"
  fi
  sleep 60
done
