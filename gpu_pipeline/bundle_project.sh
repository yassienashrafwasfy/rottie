# Source this file and call bundle_project PROJECT ARCHIVE [EXTRA_TAR_OPTIONS...].
# shellcheck shell=bash
bundle_project() {
    local project=$1 archive=$2
    shift 2
    tar -czf "$archive" -C "$project" \
        --exclude='*.ipynb' --exclude=__pycache__ --exclude=.pytest_cache --exclude=.tox \
        --exclude='./data_test' --exclude='./run' --exclude='./drafts' --exclude='false_alarm_private.jsonl' --exclude='reserved_chats_private.jsonl' --exclude='false_alarm_private.sqlite*' --exclude='./families.jsonl' \
        --exclude='./batch_state.sqlite' --exclude='./pilot_plan.jsonl' "$@" \
        ./tests/fixtures --exclude='./tests' .
}
