# Independent work: AMX/AVX-512 acceleration, Q8_0, and memory pageout

This document summarizes the independent experiments in this fork. They were run
on a CPU-only test VPS with an Intel CPU supporting AVX-512 and AMX,
2 threads, 15 GB RAM. Host CPU load varied between runs; timing numbers are
representative rather than exact. No model weights or binaries are distributed
here.

## Goals

1. Make Anima Turbo v1.1 faster on the CPU with AMX-INT8 and AVX-512 VNNI while
   preserving deterministic behavior and quality.
2. Support Q8_0 DiT weights and measure how close the result is to the BF16 model.
3. Reduce RAM without giving up speed or image quality.
4. Make the text encoder selectable in the WebUI and evaluate Qwen3-0.6B
   quantizations against a true BF16 text reference.
5. Record what worked, what did not, and how to reproduce it.

## Why SMT/AMX

The test VPS has 2 physical cores with 2 SMT threads each (4 logical CPUs).
The upstream generator uses 2 worker threads, leaving sibling logical CPUs mostly
idle. On Intel CPUs with AMX, the AMX TMUL unit is separate from the AVX-512 FMA path: in a
microbenchmark an AVX-512 loop on one SMT sibling held about 100% while AMX-INT8
on the sibling ran at about 96%. The fork therefore targets using that spare SMT
capacity for AMX-INT8 tiles, paired with a bit-identical AVX-512 VNNI twin path
for deterministic results.

Same-test-VPS engine comparison (2 threads, 512x512, seed 77, Q8_0 DiT + q6_K text,
upstream original vs att32):

| Steps | Upstream original sample / wall | att32 sample / wall | Speedup |
|---|---:|---:|---:|
| 1 | 26.18-27.76 s / 28.17-29.56 s | 4.68-4.87 s / 5.44-5.77 s | ~5.6x / ~5.1x |
| 4 | 100.40 s / 102.11 s | 12.90 s / 13.71 s | ~7.8x / ~7.4x |

Host load varies; these are sequential interleaved runs.

## Default setup: RAM trade-off and pageout

Upstream anima-cpu defaults to Anima Q4 + Qwen3 q4. This fork's production setup
uses Anima Q8_0 + Qwen3 q6_K for better image fidelity, which increases RAM use
(larger DiT weights and the fast-block int8 cache). `att32` offsets part of that
by paging out original mmap weight pages after building the cache: CLI peak RSS
3677 -> 2665 MB and WebUI q6_K `sd-server` RSS 4486 -> 3733 MB, with bit-identical
output and no measurable speed loss. The original Q4+q4 baseline measured about
1.43 GB peak RSS in the upstream engine; the remaining increase is the cost of
the higher-precision default, not a leak.

## Verified merge with upstream v1.5

The att32 patches were developed against `anima-lowmem` at `8ce5f18`. They were
also applied to upstream v1.5 source:

- super: `anima-lowmem-8` at `9aeabbd`
- ggml: `5db9ef6` + our `ggml-att32.patch` + upstream
  `patches/avx_vnni_ggml.patch`
- super patch: `stable-diffusion-att32.patch`

Both patches applied cleanly; `sd-cli` and `sd-server` built (Release,
`GGML_NATIVE=ON`, `GGML_LLAMAFILE=ON`, `GGML_OPENMP=ON`). Tests:
- normal 512x512 1-step (Q8_0 DiT + q6_K text): output was **bit-identical
  (MSE 0)** to the previous att32 build.
- CLI `--fast`, 832x1216 4-step Q4+q4: rc=0, log `832x1216 fast`,
  `upscale_latent completed in 4.13 s`, DGL 26.69 s.
- fork WebUI with the merged `sd-server`: `fast_available=True`, text-encoder
  selection worked, fast job produced a PNG with `upscale_latent` and face
  detection (`face: confidence=1.000`, bbox), DGL 17.77 s.
- Pageout now has a `/proc/self/maps` guard that only pages out file-backed
  mappings, so `--no-mmap` automatically bypasses it. Tested at 512x512 1-step
  Q8 DiT + q6_K text: `--no-mmap` keeps peak RSS about 4 GB and sampling about
  4.3 s with bit-identical output (MSE 0); default `--mmap` with pageout stays at
  about 2.7 GB peak RSS vs 4 GB off. `SD_WQ_PAGEOUT=0` disables pageout explicitly.

## Engine changes (patches/independent)

Our work started from the upstream fast engine and extends it:

- AMX-INT8 path for the DiT fast-block with 2x2 tiling and four scale-block
  handling; AVX-512 VNNI twin kernel for int8 multiplication. The twin kernel
  produces bit-identical results to the AMX path, so mixed-thread scheduling is
  deterministic (`SD_AMX_*` switches were used during development).
- Attention fusion: BF16 QK/PV GEMM tile fusion, four-row fast-exp softmax, and
  fused VAE convolution/up2x/epilogue paths.
- Q8_0 GGUF support: Q8 weights are converted to the fast-block int8 cache and
  routed through the fast matmul path (`att27`-`att29`).
- Exact Q8_0 AMX-INT8 kernel following the design of audio.cpp PR #1677
  (Q8_0 activation quantization, 16-row x 1-block packing, `tdpbssd`, block
  scales, dynamic atomic job split). It is opt-in (`SD_Q8_AMX=1`) and matches the
  AVX-512 VNNI path: 512x512 1-step PSNR 42.13 vs original Q8 and 39.77 vs BF16
  reference. Its compute time was within host noise of VNNI, so it is not enabled
  by default (`SD_Q8_VNNI=1` forces VNNI).
- Optional quality knobs retained as opt-ins: `SD_WQ_K64=1` (per-64 weight scale),
  `SD_FAST_BLOCK=0` (disable fast-block).
- **No-loss pageout (`att32`)**: after `amxd::weights()` builds the int8 tile
  cache (`B`, `DS`, `WX`), the original mmap weight pages are no longer needed by
  the fast-block path. We call `madvise(MADV_PAGEOUT)` on those pages. This is on
  by default; `SD_WQ_PAGEOUT=0` disables it.
  - CLI 512x512 1-step, Q8 DiT + q6_K text: peak RSS **3677 -> 2665 MB (-1012 MB)**,
    peak PSS 3673 -> 2662 MB. Output was bit-identical (mse 0) with and without
    pageout; wall times were within host noise.
  - WebUI with Q8 DiT + q6_K text: `sd-server` RSS **4486 -> 3733 MB (-753 MB)**;
    three generated jobs completed normally.
  - The same pageout is safe for the Q4 DiT path (Q4 + q4 text output was also
    mse 0 with pageout on/off). A `/proc/self/maps` guard skips pageout for
    anonymous weight memory, so `--no-mmap` automatically disables it.

## Finish-stage tuning (bit-identical)

After profiling 1024x1024 4-step inference (linear/MLP ~69.5%, attention ~27%,
VAE ~1.5%), three output-preserving changes were added on top of att32:

- `O_ROWS` 48 -> 64 removes the separate 16-row AMX tail in the output
  projection (all 64 rows use 32-row AMX blocks).
- Output post-processing streams 16-row transpose -> gate -> residual chunks
  instead of materializing the full `O_ROWS` stack array.
- `#pragma GCC optimize("unroll-loops")` for `dit-block.cpp` hot loops.

Review follow-ups in the same patch: CPUID now also requires AMX-INT8
(`EDX[25]`), per-call `arch_prctl`/tile configuration is skipped once the
thread-local AMX state is ready, and `Q8_0` weights with LoRA now enter the
reversed AMX base path (LoRA is added separately by `lora_down`/`lora_up`).
Fast-block itself uses per-256 INT8 approximations, so its output differs from
the generic `SD_FAST_BLOCK=0` path even without LoRA (512x512 4-step:
MSE 170.9 / PSNR 25.80); with a style LoRA the difference is comparable
(MSE 161.6 / PSNR 26.05), i.e. LoRA does not add a separate numerical
regression. Under the same fast-block conditions LoRA output is deterministic:
three repeated runs and forced AVX-512 twin (`SD_AMX_FORCETWIN=1`) both gave
MSE 0 (PSNR 138.13, maxdiff 0).
The activation decode cache now starts at the first requested
tile instead of always decoding from tile 0. CPU affinity ordering reads
`thread_siblings_list` so ggml workers land on distinct physical cores first
and AMX workers use their SMT siblings. The fast-block INT8 weight cache is also
persisted under `~/.cache/anima-wq` (`SD_WQ_CACHE_DIR` overrides,
`SD_WQ_NOCACHE=1` disables), keyed by model file mapping path/offset/stat and
weight shape; cache hits mmap the saved B/DS/WX buffers read-only. In the main
AMX INT8 `multiply()` path (two-token-half blocks, groups of four superblocks),
the next superblock's AMX dp is issued before scaling the previous block with
AVX-512 and stored afterwards, preserving the original group accumulation order.
The AMX INT8 path now stores weights in row-major A tiles and multiplies them by
the raw `+128` unsigned activation blocks with `TDPBSUD`, applying the `WX`
correction and per-row weight scale per superblock; this removes the activation
decode/XOR/transpose and final output transpose. The twin AVX kernels read the
same A layout, the experimental per-64 weight layout is disabled, and the
persistent cache format is versioned (automatically rebuilt on mismatch). For
the no-LoRA path, RMSNorm modulations and per-superblock INT8 activation packing
are fused into one pass (`norm_modulate_pack`) with the same reduction order,
avoiding the full 16xD intermediate write/read.

All three changes were verified **MSE 0** (bit-identical) at 1024x1024 4-step,
512x512 4-step, `--fast` 832x1216, and the 928x928 + 1024x1024 finish-4
two-stage configuration. Timings on the shared test VPS are noisy; representative
single-stage samples moved from ~75-78 s to ~73-76 s, and the output
post-processing share in the AMX profiler dropped from ~7.8% to ~3.1%.

## LoRA validation

The official style LoRA `anima-greg-rutkowski-style` (CircleStone Labs) was
used as a test asset (not redistributed here). On the test VPS:

- `Q8_0` DiT + style LoRA (:1), 512x512 4-step, seed 42, `-t 2`: 896/896
  diffusion tensors applied in forward mode. Fast-block AMX LoRA path sample
  was ~19.9 s in one paired run vs ~34.4 s for the generic fallback (host load
  varied; not a precise ratio). Strong style change vs no-LoRA.
- Same-condition determinism: three repeated fast-block runs and a forced
  AVX-512 twin run (`SD_AMX_FORCETWIN=1`) all matched with MSE 0
  (PSNR 138.13, maxdiff 0).
- `--fast` 832x1216 4-step + style LoRA: rc=0; Steppe latent upscaler and
  LFFD face detection (`confidence=1.000`) ran; save log `832x1216 fast`.
  One run: wall ~25.0 s (sample 19.2 s, upscale 3.2 s); no-LoRA reference run
  wall ~23.4 s. Output changed clearly vs no-LoRA (MSE 3403 / PSNR 12.81).
- LoRA math matches ggml's BF16 `llamafile tinyBLAS<32>` accumulation in
  isolation; a single `blocks.0.self_attn.q_proj` subset LoRA still differs
  from generic by MSE ~190, the same order as fast-block's no-LoRA baseline
  difference (MSE ~171), because of the fast-block per-256 INT8 approximation.

## Precision observations

Reference: original engine with BF16 DiT (`anima-turbo-v1.1-bf16.gguf`) and BF16
text encoder (`qwen_3_06b_base.safetensors`).

- 512x512 1-step, seed 42 prompt test, DiT ladder with BF16 text:
  fast-block base 38.86 dB, `SD_WQ_K64=1` 39.66 dB, fast-block off quality mode
  41.48 dB (about 2.4x slower). The dominant residual loss in fast-block is the
  per-256 activation quantization; a full per-32 kernel redesign was assessed as
  high effort/low ROI.
- Text encoder quantization (absolute BF16 reference, 512x512 1-step seed 42):
  q4 34.57 dB, q6_K 35.40 dB, Q8_0 33.97 dB (worse than q4), BF16 39.62 dB.
  The result is not monotonic in bit width because image quality is sensitive to
  the direction of hidden-state errors, not only weight error magnitude.
- Multi-prompt validation (3 prompts, seed 77, 512x512):
  - 1-step: BF16 text average 36.60 dB / MSE 15.46 vs q6_K text average
    34.95 dB / MSE 28.54. BF16 text is +1.65 dB with 1.85x lower MSE, at
    +675 MB RAM and no measurable speed difference.
  - 4-step: average PSNR 19.04 vs 18.92 dB, but q6_K MSE was 1332.3 vs 906.8
    (+47%) and prompt 2 drifted strongly (19.53 -> 13.49 dB). 4-step pixel
    metrics are chaotic; 1-step multi-prompt is the more stable comparison.
  - Decision: keep q6_K as the default light-weight text encoder; BF16 remains
    selectable in the WebUI for maximum fidelity.
- Lower-bit text encoder candidates from mradermacher/Qwen3-0.6B-Base-GGUF and
  unsloth/Qwen3-0.6B-GGUF (instruct) were tested. Q3_K_L looked better at one
  1-step prompt (36.84 dB) but lost at 4-step (17.55 vs 18.83 dB for base q6_K).
  Unsloth (instruct) also lost at 4-step. No lower-bit candidate consistently beat
  base q6_K.

## WebUI additions

The fork WebUI adds a **Text encoder** dropdown under Settings -> Engine:

- Auto (default priority): `qwen3-q6_K.gguf`, then
  `qwen_3_06b_base.safetensors`, then `qwen3-q4.gguf`.
- Explicit choice among Qwen text encoder files found in `ANIMA_HOME`.
- The choice is stored as `llm` in `webui/settings.json`; the engine restarts with
  `--llm <file>` on the next generation.
- Changes are in `webui/app/config.py`, `webui/app/engine.py`, `webui/server.py`,
  and `webui/static/js/dialogs.js` / `en.js`.

## WebUI notes

- Q6_K default auto selection with pageout measured `sd-server` RSS about
  3.7 GB (Q8 DiT + q6_K text); upstream initial low-memory Q4 baseline measured
  about 1.4 GB RSS in the original engine. The increase is the Q8 model plus the
  fast-block int8 cache, not a leak.
- The WebUI server requires its normal login token for authenticated POSTs; the
  `llms` list is exposed in `/api/state`.
