#!/usr/bin/env bash
set -euo pipefail

project_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
run_dir=${1:?Provide a run directory}
shift
mkdir -p "$run_dir"
run_dir=$(cd "$run_dir" && pwd)
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits |
    awk -F, '/RTX PRO 6000/ || /NVIDIA L4/ || $2 + 0 >= 90000 || (/A100/ && $2 + 0 >= 79000) {print; found=1} END {exit !found}'

release=b13171
base_url="https://github.com/ggml-org/llama.cpp/releases/download/$release"
backend_dir=$(realpath -m -- "${ROTTIE_BACKEND_DIR:-/tmp/rottie-backend-$release}")
mkdir -p "$backend_dir"
checksums=${ROTTIE_BACKEND_CHECKSUMS:-"$project_dir/configs/llama-$release.sha256"}
for component in llama cudart-llama; do
    archive="$component-$release-bin-ubuntu-cuda-12.8-x64.tar.gz"
    digest=$(awk -v archive="$archive" '$2 == archive {print $1}' "$checksums")
    if [[ ! $digest =~ ^[a-f0-9]{64}$ ]]; then
        printf 'Missing or invalid checksum for %s in %s\n' "$archive" "$checksums" >&2
        exit 1
    fi
    file="$backend_dir/$archive"
    if [[ ! -f "$file" ]]; then
        curl --fail --location --retry 2 "$base_url/$archive" -o "$file.tmp"
        printf '%s  %s\n' "$digest" "$file.tmp" | sha256sum --check --status
        mv "$file.tmp" "$file"
    fi
    printf '%s  %s\n' "$digest" "$file" | sha256sum --check --status
    tar -xzf "$file" -C "$backend_dir"
done
server=$(find "$backend_dir" -type f -name llama-server -print -quit)
if [[ ! -x "$server" ]]; then
    printf 'llama-server is missing or not executable in %s\n' "$backend_dir" >&2
    exit 1
fi
cudart=$(find "$backend_dir" -name libcudart.so.12 -xtype f -print -quit)
if [[ -z "$cudart" ]]; then
    printf 'libcudart.so.12 is missing under %s\n' "$backend_dir" >&2
    exit 1
fi
LD_LIBRARY_PATH="$(dirname "$server"):$(dirname "$cudart"):$backend_dir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export LD_LIBRARY_PATH
if ! devices=$("$server" --list-devices 2>&1) ||
    ! grep -Eq '^[[:space:]]*CUDA[0-9]+:' <<< "$devices"; then
    printf 'llama-server --list-devices failed to list a CUDA device:\n%s\n' "$devices" >&2
    exit 1
fi
if [[ ${1:-} == --backend-only ]]; then
    exit 0
fi
python3 -m pip install 'huggingface_hub==1.27.0' 'jsonschema==4.26.0' pyarrow langid
if [[ ${1:-} == --prepare-pilot ]]; then
    exit 0
fi
python3 "$project_dir/smoke_g4.py" --llama-server "$server" --run-dir "$run_dir" "$@"
