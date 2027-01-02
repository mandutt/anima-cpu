# Measurements

Why anima-cpu's settings are what they are. The skill (`skills/anima-cpu/SKILL.md`) keeps only what an agent acts on; the numbers behind it are here.

Unless stated otherwise: Muse's VM (7.8 GB RAM, AMD CPU with AVX-512 / VNNI / BF16 where sd.cpp picks its `zen4` backend, 4 vCPUs that behave like about 1.5 cores), sd-cli `master-1239-786ac39`, the command in SKILL.md (`-t 2`, seed 42), measured on 2026-12-13.

## Time per image on Muse

Muse's CPUs are shared, so the same command runs at different speeds through the day.

| Setting | CPU idle | CPU busy |
|---|---|---|
| 512×512, 4 steps | 1 min 32 s | about 2 min 25 s (144.6 to 149.9 s) |
| 512×768, 8 steps | about 3 min (2 min 42 s with `--cache-mode easycache`) | about 7 min (421 s, with 385 MB free memory) |
| 512×768, 10 steps | 5 min 7 s | not measured |
| 512×512, 4 steps, with a LoRA | not measured | 198.1 s |

Breakdown of one busy run at 512×512, 4 steps (148.2 s): sampling 118.8 s, VAE decode 25.7 s, prompt encoding about 2 s.

### The slowdown is the VM, not the sd.cpp build

| sd-cli | Same conditions, same time |
|---|---|
| `da52b0f` (the build that gave 92 s) | 145.9 s |
| `master-1239-786ac39` (pinned by install.sh) | 144.6 s |

### Free memory

| Free memory before the run | Sampling | VAE decode | Total |
|---|---|---|---|
| 385 MB (`available` in `free -m`) | 128.7 s | 47.2 s | 179.5 s |
| 1767 MB | 118.8 s | 25.7 s | 148.2 s |

With little free memory, the decoder's buffer (1728 MB at 512×512, 2592 MB at 512×768) pushes the VM into swap.

## Options

| Option | Result | Used |
|---|---|---|
| `--taesd taew.safetensors` (TAEHV tiny VAE) | VAE decode 179 s → 27 s; no visible loss | yes |
| `-t 2` instead of 4 threads | 4 threads were slower on Muse's shared cores | yes |
| `--vae-tiling` | peak memory 1831 MB → 1152 MB, decode 25.7 s → 41.0 s at 512×512 (512×768, 8 steps: 469.9 s in total); no visible seams | only when memory is short |
| `--cache-mode easycache` | 512×768, 8 steps: 2 min 59 s → 2 min 42 s; little effect at 4 steps | optional |
| `--conv-direct` (formerly `--diffusion-conv-direct` / `--vae-conv-direct`) | 1 min 39 s vs 1 min 32 s without | no |
| `--linear-type i8` | WSL2: images identical to the bit and the time unchanged, so it does not apply to the Q3_K model | no |
| `--attn-type int8` | does not start on a CPU ("INT8 attention is unavailable on CPU") | no |

## Models

- **Anima Turbo v1.1 Q3_K_M** (about 975 MB) is the standard. The Q4 build (about 1.2 GB) ran out of memory at 832×1216 and took over 12 minutes at 512×768.
- **4 steps** is below Anima Turbo's recommended 8 to 12, but the images did not break down.
- A build merged with the 4-step distillation LoRA sorryhyun/anima-turbo-4step was rejected for quality.
- Q3 quantization and TAEHV soften the lines somewhat.

## Prompts

- With `--cfg-scale 1`, the negative prompt has no effect: on WSL2, the images with and without `-n "old, retro, cel shading"` were identical to the bit. With CFG, the result is `uncond + scale × (cond − uncond)`, which is `cond` alone when the scale is 1.
- `--vae` can be left out when `--taesd` is given: the images were identical to the bit and peak memory was about the same (WSL2). Not yet changed in the skill.

## LoRAs

- A character LoRA (about 132 MB, rank 16) converted to 1428 tensors (DiT 840 + TE 588), all applied, on WSL2 and on Muse.
- A LoRA slows sampling down: WSL2 50 s → 57 s; Muse, one run after the other, 122.6 s → 168.0 s (149.9 s → 198.1 s in total). For a quantized model sd.cpp adds the LoRA in the forward pass at every step (`LoRA apply mode: forward`); merging it into the weights (`--lora-apply-mode merge`) is only chosen for unquantized or INT8 weights.

## WSL2 reference

Intel Core i3-12100F (AVX2 / AVX-VNNI, no AVX-512, sd.cpp's `alderlake` backend), `-t 4`, 512×512, 4 steps: about 50 s (sampling 44 to 49 s, decode 5 s), peak memory 1.92 GB.

A cgroup limit of 1100 MB (`systemd-run --scope -p MemoryMax=1100M`) killed the run as decoding started, with or without `--vae`, though the same setup runs on Muse with about 1.1 GB free: the limit is not a faithful stand-in for Muse.

## SnapRef (2026-12-17, WSL2)

SnapRef v3 (`snapref_v3.safetensors`, the bf16 file) ported to sd-cli (the fork sepiablue-ai/stable-diffusion.cpp, branch `anima-snapref`, on `master-1239-786ac39`). The
measurements below used a local build of the same code with the same CMake options.
How it runs: the reference picture is shrunk to 0.25 megapixels (lanczos with antialiasing on the 8-bit picture, as
ComfyUI's lanczos does), encoded by the VAE (the mean, not a sample), and run once through the DiT at t = 0 with the
adapter's reference LoRA, its `cs` mode embedding added to the timestep embedding, and the empty caption as text. The
self-attention K/V of all 28 blocks are kept (F16, 1024 tokens: 224 MB). During sampling every self-attention of the
target reads [reference K/V; its own K/V] and the target LoRA is on. The negative branch (only with CFG) has the target
LoRA and no reference, as in the ComfyUI node at fidelity 1. Both LoRAs are held as Q8_0 by default
(`--snapref-lora-type`): the reference LoRA (164 MB) only for the reference pass, the target LoRA (30 MB) throughout.

### Same results as the ComfyUI node

ComfyUI (RTX 4070, `SnapRef` (Advanced) node: mode cs, ref_megapixels 0.25, strength 0, fidelity 1) against sd-cli on
the CPU (`--rng cpu`, `--snapref-lora-type f32`), both with anima-base v1.0 bf16, qwen_3_06b_base and qwen_image_vae;
512×512, 10 steps, euler / simple, CFG 1, seed 42, the same prompt and reference picture:

| Pair | Mean absolute difference | PSNR |
|---|---|---|
| ComfyUI vs sd-cli, without SnapRef | 2.59 | 34.6 dB |
| ComfyUI vs sd-cli, with SnapRef | 2.45 | 35.1 dB |
| (ComfyUI with vs without SnapRef) | 35.19 | 14.5 dB |

The reference pass alone, from the same latent: the K/V of blocks 0, 13 and 27 agree with the node's to a cosine
similarity of 0.99997 or more. Two differences found on the way and fixed: sd.cpp's lanczos resize has no antialiasing
by default (reference latent 12.7 % off ComfyUI's, the image visibly different) and its VAE encode samples the posterior
by default. With both fixed, the reference latent is 2.6 % off, the size of the GPU bf16 / CPU f32 difference.

With `--taesd` the reference is encoded by TAEHV, as everything else is: its latent is 7.7 % off the full VAE's, and the
images showed the same character (512×512, 4 steps). The full VAE would raise peak memory by about 640 MB, so TAEHV stays.

### Time and memory

The command in SKILL.md (`anima-q3.gguf`, 512×512, 4 steps, `-t 2`), Intel Core i3-12100F, the release build:

| | Total | Sampling | Of which the reference pass | VAE decode | Peak RSS (anonymous / file) |
|---|---|---|---|---|---|
| Without SnapRef | 78.7 s | 74.1 s | | 7.5 s | 1872 MB (1827 / 988) |
| With SnapRef | 115.6 s | 109.6 s | 23.9 s | 7.8 s | 1869 MB (1821 / 991) |

Each step is about 15 % slower (18.5 s → 21.5 s); the reference pass costs about one step plus loading. The peak comes
at decoding in both runs, so SnapRef's memory (K/V and target LoRA, about 255 MB during sampling) does not raise it.
Without `-r` and `--snapref`, the release build writes images identical to the bit to the upstream release.

On Muse's VM (2026-12-17, the release zip above, CPU busy, about 0.85 to 1.05 GB free), the same command with the
reference picture `docs/images/snapref_reference.png`: 269.9 s in total (reference pass 50.7 s, sampling 212.1 s,
decode 40.2 s) against 153.2 s without SnapRef (sampling 123.0 s, decode 26.6 s), 1.76 times as long. sd-cli warned
about host memory before running, but nothing was killed; the picture's character came through.

Other settings checked on WSL2 (`-t 8`): 512×768 with 8 steps, `--snapref-strength 1.5`, and a second character; all
kept the character of the picture with no breakdown.

## Q4 and the low-memory sd-cli (2026-12-22, WSL2)

Everything above was measured with the Q3 model. Intel Core i3-12100F, `-t 2`, 512×512, 4 steps.

The Q4 measured here is our own build, not the published Q4_K_M (1384 MB) that install.sh fetches, which has not been
measured. It was made from `anima-turbo-v1.1.safetensors` (circlestone-labs/Anima):

```sh
sd-cli -M convert --diffusion-model anima-turbo-v1.1.safetensors -o anima-q4-own.gguf --type q4_K \
  --tensor-type-rules 'llm_adapter\.=q8_0,adaln_modulation=q6_K'
```

| Model | Size | PSNR against the unquantized model (6 prompts, seed 42 / 1) |
|---|---|---|
| Q3_K_M (earlier) | 1022 MB | 12.30 / 12.23 dB |
| Q4_K, all layers | 1203 MB | 15.30 dB / not listed |
| Q4_K, LLM adapter Q8_0, adaLN Q6_K (used below) | 1316 MB | 16.65 / 16.07 dB |

What `patches/anima_lowmem.patch` does: the LLM adapter and the adaLN modulations are computed once before the first step
and their weights (309 MB) released; of the 945 MB of blocks, only those that do not fit in memory are streamed. Images
were identical, pixel for pixel, with and without it (4 steps, four prompts, one with a LoRA).

| Memory limit (disk 100 MB/s, no swap, one run each, up to decoding) | Q3, upstream sd-cli | Q4, low-memory sd-cli |
|---|---|---|
| 1000 MB: sampling / read from disk | 83.7 s / 4343 MB | 86.6 s / 2656 MB |
| 800 MB: sampling / read from disk | 84.7 s / 4343 MB | 84.4 s / 3293 MB |

| Peak RSS | Up to decoding | Decoding |
|---|---|---|
| Q3, upstream sd-cli | 1156 MiB | 1876 MiB |
| Q4, default | 1140 MiB | 1876 MiB |
| Q4, `SD_ANIMA_RAM_MB=800`, `--vae-tiling` | 984 MiB | 575 MiB |
| Q4, `SD_ANIMA_RAM_MB=500`, `--vae-tiling` | 730 MiB | 575 MiB |

Arms and hands: merged arms and a missing hand at seed 42 also came from the unquantized model. `--scheduler beta` alone
did not fix the merged arms; tags saying where the arms are did, for 8 of 8 seeds. A character LoRA at 0.6 lost its black
hair in 1 of 3 seeds with Q4 (0 of 3 unquantized), and in none at 1.0.

SnapRef with Q4 (the low-memory change is not active): peak RSS 2083 MiB, against 1869 MiB with Q3; the character of the
reference picture came through (one picture, one seed).

## Skipping the dropped frames in decoding (2026-12-23, WSL2)

TAEHV is a video decoder: for one image it makes 4 frames and drops the first 3. `patches/tae_skip_frames.patch` works
out which frames each layer needs for the frame that is kept, and computes only those. The decoding figures in the
sections above are from before this change.

Intel Core i3-12100F, a Q4 of anima-base v1.0 (not Turbo; decoding does not depend on the model), before → after:

| | VAE decode | Peak RSS while decoding |
|---|---|---|
| 512×512, `-t 2`, seed 1 | 7.79 s → 5.59 s | 1871 → 719 MiB |
| 512×512, `-t 2`, seed 2 | 7.85 s → 5.26 s | 1871 → 720 MiB |
| 512×512, `-t 4`, seed 42 | 5.34 s → 3.49 s | 1871 → 721 MiB |
| 512×768, `-t 2` | not timed alone | 2740 → 1012 MiB |
| 512×512, `-t 2`, `--vae-tiling` | not timed alone | 574 → 289 MiB |

One run each. The images were identical to the bit in all 8 pairs compared: the five above, 416×640, 512×512 with 4
steps, and 512×512 with a character LoRA. The peak of a whole 512×512 run is now the sampling (about 1140 MiB). Not
measured: Muse, SnapRef, and the published Q4_K_M.

## GGML_LLAMAFILE=ON (2026-12-23, WSL2)

ggml builds without its llamafile matrix kernels unless asked to, so the small F32 matrices of a LoRA and the decoder's
convolutions ran on plain dot products. The CPU backends are now built with `GGML_LLAMAFILE=ON`. Intel Core i3-12100F,
`-t 2`, 512×512, 1 step, a Q4 of anima-base v1.0, one run each, off → on:

| | Sampling | VAE decode |
|---|---|---|
| Without a LoRA, seed 11 | 20.74 s → 19.43 s | 5.32 s → 4.33 s |
| One LoRA, seed 11 | 21.86 s → 19.52 s | 5.31 s → 3.99 s |
| One LoRA, seed 12 | 22.86 s → 20.89 s | 5.41 s → 4.40 s |
| Two LoRAs, seed 12 | 26.26 s → 21.90 s | 5.44 s → 4.28 s |

The rounding order changes, so the images are not identical: PSNR 45.8 dB without a LoRA and 38.1 dB with one (4 steps,
seed 42). The visible difference was an eye outline moved by about a pixel. Not measured: Muse, SnapRef.

## 832×1216 (2026-12-23, WSL2)

Intel Core i3-12100F, `-t 2`, a Q4 of anima-base v1.0, one run each.

Attention grows with the square of the pixel count: about 15% of a step at 512×512 and 38% at 832×1216.
`patches/ggml_attention.patch` packs each head's K/V once instead of once per 64 query rows, and handles the leftover
rows and the maximum search with SIMD; `patches/modulate_simd.patch` does the same for the adaLN modulation. The images
are identical to the bit (512×512, 832×1216, and two stages).

| One step at 832×1216 | Time |
|---|---|
| Before | 97.0 s |
| K/V packed once, leftover rows | 88.7 s |
| + maximum search | 84.8 s |
| + modulation (measured as the second stage below) | 83.4 s |

At 512×512 the difference is within the noise (19.4 s before, 18.3 to 20.0 s after). The AVX-512 code, which Muse uses,
ran there without trouble (see the last section); its gain was not measured.

Two stages (`-W 416 -H 608 --steps 4 --hires --hires-width 832 --hires-height 1216 --hires-sigmas 0.8,0.0`): 171.4 s in
total (first stage 71.5 s, second 83.4 s, decode 14.8 s). Four full-size steps before these changes come to about 405 s
(4 × 97.0 + 15.6 s, not run as a whole). Quality was judged by eye on 3 prompts × 2 seeds, on a GPU with anima-base v1.0
and the Turbo LoRA v0.2: no breakdown of faces, hands or clothes, with slightly stronger lines and contrast than one
stage. The published Turbo Q4_K_M has not been checked.

Decoding 832×1216 takes 2.4 GB at its peak. `--vae-tiling` cuts the anonymous memory to about 0.65 GB but was 2.7 times
slower (17.2 s → 45.8 s, two runs at once); the image differs by at most 2 of 255 levels.

On Muse (2026-12-23, the published Q4_K_M, `--vae-tiling` with its default tiles): 205.8 s in total (first stage 72.9 s,
second 78.0 s, decode 52.1 s). One stage used to take about 7 minutes.

`--vae-tiling` cuts 832×1216 into 54 tiles of 256 px that overlap by half, so about 3.5 times the picture is decoded.
`--vae-tile-size 448 --vae-tile-overlap 0.15` makes 6 tiles, about 1.2 times. Against the untiled image (3 images, GPU):
PSNR 57.8 to 59.4 dB, at most 14 of 255 levels (default tiles: 58.3 to 58.9 dB, at most 4). Anonymous memory at decoding:
642 → 695 MiB. On the CPU the decode took 48.8 s → 18.4 s, but the first ran beside another job and the second mostly
alone. On Muse: 52.1 s → 24.0 s. At 512×512 the large tiles are the slower choice (WSL2, `-t 2`, two seeds): no tiling
3.9 / 4.4 s, default tiles 8.3 / 9.1 s, 448 px tiles 12.2 / 12.2 s.

## SnapRef, saved references (2026-12-23, WSL2)

`patches/snapref_cache.patch`: with `SD_SNAPREF_CACHE=<directory>`, the reference K/V are written to a file (235 MB for
1024 tokens) and mapped the next time. K is kept before RoPE, so that one file serves every image size and both stages.
The file is named after the picture's latent, the mode and the path, size, time and strength of the model, adapter and
LoRAs. The low-memory sampling now works with SnapRef too. Intel Core i3-12100F, `-t 2`, a Q4 of anima-base v1.0,
512×512, 2 steps, one run each:

| | Before | First image | Later images |
|---|---|---|---|
| Reading the reference | 25.5 s | 20.2 s | none |
| One step (the second) | 20.7 s | 19.2 s | 19.4 s |
| Total | 77.9 s | 68.0 s | 48.3 s |
| Peak RSS while sampling | 2073 MiB | 2034 MiB | 1389 MiB |

First, later, without a file, and with 16 of 28 blocks streamed: the same image to the bit. Against the version before,
44.2 dB (what is rounded to F16 changed). Together with two stages: one image checked, no breakdown. For Muse and
the published Turbo Q4_K_M, see the next section.

## Muse with the published Q4_K_M (2026-12-23)

`-t 2`, 4 steps (two stages: 4 + 1), one run each. "Free" is `available` in `free -m` just before the run.

| | sd-cli | Free | Sampling | Decode | Total |
|---|---|---|---|---|---|
| 512×512 | anima-lowmem-4 | 1100 MB | 74.2 s | 6.7 s | 83.7 s |
| 832×1216, two stages, 448 px tiles | anima-lowmem-4 | 1828 MB | 62.2 + 75.9 s | 24.0 s | 164.7 s |
| 512×512, SnapRef | anima-lowmem-4 | 1170 MB | 107.2 s (reference 30.6 s) | 6.2 s | 122.9 s |
| 512×512, SnapRef, another seed | anima-lowmem-4 | 1991 MB | 105.3 s (reference 26.0 s) | 6.3 s | 120.9 s |
| 512×512, SnapRef, first image | anima-lowmem-5 | 538 MB | 170.6 s (reference 38.7 s) | 10.5 s | 195.5 s |
| 512×512, SnapRef, next image, another seed | anima-lowmem-5 | not recorded | 133.1 s (reference read from its file) | 10.2 s | 157.6 s |
| 832×1216, two stages, 448 px tiles | anima-lowmem-5 | see below | 119.7 + 144.0 s | 42.3 s | 309.5 s |
| 512×512, a character LoRA | anima-lowmem-5 | see below | 143.3 s | 10.0 s | 157.6 s |
| 512×512, SnapRef, first image | anima-lowmem-5 | see below | 182.4 s (reference 40.5 s) | 10.5 s | 207.5 s |

In the last three runs 210 to 1035 MB were free. The VM was busier during the anima-lowmem-5 runs: at 512×512 decoding, which did not change between the versions, took 1.6 times
as long. So they show what the saved reference gains (38 s), not how the two versions compare. In the images of
the second, fifth and sixth rows the user found no breakdown or tile seams.

## Decoding in bands, text without its padding (v1.2, 2026-12-23, WSL2)

Intel Core i3-12100F, `-t 2`, a Q4 of anima-base v1.0, against anima-lowmem-5. The runs of a table ran at the same time on
separate cores, so their seconds compare with each other only. One run each unless stated.

`patches/tae_bands.patch`: every stage of TAEHV works on bands of rows and one frame at a time. A band takes the 1 to 3 rows
around it that its convolutions reach and keeps only the rows that saw all their neighbours, so the image is that of
decoding it whole. `SD_TAE_BAND_MB` is the size of a band's largest buffer (default 64, 0: no bands).

| Decoding | Time | Anonymous memory | Image |
|---|---|---|---|
| 512×512, before | 5.42 s | 617 MiB | |
| 512×512, bands | 5.26 s | 201 MiB | identical to the bit |
| 832×1216, before, 448 px tiles | 28.39 s | 534 MiB | 61.9 dB against untiled |
| 832×1216, bands | 25.81 s | 480 MiB | identical to the bit to untiled |

Untiled, 832×1216 took 2302 MiB before.

`patches/trim_text.patch`: the text is padded with zeros to 512 rows, of which a prompt fills some 10 to 70. K and V of a zero
row are zero, so it adds 1 to the softmax sum of cross-attention and nothing else. The zero rows are left out and one sink
of ln(rows left out) stands for them. Sampling, two runs with the cores swapped, 512×512, 2 steps: 43.41 s → 40.57 s and
42.00 s → 39.56 s; 832×1216, 1 step: 141.3 s → 135.3 s.

The attention agrees to a relative 1.5e-7, and 1 or 2 steps to 43 to 47 dB (also with a LoRA, SnapRef and CFG 3). With 4 steps
and the Turbo LoRA the details move: 24.7 and 20.5 dB for two seeds, one with a ribbon of another colour. Another rounding
order alone (`GGML_LLAMAFILE=OFF`) moves them as much: 23.5 and 22.5 dB. No breakdown was seen. `SD_ANIMA_TRIM_TEXT=0` keeps
the padding.

With 16 of 28 blocks streamed, the image is identical to the bit to the one without streaming; so are the images of SnapRef
with its reference read, saved and loaded. Two stages (416×608, 4 steps, then 832×1216, 1 step, with the Turbo LoRA; one seed, both at the same time): 220.9 s with 448 px tiles before, 214.4 s now (91.6 + 107.3 → 86.7 + 105.6 s of sampling, decoding 20.5 and 20.6 s), no breakdown or seams. The peak of anonymous memory from the second stage on, about 640 MiB, comes from its sampling and is the same in both.

Not measured alone at the time: Muse and the published Turbo Q4_K_M (see the next section for Muse with all v1.2 changes).

## CPU kernel optimizations (`patches/ggml_cpu_opt.patch`, v1.2, 2026-12-27)

Profiling v1.1 on Muse (AMD EPYC 9D25, `libggml-cpu-zen4.so`, `-t 2`, published Q4_K_M, `ITIMER_PROF` 5 ms) showed three large CPU hotspots besides the K-quant tiled matmul: `ggml_compute_forward_im2col` (55% of decoding), scalar `quantize_row_q8_K_ref` (5.1 to 5.8% of sampling), and F32 `flash_attn_ext_tiled` + `soft_max` (16.2% at 512×512, 28.1% at two-stage 832×1216).

`patches/ggml_cpu_opt.patch` (applied inside `ggml` after `patches/ggml_attention.patch`) addresses all three:
- `im2col` (`ops.cpp`): parallelizes across contiguous `(in, ioh)` rows (eliminating false sharing on adjacent channels) and stages 16-pixel strips in L1 with SIMD `ggml_cpu_fp32_to_fp16` so both input reads and output writes are sequential. Bit-identical output.
- `quantize_row_q8_K` (`arch/x86/quants.c`): AVX-512 (16-wide) and AVX2 (8-wide) SIMD implementations matching `quantize_row_q8_K_ref` to the bit (checked across 8,192 blocks including zeros and ±max ties; 3.5× faster on AVX2).
- Flash attention & SoftMax (`simd-gemm.h`, `ops.cpp`, `vec.cpp`): AVX-512 BF16 path (`_mm512_dpbf16_ps`, 6×4 microkernel, K/V packed in BF16 pairs at half memory, scale folded into Q; `SD_FA_BF16=0` falls back to 6×4 F32), plus hoisted horizontal sum in `ggml_vec_soft_max_f32`. In an equivalent BF16 rounding test on WSL2 (Q4 of anima-base v1.0): 45.85 dB at 1 step, 21.79 dB at 4 steps with Turbo LoRA (comparable to `GGML_LLAMAFILE=ON` / `trim_text.patch`), no visible breakdown.

### WSL2 (i3-12100F, `alderlake`, `-t 2`, 1 step, Q4 of anima-base v1.0, vs earlier v1.2 without `ggml_cpu_opt.patch`)

| Condition | Before (v1.2) | After (`+ggml_cpu_opt`) | vs before |
|---|---|---|---|
| 512×512 (1 step): sampling / decode / total | 18.50 / 4.51 / 24.93 s | 17.15 / 3.17 / 21.21 s | total -14.9% (decode -29.7%), 46.75 dB |
| Two-stage 832×1216 (1+1 steps): sampling / decode / total | 30.27+78.74 / 16.92 / 126.84 s | 15.99+75.38 / 12.46 / 104.64 s | total -17.5% (decode -26.4%), 45.18 dB |

### Muse (AMD EPYC 9D25, `zen4`, `-t 2`, published Q4_K_M, 4 steps / 4+1 steps, one run each)

| Condition | Version | Free | Sampling | Decode | Total | Peak anon RSS |
|---|---|---|---|---|---|---|
| 512×512 | v1.1 (`lowmem-5`) | 331 MiB | 81.29 s (2–4: 18.4 s/it) | 6.54 s | 91.28 s | 624 MiB |
| 512×512 | v1.2 (`+ggml_cpu_opt`) | 815 MiB | 68.75 s (2–4: 13.6 s/it) | 3.76 s | 75.66 s | 205 MiB |
| Two-stage 832×1216 | v1.1 (`lowmem-5`) | 1011 MiB | 75.15 + 78.37 s | 38.69 s | 195.45 s | 2316 MiB |
| Two-stage 832×1216 | v1.2 (`SD_FA_BF16=0`) | 1311 MiB | 58.17 + 73.02 s | 13.86 s | 148.43 s | 481 MiB |
| Two-stage 832×1216 | v1.2 (`SD_FA_BF16=1`, default) | 1431 MiB | 52.21 + 59.91 s | 14.41 s | 128.57 s | 477 MiB |

In the Muse profiles (`ITIMER_PROF` 5 ms), `im2col` (+ `fp32_to_fp16`) dropped from 3,973 to 609 samples at 832×1216 (6.5× faster) and 1,007 to 181 at 512×512 (5.6× faster); `quantize_row_q8_K` dropped from 2,125 to 892 samples (2.4×) and 1,108 to 401 (2.8×); AVX-512 BF16 flash attention dropped from 9,191 (`SD_FA_BF16=0`) to 4,783 samples (`SD_FA_BF16=1`, 1.92× faster, saving 19.9 s on two-stage 832×1216). Swap I/O was 0 MiB in all runs.

### Muse same-host v1.1 vs v1.2 verification (2026-12-27, AMD EPYC 9D25, `zen4`)

Fresh install of `install.sh --snapref` into an isolated directory succeeded (exit 0; 512×512 4-step post-install check: 91.81 s with 373 MiB free and 24/28 blocks streamed, no breakdown). Same-host comparison at two-stage 832×1216 (4 + 1 steps, CFG 1, euler/beta, `-t 2`, published Q4_K_M; v1.1 with `--vae-tiling`, v1.2 without `--vae-tiling`):

| Condition (two-stage 832×1216) | v1.1 (`lowmem-5`, tiled) | v1.2 (`lowmem-6`, banded) | Speedup |
|---|---:|---:|---:|
| t2i (seed 42) | 177.5 s (sampling 149.9 s, decode ~24 s) | 139.1 s (sampling 122.0 s, decode ~14 s) | -22% |
| Character LoRA (seed 45) | 200.4 s | 184.7 s | -8% |
| SnapRef (seed 42, cache hit) | 227.4 s | 190.5 s (first run without cache: 225.0 s) | -16% |

All three pairs matched in composition with no breakdown (see `docs/images/muse_v11_vs_v12_832x1216.jpg`); SnapRef cache miss and hit runs produced byte-identical images. Removing `--vae-tiling` changes the reference VAE latent, so a v1.1 tiled SnapRef cache is recreated once under v1.2. On a separate Muse host with Intel Xeon Platinum 8321HC (`libggml-cpu-cooperlake.so`, AVX-512 BF16), two-stage 832×1216 (383.9 s), character LoRA (211.3 s), and SnapRef first/second runs (285.8 s / 221.7 s, byte-identical) all completed cleanly.

## The fast engine (2026-12-29)

Part of the released sd-cli since v1.3 (`anima-lowmem-7`). This section was measured by robustonian before that, except for the times on Muse and the check of `sapphirerapids`: "released" is v1.2 (`anima-lowmem-6`), "fast" the same source (commit `007deba`, the same two `ggml` patches) with `patches/fast_ggml.patch` and `patches/fast_engine.patch`, built for the CPU at hand by a script (`tools/build_fast.sh`, removed in v1.3). The aim was speed without any change to the image: every sum is formed and rounded in the order of the released code.

AMD Ryzen AI Max+ 395 (Zen 5, 16 cores, 512-bit data paths, libggml-cpu for `zen4`), 128 GB, Ubuntu 24.04, GCC 13.3, the published Q4_K_M. This computer is limited by power, not by its clock: set to 54 W it draws about 80 W for the first 2 to 3 s and 54 W from then on. So what counts is the work per operation, and images drawn one right after the other take about 10 % longer than after a rest.

### Times

`sd-cli` as in SKILL.md without `-t` (16 threads), from start to saved file. The two engines in turn, each run after a rest of 8 s, median of 3 (every run within 10 % of its median):

| | Released | Fast | | Decoding |
|---|---:|---:|---:|---|
| 512×512, 4 steps | 5.09 s | 2.52 s | 2.02× | 0.53 → 0.16 s |
| 832×1216, two stages (4 + 1) | 11.14 s | 5.52 s | 2.02× | 1.54 → 0.72 s |
| 512×512, character LoRA (rank 16) | 7.47 s | 3.24 s | 2.31× | |
| 832×1216, two stages, character LoRA | 13.86 s | 6.74 s | 2.06× | |
| 512×512, SnapRef, reference already read | 6.97 s | 3.10 s | 2.25× | |

One run each, as logged by sd-cli: SnapRef with a new reference 8.65 → 4.58 s; SnapRef with `--snapref-strength 1.5`, whose attention is not rewritten, 7.33 → 4.55 s; 2048×2048, one step in one stage, 40.6 → 26.7 s (the larger the image, the more of the time goes to the products of attention, which the release already does with BF16). With `sd-server`, which keeps the model loaded, previews and saving included (4 runs each): 512×512 3.90 → 2.20 s, 832×1216 9.92 → 5.25 s.

On Muse's VM, 832×1216, with the same images (a shared CPU: the times change from run to run):

| | Released | Fast | Change |
|---|---:|---:|---:|
| t2i | 154.5 s | 116.8 s | -24% |
| Character LoRA | 151.5 s | 128.7 s | -15% |
| SnapRef | 218.7 s | 167.1 s | -24% |

As on a small VM, with 2 cores, `-t 2` and a limit of 1200 MB without swap (1 step, 512×512, one run each): 6.65 → 3.48 s; SnapRef, new reference 13.94 → 9.14 s, the next image 7.97 → 4.51 s.

How much is gained depends on the CPU. In the virtual machines below, with `sd-server`, the time falls to 70 to 77 % without BF16 (as Cascade Lake or Ice Lake) and to about 55 % with it (as Cooper Lake).

Threads of the fast engine wait for each other by looking again and again, but give up the processor when that takes longer than microseconds. Without this it was slower than the released engine wherever its threads do not all have a core to themselves. Seconds for two steps of 512×512 (256×256 in the last line), median of 2 to 4:

| | Released | Fast |
|---|---:|---:|
| 16 threads, all cores free | 2.51 | 1.47 |
| 16 threads on 8 cores | 3.02 | 1.84 |
| 16 threads on 2 cores | 8.28 | 5.41 (12.9 without giving up the processor) |
| limited to 4 processors' worth of time (`CPUQuota=400%`) | 9.12 | 5.39 |
| 16 other programs busy, drawing with `nice 5` | 5.60 | 3.76 |
| VM with 16 processors, 16 programs busy on its host | 4.89 | 2.71 |
| VM with 2 processors that share one core, `-t 2` | 6.26 | 3.53 |

Power profile of Ubuntu, 512×512 with the fast engine: power saver 2.49 s, balanced 2.24 s, performance 2.20 to 2.26 s.

| Peak anonymous memory | Released | Fast |
|---|---:|---:|
| 512×512 | 219 MB | 172 MB |
| 832×1216, two stages | 518 MB | 495 MB |
| 512×512, SnapRef, reference already read | 725 MB | 194 MB |
| 512×512, SnapRef, new reference | 830 MB | 894 MB |

### What changed

- **Products with Q4_K and Q6_K weights:** 6 rows × 32 columns at a time with VNNI, all sums in registers: about 95 instead of 60 multiplications per cycle and core, and at a steady 54 W 3.15 to 3.4 instead of 1.7 to 2.35 TMAC/s for all cores.
- **Self-attention, cross-attention and feed-forward,** from the normalization to the addition of the result, are one operation each. The some 20 steps of each used to write and read again tensors that fit in no cache. LoRAs (F32, F16, BF16, Q8_0; rank a multiple of 4, up to 128; up to 8 at once) and the keys and values of SnapRef are part of it.
- **Convolutions** run over the picture where it is, without `im2col`. In decoding and encoding, channels that are all zero (the frame before the first) are left out, and the four equal frames that stand for one picture are computed once.
- **Around it:** a flat table for the tokenizer (0.25 s → 9 ms), PNG written on all cores (832×1216: 110 → 5 ms, and 15 % smaller), 2 MB pages, no fixed waits while loading, the SnapRef adapter converted on several threads.

With the text prompt alone, 98 % of the time of the graphs is now spent in these kernels. `SD_FAST_MATMUL=0`, `SD_FAST_BLOCK=0` and `SD_FAST_CONV=0` turn them off one by one; the image stays the same.

### Is it the same image?

Compared by pixel (PNG files differ, as they are compressed differently), seed 7, mostly small sizes:

- 55 combinations: sizes from 176×704 to 640×208 with odd numbers of tokens, 1 to 9 steps, CFG 1 / 3 / 4, short, long, weighted and Japanese prompts, two stages, LoRAs of rank 4 to 128 in three types and two at once, img2img, the full VAE, tiles, bands of 8 MB and none, blocks streamed from the disk, each `SD_` switch of the release, 1 / 2 / 3 / 7 / 32 threads, and SnapRef with references of odd sizes, two references, four LoRA types, another strength and mode, CFG and two stages. All identical, as was one image of 2048×2048.
- Built with the options of the release, which makes a library for every kind of CPU: each of the 13 from `x64` to `zen4`, run on this CPU, draws the same image as the released library of that name, and faster (those with AVX2 and later also with SnapRef, six of them with a LoRA). So the two patches could go into the release itself, for machines that cannot build. The 14th, `sapphirerapids`, needs AMX and could not be run on this CPU; it was checked later, see the next item.
- The `sapphirerapids` library, on a Xeon with AMX, with the zip of the release (`anima-lowmem-7`, SHA256 `2b862e82…`): 832×1216 with the text prompt alone, a character LoRA and SnapRef, all three identical to v1.2 to the last pixel. Times, one run each: 96.1 → 65.7 s, 108.5 → 85.2 s and 144.2 → 91.8 s (32 %, 21 % and 36 % less).
- 18 kinds of images with `sd-server` (also other samplers, the step-skipping `--cache-mode`s, painted areas), and images after a cancelled one: identical.
- The tokenizer: 4.45 million comparisons with the old one, no difference.
- Built with GCC 11.4 (Ubuntu 22.04), 12.2 (Debian 12), 13.3 (Ubuntu 24.04), 14.2 (Debian 13) and 15.3 (Fedora 43), six kinds of images each (one and two stages, CFG 3, LoRA, SnapRef, img2img): identical to the released engine on the same system. With glibc 2.41 and later both engines draw slightly different details than with 2.39, because its mathematical functions round differently.
- Built in virtual machines (KVM on the CPU above) that present themselves as `EPYC-Genoa`, `Cooperlake`, `Icelake-Server` and `Cascadelake-Server`, three images with `sd-server` each: identical to the released engine, which takes another library on each of them. As `EPYC-Milan`, without AVX-512, the script built nothing.

Another compiler may order additions differently, which moves details as in the sections above without lowering the quality.

Not tried: machines other than those named here and in README.md, other compilers than GCC.

## Muse VM baseline (published Q4_K_M, `anima-lowmem-8+`)

Measured with `tools/bench_muse.py` (standard library only, foreground, one run at a time, alternating trials with 8 s rest).

- **OS / Kernel:** `Linux-7.0.0-58-generic-x86_64-with-glibc2.39`
- **CPU:** `AMD EPYC 9D25 126-Core Processor`
- **`sd-cli`:** `stable-diffusion.cpp version anima-lowmem-8+, commit 9aeabbd`
- **Models:**
  - `anima-q4.gguf` (1320 MiB, SHA256 `709fceee`)
  - `qwen3-q4.gguf` (366 MiB, SHA256 `7ba759e9`)
  - `vae.safetensors` (242 MiB, SHA256 `a70580f0`)
  - `taew.safetensors` (22 MiB, SHA256 `04766eac`)
  - `snapref_v3.safetensors` (728 MiB, SHA256 `bb386052`)
  - `steppe-wan21.safetensors` (37 MiB, SHA256 `5fc67dd2`)

| Condition | n | Wall median (s) | Min (s) | Max (s) | VmHWM max (MiB) | RssAnon max (MiB) | RssFile max (MiB) | majflt max | steal% median |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `512_t2i` | 3 | 46.6 | 45.1 | 60.7 | 1228 | 160 | 1133 | 565 | 0.8 |
| `512_snapref_cold` | 3 | 79.5 | 77.1 | 79.6 | 2074 | 833 | 1339 | 861 | 1.1 |
| `512_snapref_warm` | 3 | 54.9 | 54.4 | 55.1 | 1526 | 198 | 1360 | 289 | 1.0 |
| `832_fast_noface` | 3 | 53.8 | 53.6 | 54.0 | 1233 | 493 | 1133 | 281 | 0.9 |
| `832_fast_face` | 3 | 54.2 | 53.9 | 55.7 | 1674 | 513 | 1167 | 437 | 0.8 |
| `832_fast_full_noface` | 3 | 54.0 | 53.4 | 55.5 | 1230 | 494 | 1133 | 269 | 0.9 |
| `832_fast_full_face` | 3 | 65.1 | 63.7 | 66.3 | 1675 | 511 | 1285 | 991 | 0.9 |

### Notes on memory & face fix

- `RssAnon` separates anonymous (OOM-relevant) heap memory from reclaimable `mmap` cache (`RssFile`).
- `steal%` is measured from `/proc/stat` across each run to separate host contention from model/engine cost.
- **Face fix peak RSS overhead (`--fast`)**: On the `upper body` prompt where face fix did **not** trigger (pixel SHA256 identical: `4327f8f7`), removing `--no-face-fix` still raised `VmHWM` from `1233 → 1674 MiB` (`+441 MiB`, wall time `53.8 → 54.2 s`). On the `full body` prompt where face fix **did** trigger (`922b9e8f → 72549870`), time increased by `+11.1 s` (`54.0 → 65.1 s`), `VmHWM` rose to `1675 MiB` (`+445 MiB`), and `majflt` jumped `269 → 991`. The RSS jump comes from keeping the diffusion model (about 1.3 GB, mmap) loaded until the face check, so it overlaps with VAE decoding. Most of it is file-backed: RssAnon rises by only about 20 MiB.
- **SnapRef cold vs warm**: First-run cache creation (`512_snapref_cold`) took `79.5 s` / `VmHWM 2074 MiB` / `RssAnon 833 MiB`; reusing the cache (`512_snapref_warm`) dropped to `54.9 s` / `VmHWM 1526 MiB` / `RssAnon 198 MiB` (`-24.6 s`, `RssAnon -635 MiB`).
- **Determinism**: All 7 conditions produced identical pixel SHA256 across all 3 trials (`steal%` median `0.8–1.1%`).
