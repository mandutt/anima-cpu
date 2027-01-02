# anima-cpu

**English** | [한국어](README.ko.md) | [日本語](README.ja.md) | [简体中文](README.zh.md)

## Independent work in this fork

This is a personal fork of [sepiablue-ai/anima-cpu](https://github.com/sepiablue-ai/anima-cpu) based on upstream **v1.6**. The upstream documentation follows below; the WebUI has small fork additions, and the engine work is published as reference patches and notes.

**Purpose**

- Make Anima Turbo v1.1 practical on **server-grade Intel Xeon CPU** environments (with **AVX/AVX-512 and AMX**, mostly VPS specifications), with deterministic acceleration, without a GPU.
- Extend the fast-block engine with an AMX-INT8 DiT path, bit-identical AVX-512 twin kernels, attention/VAE fusion, and Q8_0 GGUF support; measure it against a true BF16 DiT + BF16 text reference.
- Reduce RAM without sacrificing speed or quality: `att32` pages out original mmap weight pages after the fast-block int8 cache is built (`madvise(MADV_PAGEOUT)`). On 512x512 1-step CLI, peak RSS dropped **3677 -> 2665 MB** with bit-identical output; WebUI q6_K RSS dropped **4486 -> 3733 MB**.
- Make the text encoder selectable in the WebUI (Settings -> Engine -> Text encoder) and evaluate Qwen3-0.6B quantizations. Default is q6_K; BF16 stays selectable for maximum fidelity (about **+1.65 dB** average at 1-step multi-prompt, at **+675 MB RAM** and no measurable speed penalty in our tests).

**Why Intel SMT matters here**

The test VPS exposes 2 physical cores with 2 SMT threads each (4 logical CPUs). With a 2-thread generator (`-t 2`), the sibling logical CPUs are mostly left over. On Intel CPUs with AMX, the AMX TMUL unit is separate from the AVX-512 FMA path: in our microbenchmark an AVX-512 loop on one sibling held about 100% while AMX-INT8 ran at about 96% on the sibling. The goal of this fork is to turn that otherwise idle SMT capacity into speed by running AMX-INT8 tiles there (with a bit-identical AVX-512 VNNI twin path for deterministic results), instead of merely adding more threads to the same AVX-512 units.

**Measured speed vs the upstream engine**

Same test VPS (2 threads, 512x512, seed 77, Q8_0 DiT + q6_K text), upstream original `sd-cli` vs this fork's `att32` `sd-cli`. Runs were sequential and interleaved; host load varies between runs.

| Steps | Upstream original (sample / wall) | This fork att32 (sample / wall) | Speedup (sample / wall) |
|---|---:|---:|---:|
| 1 | 26.18-27.76 s / 28.17-29.56 s | **4.68-4.87 s / 5.44-5.77 s** | **~5.6x / ~5.1x** |
| 4 | 100.40 s / 102.11 s | **12.90 s / 13.71 s** | **~7.8x / ~7.4x** |

The upstream original is the unmodified engine shipped at the start of this work; the fork's speedup comes from the fast-block int8/AMX path, Q8 fast matmul, attention/VAE fusion and pageout. Use the same Q8+q6 models on both sides for a fair engine comparison.

**RAM trade-off and pageout**

Upstream anima-cpu defaults to Anima Q4 + Qwen3 q4, while this fork's default setup uses **Anima Q8_0 + Qwen3 q6_K** for closer image fidelity. That change increases RAM use (larger DiT weights plus the fast-block int8 cache). To offset it, `att32` pages out original mmap weight pages after building the cache: CLI peak RSS dropped **3677 -> 2665 MB** and WebUI q6_K `sd-server` RSS dropped **4486 -> 3733 MB**, with bit-identical output and no measurable speed loss. Even after this optimization, the Q8+q6 default still uses more RAM than upstream's original Q4+q4 baseline (about 1.43GB peak RSS in the original engine); that increase is the cost of the higher-precision default, not a leak.

**Measured performance vs upstream reference**

Upstream columns reproduce the measurements in the upstream README (Muse VM, shared AMD EPYC 9D25, published Q4_K_M model + q4 text). Fork columns were measured on the test VPS (2 threads, `-t 2`) with this fork's default **Anima Turbo v1.1 Q8_0 DiT + Qwen3-0.6B q6_K text**, `--cfg-scale 1`, euler/beta, 4 steps, seed 42, `--mmap` with pageout. Fork times are total wall time from process start to saved PNG; one run each unless noted; host load varies. Hardware and default models differ, so compare rows within each column rather than absolute times across columns.

| Setting | Upstream v1.2 (Muse) | Upstream v1.1 (Muse) | This fork (test VPS, Q8+q6) |
|---|---:|---:|---:|
| 512×512, 4 steps | 1 min 16 s (low free RAM: 1 min 32 s) | 1 min 31 s | **17.4–21.9 s** (2 runs, refreshed) |
| 832×1216, two stages (t2i) | 2 min 09 s to 2 min 19 s | 2 min 58 s to 3 min 15 s (busy: 5 min 10 s) | **26.6 s** (refreshed) |
| 832×1216, two stages (character LoRA) | 3 min 05 s | 3 min 20 s | not measured |
| 832×1216, two stages (SnapRef, cache hit) | 3 min 11 s (first: 3 min 45 s) | 3 min 47 s | **32.8 s** |
| 512×512, character LoRA | not measured | 2 min 38 s (busy) | not measured |
| 512×512, SnapRef, first / next image | not measured | 3 min 15 s to 3 min 28 s / 2 min 38 s (busy) | **29.3 s / 20.1 s** |

**832×1216 fast mode vs normal (4 steps)**

| Condition (832×1216) | Upstream Normal (Muse) | Upstream Fast (Muse) | Upstream Change | This fork Normal | This fork Fast | Fork Change |
|---|---:|---:|---:|---:|---:|---:|
| t2i | 127.6 s | 77.7 s | -39% | **26.6 s** | **18.2 s** | **-32%** |
| t2i, full body (one small face redrawn) | 114.5 s | 92.1 s | -20% | 28.6 s | 19.7 s | -31% |
| Character LoRA | 126.6 s | 79.6 s | -37% | not measured | not measured | - |
| SnapRef | 154.7 s | 95.8 s | -38% | 32.8 s | 26.1 s | -20% |

SnapRef used `snapref_v3.safetensors` with the reference image `docs/images/snapref_reference.png`; cache hits reuse the saved analysis. Fork timings were refreshed on 2027-01-02 with the current fast-block build: the 512×512 row is two runs (range shown); all other fork rows are one run each (host load varies). Character LoRA timings were not measured because the test assets contain no character LoRA. Upstream v1.2/v1.1 and v1.5 figures are transcribed from the upstream README below.

A test-issued official style LoRA (`anima-greg-rutkowski-style`) was used to validate LoRA support: 896/896 diffusion tensors were applied in forward mode. On the test VPS, 512x512 4-step style LoRA ran through the fast-block AMX path (refreshed run: wall ~18.7 s, sample 17.8 s; an earlier paired check gave ~19.9 s sample vs ~34.4 s generic fallback, host load varied); repeated runs and forced AVX-512 twin gave **MSE 0** (bit-identical under the same fast-block conditions). `--fast` 832x1216 4-step with the style LoRA completed normally (refreshed run: wall ~27.0 s, sample 19.7 s; Steppe upscaler and face detection ran, confidence 1.000). The Character LoRA rows remain not measured because no character LoRA asset was available; the style-LoRA output deliberately differs from no-LoRA.
All `--fast` benchmark rows use the 4-step timing protocol (with the `qwen3-q6_K` text encoder); they are performance measurements, not quality references. Low-step fast outputs can show local hand, hair and lineart artifacts. For quality checks use the production BF16 text encoder (`qwen_3_06b_base.safetensors`) with 8 steps or normal two-stage: [4-step BF16 example](docs/images/fast_bf16_4step_example.png), [8-step BF16 example](docs/images/fast_bf16_8step_example.png) (same prompt and seed).

**What is here**

- `webui/`: text-encoder dropdown, auto priority `q6_K -> BF16 -> q4`, q8 prefetch, and related WebUI changes.
- `patches/independent/stable-diffusion-att32.patch` and `patches/independent/ggml-att32.patch`: reference patches against `sepiablue-ai/stable-diffusion.cpp` branch `anima-lowmem` (base `8ce5f18e5bd9`) and `leejet/ggml` (`5db9ef6`); apply/build instructions are in `patches/independent/README.md`.
- `docs/independent-amx-q8.md`: measurements, precision findings, and caveats.

**Scope and caveats**

- No models or binaries are included; model and upstream licenses remain unchanged.
- The reference patches were developed against `anima-lowmem` base `8ce5f18`. They also apply cleanly on upstream v1.5 (`anima-lowmem-8` / `9aeabbd`, ggml `5db9ef6`, plus upstream `avx_vnni_ggml.patch` applied after ours). A build of that merge was tested: normal 512x512 output was bit-identical to att32, and `--fast` (832x1216, including small-face refinement) worked in both CLI and the fork WebUI. `--no-mmap` automatically disables pageout: a `/proc/self/maps` guard only pages out file-backed mappings, so with `--no-mmap` peak RSS stays about 4 GB and sampling stays about 4.3 s (no swap slowdown), with bit-identical output. Pageout remains active in the default mmap mode (peak RSS about 2.7 GB vs 4 GB off); `SD_WQ_PAGEOUT=0` disables it explicitly.
- The upstream `install.sh` and v1.6 documentation below remain the authoritative instructions for installing the normal upstream release.

---

**Version: v1.6** ([changes](#changes); not related to the number of the model, Anima Turbo v1.1)

Steps and scripts for generating Anima illustrations on a CPU-only machine without a GPU (such as a Muse VM with about 1.1 GB of free memory).

This is an unofficial project, not affiliated with Anima's developer (CircleStone Labs), stable-diffusion.cpp or SnapRef.

## What it does

- Generates Anima illustrations on the CPU alone with stable-diffusion.cpp (sd-cli) and a minimal set of models
- Measured on a Muse VM (the current Q4 model, AMD EPYC 9D25 / `zen4`). Muse's CPUs are shared, so times vary by nearly 2× with the load and free memory:

  | Setting | v1.2 (CPU idle) | v1.1 reference |
  |---|---|---|
  | 512×512, 4 steps | 1 min 16 s (low free RAM: 1 min 32 s) | 1 min 31 s |
  | 832×1216, two stages (t2i) | 2 min 09 s to 2 min 19 s | 2 min 58 s to 3 min 15 s (busy: 5 min 10 s) |
  | 832×1216, two stages (character LoRA) | 3 min 05 s | 3 min 20 s |
  | 832×1216, two stages (SnapRef, cache hit) | 3 min 11 s (first: 3 min 45 s) | 3 min 47 s |
  | 512×512, character LoRA | not measured | 2 min 38 s (busy) |
  | 512×512, SnapRef, first / next image | not measured | 3 min 15 s to 3 min 28 s / 2 min 38 s (busy) |

  The v1.2 figures were measured with `anima-lowmem-6` (2026-12-27, EPYC 9D25). See the comparison below and [docs/benchmarks.md](docs/benchmarks.md) for the same-host comparison and details.
  v1.3 draws the same images in even less time. It was measured under different conditions, so it is not in this table but in [v1.2 vs v1.3](#v12-vs-v13-two-stage-8321216-measured-on-muse-2026-12-29).
  - Large images such as 832×1216 take about 40% of the time in two stages: drawn at half size, then enlarged and finished (measured on Muse: about 7 min in one stage → 2 min 58 s to 3 min 15 s in v1.1 → 2 min 09 s to 2 min 19 s in v1.2). In v1.2 `--vae-tiling` is no longer needed. The composition differs from one stage for the same seed
  - A character LoRA used to make it about 1.3 times longer (Q3); on WSL2 (512×512) it adds almost nothing, and on Muse (two-stage 832×1216) it went from 200.4 s in v1.1 to 184.7 s in v1.2 (-8%)
- Converts character LoRAs in sd-scripts or ComfyUI format to the sd.cpp format so they can be applied (`tools/convert_lora.py`; see SKILL.md)
- **Draws the character of one reference picture, without a LoRA** ([SnapRef](https://github.com/ArcAnima/SnapRef) v3, ported to sd.cpp: `-r picture --snapref snapref_v3.safetensors`). From the second image of the same picture on, what was read from it is reused, which takes less time (measured on Muse: 3 min 45 s → 3 min 11 s at two-stage 832×1216 in v1.2; 3 min 15 s → 2 min 38 s at 512×512 busy in v1.1)
- **A fast engine: the same images, to the last pixel, in less time** (for CPUs with AVX-512 VNNI; at 832×1216, 23 to 27% less on Muse and about 50% less on a Ryzen AI Max+ 395; part of the released sd-cli since v1.3, nothing to set up, see [below](#the-fast-engine-avx-512))
- **A fast mode for large images** (`--fast`; 37 to 39% less time at 832×1216 on Muse; since v1.5, see [below](#fast-mode---fast-since-v15))
- **A high-quality mode: cleaner lines in large images** (about twice the normal time; since v1.6, see [below](#high-quality-mode-since-v16))
- **A WebUI to draw, browse and search in the browser** (for desktop computers; `webui.sh` starts it, with nothing more to install, see [below](#webui))

## Fast mode (`--fast`, since v1.5)

Draws large images such as 832×1216 in less time than the usual two stages. It draws at half the width and height and doubles that with [Steppe](https://huggingface.co/TensorForger/Steppe-Wan2.1) (20M, 1 step). Where faces are small, as in a full-body picture, it finds them and redraws up to two.

```sh
bin-lowmem/sd-cli (the usual options) -W 832 -H 1216 --fast -o outputs/fast.png
```

Measured on Muse (2026-12-31, AMD EPYC 9D25, 4 steps, `-t 2`, seed 42, once each):

| Condition (832×1216) | Normal (two stages) | Fast | Change |
|---|---:|---:|---:|
| t2i | 127.6 s | **77.7 s** | -39% |
| t2i, full body (one small face redrawn) | 114.5 s | **92.1 s** | -20% |
| Character LoRA | 126.6 s | **79.6 s** | -37% |
| SnapRef | 154.7 s | **95.8 s** | -38% |

- **The image differs from the normal one.** The finishing step is left out, so the normal mode tends to show more detail. Images of the normal mode are the same as before.
- Redrawing a small face takes about 16 seconds each on Muse. `--no-face-fix` turns it off.
- Give the final size to `-W` and `-H`. It cannot be combined with `--hires`.
- Below 980,000 pixels the normal mode is used by itself. The last line says which one drew the image: `832x1216 fast` or `normal`.
- Write the eye colour in the prompt; otherwise eyes tend to turn out brown.
- It took at most 46 MB more memory on Muse.

## High-quality mode (since v1.6)

Draws 832×1216 images with cleaner lines than the normal two-stage way, in about twice the time. It draws 4 steps at half the width and height, makes the picture twice as large with Steppe, as the fast mode does, and then draws 4 finishing steps (the normal mode draws 1).

Ask an agent to draw "in high quality". To run it yourself, use this in the folder with the models (`~/anima`):

```sh
bin-lowmem/sd-cli (the usual options) -W 416 -H 608 --steps 4 \
  --hires --hires-width 832 --hires-height 1216 \
  --hires-upscaler steppe-wan21 --hires-upscalers-dir . \
  --hires-sigmas 0.8,0.6,0.4,0.2,0.0 -o outputs/hq.png
```

Measured on Muse (AMD EPYC 9D25, `-t 2`, one run each; on 2027-01-02 except where marked \*):

| 832×1216 | Normal (two-stage) | High quality | Time |
|---|---:|---:|---:|
| t2i, one person, upper body | 110.3 s | 250.7 s | 2.27× |
| t2i, three people, full body | 137.0 s | 267.7 s | 1.95× |
| Character LoRA | 126.6 s \* | 276.6 s | 2.18× |
| SnapRef (new reference picture) | 140.6 s \* | 305.6 s | 2.17× |

\* These normal-mode times were measured on other days: the character LoRA with v1.5 on 2026-12-31, and SnapRef with a build from before the release of v1.5.1 on 2027-01-01. The prompt, the seed and the kind of CPU are the same as for high quality.

Normal is on the left and high quality on the right. The same areas are enlarged on both sides, chosen where the difference is easy to see. The version used for the normal side is given under each picture (v1.5.1 where none is given).

<img src="docs/images/muse_v16_high_quality_1_detective.jpg" width="720" alt="Normal and high quality compared (detective)">

<img src="docs/images/muse_v16_high_quality_2_character_lora.jpg" width="720" alt="Normal and high quality compared (character LoRA)">

<img src="docs/images/muse_v16_high_quality_3_snapref.jpg" width="720" alt="Normal and high quality compared (SnapRef)">

<img src="docs/images/muse_v16_high_quality_4_three_girls.jpg" width="720" alt="Normal and high quality compared (three people)">

- The composition is nearly that of the normal mode, but colours, small objects and other contents change a little.
- Broken hands and arms can still appear.
- On Muse the peak of anonymous memory was 28 to 33 MB higher than in the normal mode.
- The last line says `832x1216 normal`, as in the normal mode.
- It cannot be used from the WebUI yet.

## v1.2 vs v1.3 (two-stage 832×1216, measured on Muse, 2026-12-29)

<img src="docs/images/muse_v12_vs_v13_832x1216.jpg" width="560" alt="v1.2 vs v1.3 comparison (upper part of the 832x1216 images)">

The picture shows only the upper part of the 832×1216 portrait images, cropped, scaled down and placed side by side.

Measured on the same Muse VM (AMD EPYC 9D25, `libggml-cpu-zen4.so`, published Q4_K_M, 4 + 1 steps, `--cfg-scale 1`, euler/beta, `-t 2`, seed 42) with the released sd-cli of each version:

| Condition (two-stage 832×1216) | v1.2 (`anima-lowmem-6`) | v1.3 (`anima-lowmem-7`) | Change |
|---|---:|---:|---:|
| t2i (mean of 2 runs) | 134.4 s | **103.7 s** | **-23%** |
| Character LoRA | 147.4 s | **108.3 s** | **-27%** |
| SnapRef (new reference picture) | 176.1 s | **130.5 s** | **-26%** |

- In all three cases the images of v1.2 and v1.3 are the same to the last pixel (compared on the original PNGs written by sd-cli).
- The character LoRA and SnapRef figures are from one run each. Muse's CPU is shared, so times change from run to run.

## v1.1 vs v1.2 (two-stage 832×1216, measured on Muse, 2026-12-27)

<img src="docs/images/muse_v11_vs_v12_832x1216.jpg" width="560" alt="v1.1 vs v1.2 832x1216 comparison">

Measured on the same Muse VM host (AMD EPYC 9D25, `libggml-cpu-zen4.so`, published Q4_K_M, 4 + 1 steps, `--cfg-scale 1`, euler/beta, `-t 2`), using each version's standard settings (v1.1 with `--vae-tiling`, v1.2 without `--vae-tiling`):

| Condition (two-stage 832×1216) | v1.1 (`anima-lowmem-5`) | v1.2 (`anima-lowmem-6`) | Speedup |
|---|---:|---:|---:|
| t2i (seed 42) | 177.5 s | **139.1 s** | **-22%** |
| Character LoRA (seed 45) | 200.4 s | **184.7 s** | **-8%** |
| SnapRef (seed 42, cache hit) | 227.4 s | **190.5 s** | **-16%** |

- VAE decoding dropped from about 24 s to about 14 s in all three cases while cutting peak anonymous memory from 2316 MiB to 477 MiB without `--vae-tiling`.
- Composition matches across all three cases with no breakdown (small details shift slightly due to `trim_text.patch` and AVX-512 BF16 flash-attention rounding).
- A SnapRef cache saved under v1.1 with `--vae-tiling` is recreated once when `--vae-tiling` is removed in v1.2 (later runs reuse the new cache and produce byte-identical images).

## From Q3 to Q4 (measured on WSL2, 2026-12-22)

**The Q4 figures in this section are from our own Q4 build (1316 MB).** install.sh fetches the published Q4_K_M (1384 MB), which is quantized differently; the items in this table have not been measured for it (for its time on Muse, see the table above).

| | Before (Q3) | Now (Q4 + low-memory sd-cli) |
|---|---|---|
| Closeness to the unquantized model (PSNR, mean of 6 prompts) | 12.3 dB | 16.7 dB |
| Peak memory | 1876 MiB | about 1140 MiB (while sampling; about 250 MiB while decoding) |
| Sampling (memory limit 1000 MB / 800 MB) | 83.7 s / 84.7 s | 86.6 s / 84.4 s |

- The model is about 290 MB larger (the published one about 360 MB), but weights needed only once are released first and only what does not fit in free memory is streamed from the disk, so sampling memory and time stay about the same.
- Decoding skips the frames it would throw away and takes about 30% less time (7.8 s → 5.4 s on WSL2). The images do not change.
- Arms and hands can still break. The unquantized model does it too.
- The pixels are exactly as sd-cli wrote them; only the generation info embedded in the PNG was removed.

## Examples (earlier Q3, measured on Muse, 2026-12-13)

<img src="docs/images/muse_512x512_4step.png" width="384" alt="An example">

- 512×512, 4 steps, `--cfg-scale 1`, euler, `-t 2`: 149.9 s (sampling 122.6 s, decode 24.4 s), while Muse's CPU was busy.
- With a character LoRA under the same conditions: 198.1 s (sampling 168.0 s, decode 24.6 s), about 1.3 times longer.
- The pixels are exactly as sd-cli wrote them (no resizing or retouching); only the generation info sd-cli embeds in the PNG (the prompt and so on) was removed.

## A character from a reference picture (SnapRef, earlier Q3, measured on WSL2, 2026-12-17)

<img src="docs/images/snapref_reference.png" width="256" alt="Reference picture"> <img src="docs/images/wsl_snapref_512x512_4step.png" width="256" alt="With SnapRef"> <img src="docs/images/wsl_nosnapref_512x512_4step.png" width="256" alt="Without SnapRef">

From left: the reference picture, with SnapRef, without SnapRef (same prompt and seed). The prompt names no hair, eyes or clothes, only the scene (`1girl, solo, upper body, sitting at a cafe table, holding a coffee cup, ...`).

- 512×512, 4 steps, `--cfg-scale 1`, euler, `-t 2` (Intel Core i3-12100F, WSL2): 78.7 s without SnapRef, 115.6 s with it (23.9 s of which is the reference pass).
- sd-cli shrinks the reference picture to about 512×512 (0.25 megapixels, aspect kept, never enlarged).
- The port gives the same results as the official SnapRef node for ComfyUI: with the same model and seed, ComfyUI and sd.cpp differ as little as they do without SnapRef (PSNR 35.1 dB). Details in [docs/benchmarks.md](docs/benchmarks.md).
- The pixels are exactly as sd-cli wrote them; only the generation info embedded in the PNG was removed.

## Installation

For Linux x86_64. Requires `curl`, `sha256sum`, and either `unzip` or `python3` to extract the zip. The released sd-cli runs with glibc 2.38 or later (Ubuntu 24.04, Debian 13 and others); it does not start on Ubuntu 22.04 or Debian 12.

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- Puts sd-cli (in `bin-lowmem/`) and the models in `~/anima/` (change with the `ANIMA_HOME` environment variable). About 2.1 GB in total. An earlier `bin/`, `bin-snapref/` and `anima-q3.gguf` are left alone.
- Files in the repository's `assets/` are used instead of being downloaded (with the same SHA256 check).
- Checks the SHA256 of every file. Safe to run any number of times: files already in place are not downloaded again, and an interrupted download resumes where it stopped.
- sd-cli needs `libgomp.so.1`. Where it is missing, install.sh stops; install it with `sudo apt install libgomp1` or similar.
- To draw a character from a reference picture (SnapRef), run `bash ~/anima-cpu/install.sh --snapref` once: it adds the SnapRef v3 adapter (764 MB). Without `--snapref` nothing is added and everything stays as before.

### Updating (from v1.2 or earlier)

Run `git pull`, then `install.sh` again:

```sh
git -C ~/anima-cpu pull
bash ~/anima-cpu/install.sh
```

- Only what has changed is downloaded. From v1.2 to v1.3 that is sd-cli (about 36 MB); the models, LoRAs and your images stay as they are. From v1.4 to v1.5 it is sd-cli (about 39 MB) and the upscaling model of the fast mode (39 MB). From v1.5 to v1.5.1 it is only sd-cli (about 39 MB). From v1.5.1 to v1.6 nothing is downloaded.
- When an agent uses this as a skill, updates are automatic: the skill has it run both commands every time before drawing.

### What install.sh does

So that you can check it before running it:

- **Downloads:** the release of the sd.cpp fork (the sd-cli zip), four Hugging Face repositories (Q4 model, text encoder, VAE and the upscaling model of the fast mode), and madebyollin/taehv on GitHub (the tiny VAE). With `--snapref`, also SnapRef v3 on Hugging Face. See the Contents table below.
- **Checks:** every file is compared with the SHA256 written in install.sh before it is put in place, and is not put in place if it does not match.
- **Writes to:** `~/anima/` only (change it with `ANIMA_HOME`). It does not use sudo.
- **Runs:** the extracted sd-cli once with `--version`, to check that it starts.

## Generating

After installing, the steps are in [skills/anima-cpu/SKILL.md](skills/anima-cpu/SKILL.md): command examples and converting LoRAs. It is also in the format of a skill for agents such as Claude.

## The fast engine (AVX-512)

By [robustonian](https://github.com/robustonian) ([PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2)). It is part of the released sd-cli since v1.3, and CPUs that support it use it by themselves.

It makes drawing and decoding faster on CPUs with AVX-512 VNNI (AMD Zen 4 / Zen 5, Intel Ice Lake, Cascade Lake and later server CPUs, among others). The images are **the same as those of v1.2, to the last pixel**. Other CPUs go on with the original code and draw the same images. How much time it saves depends on the CPU and on how busy it is.

Measured on 2026-12-29, with builds from before the release that have the same patches as v1.3. For the released v1.3 on Muse, see [v1.2 vs v1.3](#v12-vs-v13-two-stage-8321216-measured-on-muse-2026-12-29):

| | v1.2 | Fast engine | Change |
|---|---:|---:|---:|
| Muse, 832×1216, t2i | 154.5 s | **116.8 s** | -24% |
| Muse, 832×1216, character LoRA | 151.5 s | **128.7 s** | -15% |
| Muse, 832×1216, SnapRef | 218.7 s | **167.1 s** | -24% |
| Ryzen, 512×512, 4 steps | 5.09 s | **2.52 s** | -50% |
| Ryzen, 832×1216, two stages | 11.14 s | **5.52 s** | -50% |
| Ryzen, 512×512, character LoRA | 7.47 s | **3.24 s** | -57% |
| Ryzen, 832×1216, two stages, character LoRA | 13.86 s | **6.74 s** | -51% |
| Ryzen, 512×512, SnapRef (second image on) | 6.97 s | **3.10 s** | -56% |

Muse's CPU is shared, so its times change from run to run. The Ryzen is an AI Max+ 395 (16 cores, set to 54 W): `sd-cli` from start to saved file, the two in turn, 3 runs each after a rest of 8 s, medians.

On the Ryzen, the peak anonymous memory went from 219 to 172 MB at 512×512, from 518 to 495 MB at 832×1216 and from 725 to 194 MB with SnapRef from the second image on. Reading a new reference picture takes slightly more, 894 instead of 830 MB. CPUs without AVX-512 BF16 (Ice Lake, Cascade Lake and others) gain less: about 30% less time in virtual machines on this Ryzen.

- **Turning it off:** `SD_FAST_BLOCK=0`, `SD_FAST_CONV=0` and `SD_FAST_MATMUL=0` go back to the original code for each part (the image is the same).
- **Checked:** every pixel is the same in 55 combinations of size, steps, CFG, LoRAs, init images, SnapRef and other options, with GCC 11 to 15, and on four kinds of CPUs in virtual machines (Zen 4, Cooper Lake, Ice Lake, Cascade Lake). The images are the same on Muse, on a Core i3-12100F without AVX-512 (the published Q4_K_M) and on a Xeon with AMX (Sapphire Rapids). Machines other than those named here have not been tried yet. How it works and how it was measured: [docs/benchmarks.md](docs/benchmarks.md#the-fast-engine-2026-12-29).

## WebUI

<img src="docs/images/webui.jpg" width="720" alt="The WebUI">

```sh
bash ~/anima-cpu/webui.sh
```

The browser opens `http://127.0.0.1:7860/`. It runs on Python's standard library alone, so there is nothing to install after `install.sh`. It is meant for desktop computers; on Muse's VM, only starting it was checked.

- A prompt field with suggestions, live previews, a queue, LoRAs, reference pictures, redrawing of whole pictures or painted parts, refining, comparison tables
- Searching, filtering and comparing what you drew (also with `sd-cli` or ComfyUI); a search takes a few milliseconds even among 10,000 pictures
- CPU, memory and temperature, measured only while you look
- Lets go of the model when idle, so that the memory is free
- Only the computer it runs on can open the page. With `--lan`, computers and phones in the same network can, too, at an address with a key that is printed at the start

How to use it, and measurements: [docs/webui.en.md](docs/webui.en.md).

## Notes for Muse

- **Muse's chat replies slow down while installing and while generating.** Muse's VM has shared CPUs (worth about 1.5 cores), and the agent itself runs on the same VM's CPU and memory. Installing takes a few minutes and each image about 1.5 to 3.5 minutes (longer when busy or depending on settings and host CPU); expect the chat to respond sluggishly meanwhile.
- Generate one image at a time, in the foreground (two at once run out of memory and get killed).

## Contents (models are not bundled)

The model files are not part of this repository. install.sh fetches them from the sources below (Anima and Qwen3 are GGUF quantizations by third parties).

| Saved as | What | Source |
|---|---|---|
| `anima-q4.gguf` | Anima Turbo v1.1 Q4_K_M (about 1.4 GB) | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S (about 366 MB, text encoder) | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae (243 MB) | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1 (22 MB, tiny VAE; full VAE 179 s → 27 s initially, ~4 s at 512×512 and ~14 s at 832×1216 in v1.2) | madebyollin/taehv (GitHub) |
| `snapref_v3.safetensors` | SnapRef v3 adapter (764 MB, only with `--snapref`) | 0ppxnhximxr/snapref-v3 |
| `steppe-wan21.safetensors` | Steppe Wan2.1 20M (39 MB, the upscaling model of the fast and the high-quality mode) | TensorForger/Steppe-Wan2.1 |
| `bin-lowmem/` | stable-diffusion.cpp `master-1239-786ac39` with SnapRef, the low-memory change and the fast engine, Linux x86_64 CPU build (below) | sepiablue-ai/stable-diffusion.cpp (fork) |

### The sd-cli in bin-lowmem/

[sepiablue-ai/stable-diffusion.cpp](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-snapref) (branch `anima-snapref`, c449be7), which has SnapRef ported to it, with [patches/anima_lowmem.patch](patches/anima_lowmem.patch) (low memory), [patches/tae_skip_frames.patch](patches/tae_skip_frames.patch) (less work in decoding), [patches/modulate_simd.patch](patches/modulate_simd.patch) and [patches/ggml_attention.patch](patches/ggml_attention.patch) (less work in sampling; apply the latter inside `ggml`), [patches/snapref_cache.patch](patches/snapref_cache.patch) (saves and reuses what SnapRef reads from the picture), [patches/tae_bands.patch](patches/tae_bands.patch) (decodes in bands of rows, with less memory), [patches/trim_text.patch](patches/trim_text.patch) (leaves out the padding of the text) and [patches/ggml_cpu_opt.patch](patches/ggml_cpu_opt.patch) (row-parallel sequential `im2col`, AVX-512/AVX2 `quantize_row_q8_K`, AVX-512 BF16 flash attention, and hoisted SoftMax reduction; apply inside `ggml` after `ggml_attention.patch`) applied in this order and built with the CMake options of the upstream Linux release plus `GGML_LLAMAFILE=ON` (faster LoRAs and decoding; the rounding order changes, so images differ very slightly from earlier builds). `trim_text.patch` and AVX-512 BF16 flash attention change the rounding very slightly, and with 4 steps the details of an image differ from v1.1 for the same seed (no loss of quality was seen). `SD_ANIMA_LOWMEM=0` turns the low-memory change off, and `SD_ANIMA_RAM_MB=N` sets the memory for the weights (default: available memory − 300 MB). `SD_ANIMA_TRIM_TEXT=0` keeps the text padding, `SD_TAE_BAND_MB=0` turns off banded decoding, and `SD_FA_BF16=0` turns off AVX-512 BF16 flash attention. With SnapRef the peak memory is 2034 MiB for the first image of a picture and 1389 MiB for later ones (512×512, WSL2).

v1.3 adds the two patches of the fast engine, [patches/fast_engine.patch](patches/fast_engine.patch) and [patches/fast_ggml.patch](patches/fast_ggml.patch) (applied inside `ggml`, after the other two). Matrix products, self-attention, cross-attention, feed-forward (LoRAs and SnapRef included) and convolutions are each computed as one operation, without writing the values in between to memory. The order of additions and roundings is that of the original code, so the result does not change. The source with the patches for sd.cpp applied is the branch [anima-lowmem](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem) of the fork.

v1.5 adds the fast mode with its redrawing of faces, and [patches/avx_vnni_ggml.patch](patches/avx_vnni_ggml.patch) for CPUs with AVX-VNNI (applied inside `ggml`, after `fast_ggml.patch`). The source for sd.cpp is the branch [anima-lowmem-8](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-8) of the fork.

v1.5.1 changes what happens when little memory is free ([changes](#v151-2027-01-01)). The source for sd.cpp is the branch [anima-lowmem-9](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-9) of the fork; the patches for `ggml` are those of v1.5. `SD_SNAPREF_DIRECT_CAPTURE=0` turns off the lower memory use when a new reference picture is read.

The sd-cli of v1.6 is that of v1.5.1 (`anima-lowmem-9`). The high-quality mode combines options that it already has.

## License

The files in this repository (scripts and documentation) are under the [MIT License](LICENSE). It covers only the files in this repository: the models and stable-diffusion.cpp that install.sh downloads are under the licenses of their own sources.

The sd-cli in `bin-lowmem/` is a fork of stable-diffusion.cpp (MIT License) that includes code ported from SnapRef (Apache-2.0); the license notices are in the fork and in its zip. The SnapRef v3 adapter is under the same CircleStone Labs Non-Commercial License as Anima. Steppe, used by the fast mode, and the face detector in the zip (converted from [light-anime-face-detector](https://github.com/cheese-roll/light-anime-face-detector)) are under the MIT License.

`anima-q4.gguf` is a version of Anima Turbo v1.1 modified (quantized) by a third party and not an official product.

Anima is under the CircleStone Labs Non-Commercial License. The model and its derivatives (including LoRAs) are for non-commercial use only. A LoRA converted with `tools/convert_lora.py` is a derivative of the original LoRA, so it is also for non-commercial use only. The generated images (Outputs) themselves are stated to be usable commercially. See the official model card and LICENSE for details.

## Status

- **Muse's VM (2026-12-27, v1.2, the published Q4_K_M):** fresh install (`install.sh --snapref`), 512×512 (1 min 16 s, peak anonymous memory 205 MiB), and two-stage 832×1216 (t2i 2 min 09 s to 2 min 19 s, peak anonymous memory 477 MiB; character LoRA 3 min 05 s; SnapRef cache hit 3 min 11 s) were checked on AMD EPYC 9D25 (`zen4`). Two-stage 832×1216, character LoRA, and SnapRef were also verified to complete on an Intel Xeon Platinum 8321HC (`cooperlake`) host.
- **Muse's VM (2026-12-29, v1.3, AMD EPYC 9D25 / `zen4`):** two-stage 832×1216 with t2i, a character LoRA and SnapRef (a new reference picture): the same images as v1.2 to the last pixel, in 23 to 27% less time.
- **Muse's VM (2026-12-31, a build from before the release of v1.5):** 832×1216 with t2i, a character LoRA and SnapRef were checked in the normal and the fast mode. The images of the normal mode are the same as in v1.4 to the last pixel.
- **Muse's VM (2027-01-01, a build from before the release of v1.5.1, AMD EPYC 9D25):** 10 pairs of images at 832×1216 (normal mode, fast mode, and SnapRef with a new reference picture) were drawn with v1.5 and v1.5.1 under the same conditions. 9 pairs are the same to the last pixel. In the one pair where the decoding was split in two, colours differ by 1/255 at most.
- **WSL2 (Ubuntu 24.04, v1.2):** 512×512, 832×1216 in two stages, a character LoRA, SnapRef, and offline install were checked with a Q4 of Anima base.
- **WSL2 (Ubuntu 24.04, Core i3-12100F, no AVX-512, v1.3):** a new installation into an empty folder, updating from v1.2, and the same images as v1.2 to the last pixel with the published Q4_K_M (512×512, 832×1216 in two stages, a character LoRA, SnapRef) were checked.
- **WSL2 (Ubuntu 24.04, Core i3-12100F, WebUI, 2026-12-30):** opened in the browser of Windows; the images are the same as those of `sd-cli` to the last pixel (512×512, 832×1216 in two stages, a character LoRA, SnapRef).
- **AMD Ryzen AI Max+ 395 (Ubuntu 24.04, 2026-12-29):** the fast engine, and the WebUI with v1.3, were checked by robustonian.

## Changes

### v1.6 (2027-01-02)

- A high-quality mode that gives 832×1216 images cleaner lines, in about twice the normal time (110 → 251 s and 137 → 268 s on Muse, one run each). Ask an agent to draw in high quality ([details](#high-quality-mode-since-v16))
- sd-cli and the models are those of v1.5.1. Images of the normal and the fast mode do not change

### v1.5.1 (2027-01-01)

More images are finished when little memory is free. They are drawn the same way as in v1.5.

- When memory is short, the picture is decoded in two parts, an upper and a lower one, by itself. At 832×1216 in the fast mode the peak of anonymous memory went from 509 to 329 MB (Muse, one run each). Colours of such an image can differ very slightly (3/255 at most where checked; more around a small face that is redrawn). From the research and proposal of [koxn-dev](https://github.com/koxn-dev) ([issue #8](https://github.com/sepiablue-ai/anima-cpu/issues/8))
- SnapRef takes less memory for the first image with a new reference picture: the peak of anonymous memory went from 884 to 573 MB (Muse, 832×1216, one run each). The images stay the same. Contributed by [aldier-g](https://github.com/aldier-g) ([PR #6](https://github.com/sepiablue-ai/anima-cpu/pull/6))
- Drawing could stop for lack of memory because of an estimate that counted memory which is never used. That is now only a warning
- With very little free memory it can still stop partway, above all when the fast mode redraws a small face and when SnapRef loads a reference picture. If that happens, wait a little and draw again. On a PC, closing other heavy programs frees memory

### v1.5 (2026-12-31)

- A fast mode for large images (`--fast`; "Quick" in the WebUI). At 832×1216 on Muse it takes 37 to 39% less time than the normal mode, and 20% less where one small face was redrawn ([details](#fast-mode---fast-since-v15))
- CPUs with AVX-VNNI but no AVX-512 (such as 12th generation Intel Core) draw the same images, to the last pixel, in less time: 90.3 → 59.0 s at 832×1216 on a Core i3-12100F
- Little memory is needed without `--mmap`, too (`--no-mmap` turns that off)
- The log line of a saved image tells its size and whether it was drawn in the normal or the fast mode
- Images of the normal mode are the same as in v1.4

### v1.4 (2026-12-30)

The WebUI was contributed by [robustonian](https://github.com/robustonian) ([PR #3](https://github.com/sepiablue-ai/anima-cpu/pull/3)).

- Added a WebUI to draw, browse and search in the browser (`webui.sh`, [docs/webui.en.md](docs/webui.en.md)). Without it, everything works as before
- sd-cli and the models are the same as in v1.3
- The WebUI and the docs are also in Simplified Chinese ([zhuanqianfish](https://github.com/zhuanqianfish), [PR #4](https://github.com/sepiablue-ai/anima-cpu/pull/4))

### v1.3 (2026-12-29)

The fast engine and the changes to the LoRA converter were contributed by [robustonian](https://github.com/robustonian) ([PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2)).

- The released sd-cli now has the fast engine: on CPUs with AVX-512 VNNI the same images, to the last pixel, in less time (at 832×1216, 23 to 27% less on Muse and about 50% less on a Ryzen AI Max+ 395)
- `tools/convert_lora.py` also reads LoRAs in the ComfyUI format. With `--auto` it converts only when needed and finds a file converted earlier by itself. It needs less memory (142 → 17 MB for a 132 MB LoRA)
- To update, run `git pull` and `install.sh`: only the new sd-cli (`anima-lowmem-7`, about 36 MB) is fetched, and the models stay. A `~/anima/bin-fast/` made with `tools/build_fast.sh` is not used any more and can be deleted

### v1.2 (2026-12-27)

- Less memory for decoding (measured on Muse: anonymous memory 624 → 205 MiB at 512×512, 2316 → 477 MiB at 832×1216). The images do not change, and 832×1216 no longer needs `--vae-tiling`
- Faster decoding via row-parallel sequential `im2col` (measured on Muse: 6.54 → 3.76 s at 512×512, ~24 s tiled / 38.69 s untiled → ~14 s at 832×1216)
- Faster sampling via trimmed text padding, AVX-512/AVX2 `quantize_row_q8_K`, and AVX-512 BF16 flash attention (same-host Muse two-stage 832×1216: t2i 177.5 → 139.1 s [-22%], character LoRA 200.4 → 184.7 s [-8%], SnapRef 227.4 → 190.5 s [-16%]; 512×512 91.3 → 75.7 s). Rounding differs, so the details of an image differ from v1.1 for the same seed (`SD_FA_BF16=0` turns off BF16 flash attention)
- When removing `--vae-tiling`, an existing SnapRef cache is recreated once (later runs reuse the new cache)

### v1.1 (2026-12-23)

- Q4 model instead of Q3
- A low-memory sd-cli that adapts to the free memory
- Faster sampling, decoding and LoRAs
- Two-stage generation for large images such as 832×1216 in less time
- SnapRef saves what it reads from a reference picture and reuses it (the 5 used last are kept)

### v1.0 (2026-12-17)

- Generation with the Q3 model, converting and applying character LoRAs, SnapRef (the character of a reference picture without a LoRA)
