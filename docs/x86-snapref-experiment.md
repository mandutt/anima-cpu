# SnapRef: CPU direct capture into the cache (experimental)

## Scope

Separate from the Real-ESRGAN experiment (#5). This change only proposes a
reproducible **opt-in** engine patch; it does not change the shipped binary,
installer, UI, default generation or default cache behaviour. Linux CPU,
single reference, file cache enabled, F16 K/V and no raw debug dump.
`SD_SNAPREF_DIRECT_CAPTURE=1` requests the new path; unset/0 use the
existing path. Other configurations fall back. Existing cache files and
warm reads keep the canonical format/order. The file is privately staged
in the cache directory, preallocated, then mapped into K/V graph destinations.
The 256 MiB file-size cap and alignment checks are conservative; tmpfs and
ramfs are excluded using the opened descriptor. After the graph succeeds,
the runner is ended before protection/rename; incomplete recording or
commit failure uses the pre-existing fallback. Forced process termination
may leave a staging file; existing installer cleanup applies. The new cache file uses private 0600 permissions (unlike legacy umask-based creation), so cross-user caching is out of scope. Serious
mapped-storage failures can cause SIGBUS; ordinary error handling does not
guarantee recovery. Overlay filesystems can obscure actual backing storage.

## Results

Same pinned patched executable with the flag explicitly OFF/ON (not a
comparison against different compiler builds), two threads, seed 42,
Euler/beta, CFG 1, Q4, SnapRef v3, model weight budget 700 MiB. For 512 use
4 steps and TAE band 256 MiB; for 832×1216 use 416×608 first stage, 4 steps,
`--hires-sigmas 0.8,0.0`, TAE band 128 MiB. The weight budget limits model
weight residency, not process RSS or host RAM. All runs serial, separate
cold reference caches except the explicitly warm run. No real user images.

### Muse / AMD EPYC 9D25 (repeat, 12 successful trials)

Same native binary as the separate Linux 9V74 verification, verified
binary and five model hashes in independent environment. 3 OFF and 3 ON per
size, interleaved, reversed initial order by size. Data in
[raw CSV](../tools/snapref-fixtures/muse-repeat.csv), rounded to hundredths
of MiB/seconds as reported. The CSV transcribes the independent Muse test report (not raw logs); the report confirmed group hashes but did not provide per-trial direct marker counts, so those fields are intentionally blank.

| Output | Mean peak anonymous MiB OFF → ON | Mean peak RSS MiB OFF → ON | Mean time s OFF → ON |
|---|---:|---:|---:|
| 512×512 | 812.20 → 352.14 (−56.6%) | 2032.40 → 1642.45 (−19.2%) | 84.32 → 85.21 (+1.1%) |
| 832×1216 | 810.48 → 408.74 (−49.6%) | 2009.94 → 1854.95 (−7.7%) | 152.42 → 146.86 (−3.6%) |

| Output | Median seconds OFF → ON | Range OFF (s) | Range ON (s) |
|---|---:|---:|---:|
| 512×512 | 84.31 → 82.28 | 81.29–87.37 | 78.44–94.92 |
| 832×1216 | 154.40 → 148.70 | 147.15–155.71 | 141.15–150.73 |

All 12 output PNG IHDR/IDAT payload hashes match within their respective
size, as do all corresponding canonical cache SHA256 hashes (234,885,120
bytes each). The hashes compare only within the same cache identity/model
paths. The 512 ON first trial started with only 503.30 MiB available,
reached 376.12 MiB minimum, and coincided with a 133.41 MiB host swap
increase and 94.92 s latency; subsequent two ON runs were faster than their
adjacent OFF runs. The 512 RSS median was 2011.32 → 1711.11 MiB; excluding
the first ON/OFF pair gives 2042.94 → 1774.76 MiB (−13.1%). The first trial
likely includes more file-page reclamation; the −19.2% all-run RSS average
is not a representative guaranteed reduction. Host swap includes unrelated work. Host state differs
between trials; no causal speedup, absolute RSS cap, or OOM avoidance is
guaranteed. Anonymous memory is the primary outcome. RSS includes file
mappings and cannot be added to or equated with anonymous memory.

| Output | PNG IHDR/IDAT payload SHA256 | Cache SHA256 |
|---|---|---|
| 512×512 | `7faf35e508cf8bca09cd8365f2b7ff913c0c8d0c15413a5b86ed23d323fea9b6` | `232cfd40e867409abb7bf714f5fa7ad2b37f54f14845414c5818d9f600603ee1` |
| 832×1216 | `f9a1d4ae86823dd754fa64d9a2a9b3dd458fb340816c66a71e1d6ea6e5b38e53` | `fa221a9345c46776fe4cbc93880de43fea7c6cdd63a426e02bf676ef0f996351` |

Initial Muse series: 512 ON/OFF 100.46/84.85 seconds, warm 75.72 seconds
(171.29 MiB peak anonymous); 832 ON/OFF 142.82/151.69 seconds. All five
completed with matching output/cache within each size, direct recording
marker for cold ON and warm reuse marker; no OOM kill reported in this
initial series. These are separately reported measurements, not included
in the repeat CSV.

### Independent Linux EPYC 9V74 (no swap)

[Per-run summary data](../tools/snapref-fixtures/dot-retest.csv) extracted from the local logs; no personal paths or generated images included.

| Output and repetitions | Mean peak anonymous MiB OFF → ON | Mean peak RSS MiB OFF → ON | Mean time s OFF → ON |
|---|---:|---:|---:|
| 512 original (2+2) | 812.15 → 353.89 (−56.4%) | 2153.15 → 1925.26 (−10.6%) | 50.56 → 48.61 |
| 512 held-out (1+1) | 810.78 → 353.23 (−56.4%) | 2151.29 → 1926.09 (−10.5%) | 51.12 → 51.01 |
| 832×1216 (1+1) | 810.57 → 414.69 (−48.8%) | 2151.60 → 1926.02 (−10.5%) | 96.58 → 90.89 |

10 completed trials (including warm+forced commit failure): decoded pixel
bytes identical within each comparable group. PNG payload + cache hashes
identical within groups where present. Four enabled cold trials recorded
56 tensors; successful cold writes ~224 MiB each; warm reuse 38.58 s,
171.16 MiB anonymous, zero disk writes. Forced rename failure fell back to
legacy recording with identical pixels, no canonical file and no leftover
staging file; writes can double in this case. Unset and explicit 0 followed
the legacy path. Standalone actual SnapRefFile C++ unit test passed nine
invalid boundary shapes, exact canonical bytes, warm read, repeat-create,
failed rename cleanup, and symlink-to-tmpfs rejection.

AVX2-only, multiple references, non-Linux compile, and performance in other
CPU/OS/runtime environments (including CPU+GPU layer splitting and reentrant use) have not been validated. Linux native Zen4
binary from test: SHA256
`0a4957a846a64af5f7c56bc694ef61ba3ab162f35ef4855b2d8f77779e79844a`.
Binary is not included; a different compiler will produce a different hash.

## Reproduce (isolated, Linux x86_64)

Existing public anima-cpu v1.4 files (no changes to production), engine
`8ce5f18e5bd9626f727bb475fcc5f75c1526f948`, ggml
`5db9ef67837ac4595b7d1470ef8070bf6c69b0f3`. The build script applies
only the three existing ggml patches and this engine patch on the exact
pins. Do not stack older direct/staging experiments on top. Use cmake and a native C++ compiler. Set TMPDIR to an existing disk-backed
directory if /tmp is memory-backed; a native build can itself use significant RAM. Prepare-only may be run on macOS to check the stack.

```bash
bash tools/build_x86_snapref_candidate.sh --prepare-only
# Linux native build; pick safe concurrency for available RAM.
CLI="$(bash tools/build_x86_snapref_candidate.sh)"
# MODELS: existing model directory with the five public v1.4 model files.
MANIFEST="$(pwd)/tools/snapref-fixtures/model-sha256.txt"
(cd "$MODELS" && sha256sum -c "$MANIFEST")
# RESULT: a NEW directory on real disk, outside MODELS/production; never tmpfs.
mkdir -p "$RESULT"
REF="$(pwd)/tools/snapref-fixtures/synthetic-ref.png"
# Run separately, observe state before the next command. Each cold cache is new.
python3 tools/benchmark_cpu_snapref.py --stage "$MODELS" --cli "$CLI" --ref "$REF" --size 512 --band 256 --budget 700 --cache "$RESULT/cache-512-on-1" --output "$RESULT/512-on-1" --direct-capture 1
python3 tools/benchmark_cpu_snapref.py --stage "$MODELS" --cli "$CLI" --ref "$REF" --size 512 --band 256 --budget 700 --cache "$RESULT/cache-512-off-1" --output "$RESULT/512-off-1" --direct-capture 0
```

Repeat each condition three times with distinct output/cache directories;
alternate ON/OFF, reverse initial order for the larger output. For larger
output use `--size 832 --band 128`. For warm test only use `--warm-reuse`
with a previous **disposable** test cache from a completed trial of this profiler (which writes its own marker), never a production cache.
Compare summary.json seconds, peak sampled anonymous, wait4 max RSS,
host available/swap and PNG payload/cache hashes; log the direct marker
and verify image pixel equality (e.g. Pillow when available).
The profiler is adapted from the tested Muse harness, adds explicit
new-directory checks, requires the candidate and uses a 128 MiB minimum
effective available RAM floor (host/cgroup v2 where readable) and 30 min
timeout. It is a **test safety guard**, not a production runtime setting
or a guarantee of preventing OOM. Safety stop terminates only its child
process group. Check usable RAM, disk and workload stability before starting;
avoid parallel generation, do not force retries or modify swap/settings.
The profiler now requires the expected direct-capture/warm markers (a silent
fallback does not count as a successful ON measurement), records candidate
binary SHA and numeric engine settings, checks PNG structure/CRC/dimensions, and times until the child exits,
before hashing outputs. These profiling-only changes do not alter the
engine patch or prior reported measurements. Earlier measurements used
their original profiler (which also included cache hashing overhead in
its elapsed time). Logs and summary event text can contain local file
paths; redact those before sharing results.

### Standalone unit test

Compile `tools/test_snapref_direct.cpp` on Linux against the patched
engine and ggml static libraries; use C++17, include src, include,
thirdparty, ggml/include, build/generated, link the static libraries
with `--start-group/--end-group -pthread -fopenmp -ldl` as applicable.
The test requires a new directory on disk, and the tmpfs symlink case
expects /tmp to be tmpfs (if not, adapt that test to a known tmpfs path).
Compile with assertions on (-UNDEBUG): assert expressions perform setup and checks.
The standalone byte-identity fixture covers one layer; the real 56-tensor
cache hashes in the end-to-end comparisons exercise the full reference.
A non-Linux compile and cross-user cache sharing remain out of scope. The
three bundled upstream ggml patches are used in the build; the new direct
experimental patch is not part of the distributed v1.4 binary.

## Review and final validation

Independent Claude Opus and Gemini Neon reviews found no definite blocker
in the exact tested engine patch. They identified benchmark issues, which
were fixed without changing the engine patch: explicit direct/warm marker
checks, PNG structure/dimensions/CRC validation, elapsed child timing,
cgroup-path handling, empty samples and process-exit races, and termination
of the dedicated process group on safety stop. The final Linux mock-CLI
verification passed 11/11 cases, including cold ON/OFF, warm, incorrect or
missing markers, immediate failure, corrupted/truncated PNG, cold-cache
reuse rejection, and SIGINT while a descendant ignored TERM. These are
harness checks, not additional real-model results. The original engine
measurements and the separate C++ unit test described above remain
unchanged; no claims are made about untested hosts.
