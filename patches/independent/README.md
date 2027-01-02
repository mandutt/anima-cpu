# Independent engine patches (att32)

These patches are the independent work of this fork, provided as reference material.
They are **not** part of upstream `sepiablue-ai/anima-cpu` v1.5 and are not a drop-in
replacement for its released `sd-cli`/`sd-server` binaries.

## Targets

- `stable-diffusion-att32.patch` — applies to the super project at
  `sepiablue-ai/stable-diffusion.cpp`, branch `anima-lowmem`, base commit
  `8ce5f18e5bd9` (files: `src/core/cpu/conv_block.cpp`,
  `src/core/ggml_extend.cpp`, `src/model/vae/tae.hpp`).
- `ggml-att32.patch` — applies inside the `ggml/` submodule at `leejet/ggml`
  base commit `5db9ef6` (the exact submodule revision of that base).
- `ggml-finish4-perf.patch` — applies inside `ggml/` on top of `ggml-att32.patch`
  (and upstream `patches/avx_vnni_ggml.patch` when using v1.5). It sets
  `O_ROWS=64` to remove the 16-row AMX tail, streams output postprocessing in
  16-row chunks, and enables loop unrolling for `dit-block.cpp`; output remains
  bit-identical (MSE 0). It also adds the AMX-INT8 CPUID check, caches per-thread
  AMX tile setup, and enables the reversed AMX path for Q8_0+LoRA.

These patches intentionally exclude internal experiment logs and status files.

## Apply and build

```sh
git clone https://github.com/mandutt/anima-cpu.git
git clone -b anima-lowmem https://github.com/sepiablue-ai/stable-diffusion.cpp sd
cd sd
git checkout 8ce5f18e5bd9
git submodule update --init --recursive
git -C ggml checkout 5db9ef6

git -C ggml apply ../anima-cpu/patches/independent/ggml-att32.patch
git -C ggml apply ../anima-cpu/patches/independent/ggml-finish4-perf.patch
git apply ../anima-cpu/patches/independent/stable-diffusion-att32.patch

cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DGGML_NATIVE=ON -DGGML_LLAMAFILE=ON -DGGML_OPENMP=ON \
  -DSD_BUILD_SHARED_LIBS=OFF
cmake --build build --target sd-cli sd-server -j 4
```

Paths in `git apply` are relative to wherever you cloned `anima-cpu`; use absolute
paths if the clones are not siblings. The build flags above are the ones used for
the reported measurements on a test VPS with an Intel CPU supporting
AVX-512 and AMX, built with GCC and CMake in Release mode.

## Compatibility note

The patches were developed on commit `8ce5f18e5bd9` of `anima-lowmem`.
They were also tested on upstream v1.5: `anima-lowmem-8` (`9aeabbd`) with ggml
`5db9ef6`, applying `ggml-att32.patch` first and upstream
`patches/avx_vnni_ggml.patch` after it, then `stable-diffusion-att32.patch`.
For v1.5, apply upstream `patches/avx_vnni_ggml.patch` after `ggml-att32.patch`
and before `ggml-finish4-perf.patch`. All three ggml patches applied cleanly and
the merged `sd-cli`/`sd-server` built and ran:
normal 512x512 output was bit-identical to att32 and `--fast` (832x1216,
including small-face refinement) worked. `--no-mmap` automatically disables pageout: the
`/proc/self/maps` guard only pages out file-backed mappings, so `--no-mmap`
keeps peak RSS around 4 GB and sampling around 4.3 s with bit-identical output.
In the default mmap mode pageout stays active (about 2.7 GB vs 4 GB off);
`SD_WQ_PAGEOUT=0` disables it explicitly. The fork's WebUI changes are independent of
these engine patches and were tested with the upstream v1.5 `--fast` flow.
