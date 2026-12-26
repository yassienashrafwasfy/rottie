#!/usr/bin/env bash
set -u

# Keep one request in flight and one internal retry so the CLI can reconcile
# an uncertain POST using the same allocation ID before retrying.
export COLAB_CLI_ASSIGN_RETRIES=1
retry_seconds=${ROTTIE_RETRY_SECONDS:-10}
export COLAB_CLI_RETRY_BACKOFF="$retry_seconds"
accelerator=${1:-G4}
session=${2:-rottie-g4-smoke}
options=()
case "$accelerator" in
    G4|L4) ;;
    A100) options+=(--high-mem) ;;
    *) printf 'Expected G4, A100, or L4\n' >&2; exit 2 ;;
esac
window_seconds=${ROTTIE_WINDOW_SECONDS:-1800}
deadline=$((SECONDS + window_seconds))
while (( SECONDS < deadline )); do
    printf 'Requesting Colab %s at %s\n' "$accelerator" "$(date -u +%FT%TZ)"
    output=$(timeout "$((deadline - SECONDS))" colab new --gpu "$accelerator" --session "$session" "${options[@]}" 2>&1)
    result=$?
    printf '%s\n' "$output"
    if (( result == 0 )); then
        exit 0
    fi
    case "$output" in
        *"Allocation refused"*|*"Service Unavailable"*|*"Bad Gateway"*|*"Gateway Timeout"*|*"ReadTimeout"*) ;;
        *) exit "$result" ;;
    esac
    remaining=$((deadline - SECONDS))
    if (( remaining <= 0 )); then
        break
    fi
    sleep "$((remaining < retry_seconds ? remaining : retry_seconds))"
done
exit 124
