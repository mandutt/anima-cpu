#!/usr/bin/env bash
# Isolated v1.4 native CPU experiment (same v1.3 engine). Never touches ANIMA_HOME or an installation.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SD=8ce5f18e5bd9626f727bb475fcc5f75c1526f948
GGML=5db9ef67837ac4595b7d1470ef8070bf6c69b0f3
JOBS="${ANIMA_X86_BUILD_JOBS:-1}"
MODE="${1:-}"
[[ "$#" -le 1 ]] || { echo "Usage: $0 [--prepare-only]" >&2; exit 2; }
[[ "$MODE" == "" || "$MODE" == "--prepare-only" ]] || { echo "Usage: $0 [--prepare-only]" >&2; exit 2; }
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || exit 2
if [[ "$MODE" != "--prepare-only" ]]; then
  [[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || { echo "Linux x86_64 required" >&2; exit 2; }
  command -v cmake >/dev/null
  command -v c++ >/dev/null
  # Avoid placing a source checkout/build on a RAM-backed filesystem.
  case "$(stat -f -c %T "${TMPDIR:-/tmp}")" in
    tmpfs|ramfs) echo "Set TMPDIR to an existing disk-backed directory" >&2; exit 2;;
  esac
fi
WORK="$(mktemp -d "${TMPDIR:-/tmp}/anima-x86-snapref-build.XXXXXX")"
echo "Build directory: $WORK" >&2
# The v1.4 installer retains the v1.3 sd.cpp release commit, which already contains the engine-side patches.
# Its ggml submodule does not; apply the exact three upstream ggml patches.
git init -q "$WORK/src"
git -C "$WORK/src" fetch -q --depth 1 https://github.com/sepiablue-ai/stable-diffusion.cpp.git "$SD"
git -C "$WORK/src" checkout -q --detach "$SD"
git -C "$WORK/src" submodule update --init --depth 1 ggml
[[ "$(git -C "$WORK/src" rev-parse HEAD)" == "$SD" ]]
[[ "$(git -C "$WORK/src/ggml" rev-parse HEAD)" == "$GGML" ]]
for p in ggml_attention ggml_cpu_opt fast_ggml; do
  git -C "$WORK/src/ggml" apply --check "$ROOT/patches/$p.patch"
  git -C "$WORK/src/ggml" apply "$ROOT/patches/$p.patch"
done
git -C "$WORK/src" apply --check "$ROOT/patches/x86-snapref-direct.patch"
git -C "$WORK/src" apply "$ROOT/patches/x86-snapref-direct.patch"
git -C "$WORK/src" diff --check
git -C "$WORK/src/ggml" diff --check
git -C "$ROOT" rev-parse HEAD > "$WORK/experiment-commit.txt"
if [[ "$MODE" == "--prepare-only" ]]; then
  echo "Patch stack OK: $WORK/src"
  exit 0
fi
# Build just the native CPU backend and sd-cli; one job avoids a compile spike.
# This is a same-binary on/off experiment, not a comparison with release binaries.
cmake -S "$WORK/src" -B "$WORK/build" -DCMAKE_BUILD_TYPE=Release \
  -DGGML_NATIVE=ON -DGGML_BACKEND_DL=OFF -DGGML_CPU_ALL_VARIANTS=OFF \
  -DGGML_LLAMAFILE=ON -DSD_BUILD_SHARED_LIBS=OFF -DSD_BUILD_SHARED_GGML_LIB=OFF \
  -DSD_OPENSSL=OFF -DSD_WEBP=OFF -DSD_WEBM=OFF -DSD_BUILD_PCH=OFF \
  -DSD_SERVER_BUILD_FRONTEND=OFF > "$WORK/configure.log" 2>&1 || { tail -30 "$WORK/configure.log" >&2; exit 1; }
cmake --build "$WORK/build" --target sd-cli -j "$JOBS" > "$WORK/build.log" 2>&1 || { tail -60 "$WORK/build.log" >&2; exit 1; }
"$WORK/build/bin/sd-cli" --version >&2
printf '%s\n' "$WORK/build/bin/sd-cli"
