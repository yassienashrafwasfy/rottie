#!/usr/bin/env bash
set -euo pipefail
project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
launcher=${1:-run_writer_tune.sh}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/bin"

cat > "$tmp/bin/colab" <<'FAKE'
#!/usr/bin/env bash
set -eu
action=$1
shift
printf '%s\n' "$action" >> "$STATE/events"
case $action in
    new)
        [[ $* == '--gpu L4 --session test-tune' && $COLAB_CLI_ASSIGN_RETRIES == 1 ]]
        if [[ $MODE == no_gpu ]]; then exit 1; fi
        if [[ $MODE == term_alloc ]]; then
            touch "$STATE/waiting"
            sleep 0.6
        fi
        touch "$STATE/alive"
        echo granted >> "$STATE/events"
        if [[ $MODE == lost_allocation ]]; then
            echo 'Connection was lost'
            exit 1
        fi
        ;;
    stop)
        [[ $* == '--session test-tune' ]]
        [[ -e $STATE/alive ]]
        if [[ $MODE == stop_retry && ! -e $STATE/first_stop ]]; then
            touch "$STATE/first_stop"
            exit 1
        fi
        rm "$STATE/alive"
        ;;
    upload)
        [[ -e $STATE/alive ]]
        [[ $MODE != upload_failure ]]
        ;;
    exec)
        [[ -e $STATE/alive ]]
        if [[ $MODE == launch_retry && ! -e $STATE.first_exec ]]; then
            touch "$STATE.first_exec"
            exit 1
        fi
        if [[ $MODE == lost ]]; then
            echo 'Connection was lost'
            exit 1
        fi
        if [[ $MODE == term_running ]]; then
            touch "$STATE/waiting"
            sleep 30
        fi
        ;;
    download)
        [[ -e $STATE/alive ]]
        case $3 in
            */status)
                case $MODE in
                    cap|term_running|always_lost) exit 1 ;;
                    crashed) echo 1 > "$4" ;;
                    lost)
                        if [[ ! -e $STATE/first_poll ]]; then
                            touch "$STATE/first_poll"
                            exit 1
                        fi
                        echo 0 > "$4" ;;
                    *) echo 0 > "$4" ;;
                esac ;;
            */results.jsonl)
                [[ $MODE != always_lost ]]
                printf '%s\n' '{"text":"garden chat"}' > "$4" ;;
            */summary.md)
                if [[ $MODE == launch_retry && $(grep -cx exec "$STATE/events") == 1 ]]; then exit 1; fi
                echo 'Garden chat' > "$4" ;;
            */progress.log) echo 'Fake remote failure' > "$4" ;;
            *) exit 2 ;;
        esac
        ;;
    *) exit 2 ;;
esac
FAKE
chmod +x "$tmp/bin/colab"
export PATH="$tmp/bin:$PATH" S=test-tune POLL_INTERVAL=1 WINDOW=1

run() {
    export MODE=$1 CAP=$2 STATE="$tmp/$1"
    mkdir "$STATE"
    local expected=$3 actual=0 pid
    bash "$project/l4/$launcher" "$STATE/out" &
    pid=$!
    if [[ $MODE == term_* ]]; then
        for _ in {1..100}; do
            [[ ! -e $STATE/waiting ]] || break
            sleep .05
        done
        [[ -e $STATE/waiting ]]
        kill -TERM "$pid"
    fi
    wait "$pid" || actual=$?
    [[ $actual == "$expected" ]]
    [[ -f $STATE/out/DONE && ! -e $STATE/alive ]]
    [[ $(grep -cx new "$STATE/events") == 1 ]]
    if [[ $MODE == no_gpu ]]; then
        ! grep -qx stop "$STATE/events"
    else
        grep -qx stop "$STATE/events"
        if [[ $MODE != stop_retry ]]; then
            [[ $(grep -cx stop "$STATE/events") == 1 ]]
        fi
    fi
    if [[ $MODE == term_alloc ]]; then
        [[ $(cat "$STATE/events") == $'new\ngranted\nstop' ]]
    fi
    if (( expected == 0 )); then
        grep -q 'garden chat' "$STATE/out/results.jsonl"
        grep -q 'Garden chat' "$STATE/out/summary.md"
    fi
    if [[ $MODE == launch_retry ]]; then [[ $(grep -cx exec "$STATE/events") == 2 ]]; fi
    printf '%s %s: exit %s, cleanup verified\n' "$launcher" "$MODE" "$actual"
}

run "done" 5 0
run lost 5 0
run crashed 5 1
run cap 2 124
run always_lost 20 1
run upload_failure 5 1
run term_alloc 5 143
run term_running 5 143
run lost_allocation 5 4
run no_gpu 5 4
run stop_retry 5 0

run launch_retry 5 0
