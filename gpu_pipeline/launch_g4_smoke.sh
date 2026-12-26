#!/usr/bin/env bash
set -euo pipefail

project_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
session=${1:-rottie-g4-smoke}
report_dir=${2:-}
model=${3:-}
case "$model" in
    ""|--prepare-pilot|qwen4|inkling|serenity|muse) ;;
    *) printf 'Unknown model: %s\n' "$model" >&2; exit 2 ;;
esac
if [[ -n "$report_dir" ]]; then
    mkdir -p "$report_dir"
fi
bundle_dir=$(mktemp -d)
trap 'rm -f "$bundle_dir/rottie-g4.tar.gz" "$bundle_dir/execute.py"; rmdir "$bundle_dir"' EXIT
source "$project_dir/bundle_project.sh"
bundle_project "$project_dir" "$bundle_dir/rottie-g4.tar.gz"
cat > "$bundle_dir/execute.py" <<'PY'
import os
import subprocess
import tarfile
from pathlib import Path

content = Path(os.environ.get("ROTTIE_CONTENT_DIR", "/content"))
root = content / "rottie-g4"
root.mkdir(exist_ok=True)
with tarfile.open(content / "rottie-g4.tar.gz") as archive:
    archive.extractall(root, filter="data")
command = ["bash", str(root / "run_g4_smoke.sh"), str(content / "rottie-g4-run")]
if model := os.environ.get("ROTTIE_SMOKE_MODEL"):
    command.extend([model] if model == "--prepare-pilot" else ["--model", model])
subprocess.run(command, cwd=root, check=True)
PY
colab upload --session "$session" "$bundle_dir/rottie-g4.tar.gz" content/rottie-g4.tar.gz
status=0
colab exec --session "$session" --timeout 0 --env "ROTTIE_SMOKE_MODEL=$model" --file "$bundle_dir/execute.py" || status=$?

if [[ -n "$report_dir" && $model != --prepare-pilot ]]; then
    teachers=(qwen4 inkling serenity muse)
    if [[ -n "$model" ]]; then teachers=("$model"); fi
    for teacher in "${teachers[@]}"; do
        if ! colab download --session "$session" "content/rottie-g4-run/$teacher.json" "$report_dir/$teacher.json"; then
            printf 'Could not retrieve %s report\n' "$teacher" >&2
            if (( status == 0 )); then
                status=1
            fi
        fi
    done
fi
exit "$status"
