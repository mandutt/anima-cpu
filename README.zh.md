# anima-cpu

[English](README.md) | [한국어](README.ko.md) | [日本語](README.ja.md) | 简体中文

## 本 fork 的独立工作

这是基于 [sepiablue-ai/anima-cpu](https://github.com/sepiablue-ai/anima-cpu) upstream **v1.5** 的个人 fork。以下为 upstream 文档；WebUI 加入了少量 fork 修改，引擎工作以参考补丁和文档公开。

**目的**

- 在**服务器级 Intel Xeon CPU** 环境（支持 **AVX/AVX-512 与 AMX**，主要为 VPS 规格）中，无 GPU 地把 Anima Turbo v1.1 以确定性加速方式实用化运行。
- 为 fast-block 引擎加入 AMX-INT8 DiT 路径、与 AMX bit-identical 的 AVX-512 twin 内核、attention/VAE fusion 和 Q8_0 GGUF 支持，并与真正的 BF16 DiT + BF16 文本基准比较。
- 在不损失速度和画质的前提下减少 RAM：`att32` 在构建 fast-block int8 缓存后，用 `madvise(MADV_PAGEOUT)` 释放不再需要的原 mmap 权重页。512x512 1step CLI 的 peak RSS 从 **3677 → 2665MB** 降至，输出 bit-identical；WebUI 的 q6_K `sd-server` RSS 从 **4486 → 3733MB** 降至。
- 让 WebUI 可选择文本编码器（Settings → Engine → Text encoder），并评估 Qwen3-0.6B 量化。默认 q6_K，最高画质可选 BF16（1step 多提示平均 **+1.65dB**，RAM **+675MB**，测试中无速度损失）。

**upstream 参考值与本 fork 性能对比**

upstream 列是 upstream README 中的实测值（Muse VM，共享 AMD EPYC 9D25，公开 Q4_K_M 模型 + q4 文本）。本 fork 列在测试 VPS（2 线程，`-t 2`）上使用本 fork 默认 **Anima Turbo v1.1 Q8_0 DiT + Qwen3-0.6B q6_K 文本**，`--cfg-scale 1`、euler/beta、4 步、seed 42、`--mmap` + pageout 测得。fork 时间为从进程启动到保存 PNG 的总 wall 时间；除注明外各运行 1 次，受主机负载影响。硬件和默认模型不同，请比较同一列内各行，而不是跨列的绝对时间。

| 设置 | upstream v1.2 (Muse) | upstream v1.1 (Muse) | 本 fork (测试 VPS, Q8+q6) |
|---|---:|---:|---:|
| 512×512、4 步 | 1 分 16 秒（可用 RAM 少：1 分 32 秒） | 1 分 31 秒 | **17.4–21.9 秒**（2 次，已更新） |
| 832×1216、两阶段生成（t2i） | 2 分 09 秒〜2 分 19 秒 | 2 分 58 秒〜3 分 15 秒（繁忙：5 分 10 秒） | **26.6 秒**（已更新） |
| 832×1216、两阶段生成（角色 LoRA） | 3 分 05 秒 | 3 分 20 秒 | 未测量 |
| 832×1216、两阶段生成（SnapRef，命中缓存） | 3 分 11 秒（首次：3 分 45 秒） | 3 分 47 秒 | **32.8 秒** |
| 512×512、角色 LoRA | 未测量 | 2 分 38 秒（繁忙） | 未测量 |
| 512×512、SnapRef，首次 / 下一张 | 未测量 | 3 分 15 秒〜3 分 28 秒 / 2 分 38 秒（繁忙） | **29.3 秒 / 20.1 秒** |

**832×1216 fast 模式与普通模式对比（4 步）**

| 条件（832×1216） | upstream 普通 (Muse) | upstream fast (Muse) | upstream 变化 | 本 fork 普通 | 本 fork fast | fork 变化 |
|---|---:|---:|---:|---:|---:|---:|
| t2i | 127.6 秒 | 77.7 秒 | -39% | **26.6 秒** | **18.2 秒** | **-32%** |
| t2i、全身（重绘 1 张小脸） | 114.5 秒 | 92.1 秒 | -20% | 28.6 秒 | 19.7 秒 | -31% |
| 角色 LoRA | 126.6 秒 | 79.6 秒 | -37% | 未测量 | 未测量 | - |
| SnapRef | 154.7 秒 | 95.8 秒 | -38% | 32.8 秒 | 26.1 秒 | -20% |

SnapRef 使用 `snapref_v3.safetensors` 与参考图 `docs/images/snapref_reference.png`，命中缓存时复用已保存的解析结果。fork 数值已于 2027-01-02 用当前 fast-block 构建更新：512×512 行为 2 次（显示范围），其余为各 1 次（受主机负载影响）。测试资产中没有角色 LoRA 文件，因此未测量角色 LoRA。upstream v1.2/v1.1 与 v1.5 数值转录自下方 upstream README。

**包含内容**

- `webui/`: 文本编码器下拉框、自动优先级 `q6_K → BF16 → q4`、q8 prefetch 等
- `patches/independent/stable-diffusion-att32.patch`, `patches/independent/ggml-att32.patch`: 面向 `sepiablue-ai/stable-diffusion.cpp` 的 `anima-lowmem` 分支（base `8ce5f18e5bd9`）与 `leejet/ggml`（`5db9ef6`）的参考补丁。应用与构建步骤见 `patches/independent/README.md`
- `docs/independent-amx-q8.md`: 测量结果、精度实验和注意事项

**范围与注意**

- 不包含模型和二进制文件；模型与 upstream 许可证保持不变。
- 参考补丁面向 `anima-lowmem` 基准 `8ce5f18` 开发，但也能干净地应用到 upstream v1.5（`anima-lowmem-8` / `9aeabbd`、ggml `5db9ef6`，并在本补丁之后应用 upstream `avx_vnni_ggml.patch`）。已测试该合并构建：常规 512x512 输出与 att32 逐位一致，`--fast`（832x1216，含小脸重绘）在 CLI 与 fork WebUI 中均可正常工作。在 `--no-mmap` 下 pageout 会自动禁用：`/proc/self/maps` 守卫只对 file-backed 映射执行 pageout，因此使用 `--no-mmap` 时 peak RSS 约为 4GB、sampling 约为 4.3 秒（不会因 swap 变慢），输出仍为 bit-identical。默认 mmap 模式下 pageout 仍生效（peak RSS 约 2.7GB，关闭时约 4GB）。可用 `SD_WQ_PAGEOUT=0` 显式关闭。
- 下方的 upstream `install.sh` 与 v1.5 文档仍是安装正常 upstream 版本的正式步骤。

使用测试用的官方风格 LoRA（`anima-greg-rutkowski-style`）验证了 LoRA 支持：896/896 个 diffusion tensor 以 forward 模式应用。在测试 VPS 上，512×512 4 步风格 LoRA 通过 fast-block AMX 路径运行（更新测量：wall 约 18.7 秒，sample 17.8 秒；早先单对测量：sample 约 19.9 秒，对比 generic fallback 约 34.4 秒；主机负载有波动）；重复运行与强制 AVX twin 均得到 **MSE 0**（相同 fast-block 条件下 bit-identical）。`--fast` 832×1216 4 步 + 风格 LoRA 正常完成（更新测量：wall 约 27.0 秒，sample 19.7 秒；Steppe upscaler 与人脸检测正常运行，confidence 1.000）。上表中的角色 LoRA 行仍因没有角色 LoRA 资源而未测量；风格 LoRA 输出与无 LoRA 输出有意不同。
所有 `--fast` 基准数值均采用 4 步、`qwen3-q6_K` text encoder 的性能测量协议，不是质量参考。低步数 fast 输出可能在手部、头发和线稿处出现局部伪影。质量检查请使用生产用 BF16 text encoder（`qwen_3_06b_base.safetensors`）并采用 8 步以上或 normal two-stage：[4 步 BF16 示例](docs/images/fast_bf16_4step_example.png)、[8 步 BF16 示例](docs/images/fast_bf16_8step_example.png)（相同提示词与 seed）。

**为什么利用 Intel SMT 和 AMX**

测试 VPS 提供 2 个物理核心 × SMT2 = 4 个逻辑 CPU。`-t 2` 生成器只使用 2 个 worker 线程，因此同核心的兄弟逻辑 CPU 大多空闲。在支持 AMX 的英特尔 CPU 上，AMX TMUL 是与 AVX-512 FMA 路径不同的执行单元：在我们的微基准中，一个兄弟线程的 AVX-512 循环保持约 100%，同时另一个兄弟线程的 AMX-INT8 保持约 96%。本 fork 的目标不是向同一个 AVX-512 单元增加线程，而是利用空闲的 SMT 容量运行 AMX-INT8 tile（配合 bit-identical 的 AVX-512 VNNI twin 路径以保证确定性）来获得速度。

**与 upstream 引擎的实测速度**

同一测试 VPS（2 线程、512x512、seed 77、Q8_0 DiT + q6_K 文本），upstream 原版 `sd-cli` 对比本 fork 的 `att32` `sd-cli`。顺序交替运行，受主机负载影响。

| 步数 | upstream 原版 (sample / wall) | 本 fork att32 (sample / wall) | 倍数 (sample / wall) |
|---|---:|---:|---:|
| 1 | 26.18–27.76 秒 / 28.17–29.56 秒 | **4.68–4.87 秒 / 5.44–5.77 秒** | **约 5.6× / 约 5.1×** |
| 4 | 100.40 秒 / 102.11 秒 | **12.90 秒 / 13.71 秒** | **约 7.8× / 约 7.4×** |

upstream 原版是开展这项工作时原有的未修改引擎；本 fork 的提速来自 fast-block int8/AMX 路径、Q8 fast matmul、attention/VAE fusion 和 pageout。比较时两侧使用相同的 Q8+q6 模型。

**RAM 消耗与 pageout 优化**

原 anima-cpu 的默认设置是 Anima Q4 + Qwen3 q4，而本 fork 的默认设置为获得更高的画面保真度使用 **Anima Q8_0 + Qwen3 q6_K**，这会因更大的 DiT 权重和 fast-block int8 缓存而增加内存使用。为抵消这一点，`att32` 在构建缓存后释放不再使用的原 mmap 权重页：CLI peak RSS **3677 → 2665MB**、WebUI q6_K `sd-server` RSS **4486 → 3733MB**，输出 bit-identical 且未观察到速度损失。即使经过该优化，Q8+q6 默认配置仍比原 upstream Q4+q4 基准（原引擎 peak RSS 约 1.43GB）占用更多内存；这是更高精度默认值的代价，不是泄漏。

---

**版本：v1.6**（[更新日志](#更新日志)；与模型版本 Anima Turbo v1.1 无关）

用于在无 GPU 的纯 CPU 环境（例如约 1.1 GB 可用内存的 Muse VM）上生成 Anima 插画的步骤与脚本。

这是一个非官方项目，与 Anima 开发方（CircleStone Labs）、stable-diffusion.cpp 和 SnapRef 无关。

## 功能概览

- 基于 stable-diffusion.cpp（sd-cli）与最小化模型组合，仅使用 CPU 生成 Anima 插画
- Muse VM 实测数据（当前 Q4 模型，AMD EPYC 9D25 / `zen4`）。由于 Muse 使用共享 CPU，耗时随负载与可用内存波动幅度接近 2 倍：

  | 设置 | v1.2（CPU 空闲） | v1.1 参考值 |
  |---|---|---|
  | 512×512・4 步 | 1 分 16 秒（可用内存较少：1 分 32 秒） | 1 分 31 秒 |
  | 832×1216・两阶段生成（t2i） | 2 分 09 秒〜2 分 19 秒 | 2 分 58 秒〜3 分 15 秒（繁忙时 5 分 10 秒） |
  | 832×1216・两阶段生成（角色 LoRA） | 3 分 05 秒 | 3 分 20 秒 |
  | 832×1216・两阶段生成（SnapRef，命中缓存） | 3 分 11 秒（首次 3 分 45 秒） | 3 分 47 秒 |
  | 512×512・角色 LoRA | 未测量 | 2 分 38 秒（繁忙时） |
  | 512×512・参考图（SnapRef），首次 / 后续 | 未测量 | 3 分 15 秒〜3 分 28 秒 / 2 分 38 秒（繁忙时） |

  v1.2 的数据基于 `anima-lowmem-6`（2026-12-27，EPYC 9D25）测得。同宿主机对比与详情见下方对比图及 [docs/benchmarks.md](docs/benchmarks.md)（英文）。
  v1.3 生成的图像完全一致且耗时更短。由于测试条件不同，未列入上表，详见 [v1.2 与 v1.3 对比](#v12-与-v13-对比8321216-两阶段生成muse-实测2026-12-29)。
  - 832×1216 等大图采用“先半尺寸构图，再放大精修”的两阶段生成方案，耗时约为单阶段的 40%（Muse 实测：单阶段约 7 分钟 → v1.1 为 2 分 58 秒〜3 分 15 秒 → v1.2 为 2 分 09 秒〜2 分 19 秒）。v1.2 起也不再需要 `--vae-tiling`。相同种子下，两阶段构图与单阶段会有所不同
  - 使用角色 LoRA 时，旧版（Q3）约慢 1.3 倍；在 WSL2（512×512）下几乎没有额外耗时，在 Muse 的 832×1216 两阶段生成中则从 v1.1 的 200.4 秒降至 v1.2 的 184.7 秒（-8%）
- 支持将 sd-scripts 格式或 ComfyUI 格式的角色 LoRA 转换为 sd.cpp 格式并加载使用（`tools/convert_lora.py`，用法见 SKILL.md）
- **无需 LoRA，仅凭 1 张参考图还原角色**（将 [SnapRef](https://github.com/ArcAnima/SnapRef) v3 移植到 sd.cpp：`-r 图片 --snapref snapref_v3.safetensors`）。使用同一张参考图生成第 2 张及之后的图像时，会复用已缓存的解析结果以缩短耗时（Muse 实测：v1.2 832×1216 两阶段由 3 分 45 秒降至 3 分 11 秒；v1.1 512×512 繁忙时由 3 分 15 秒降至 2 分 38 秒）
- **高速引擎：像素级完全一致，绘制更快**（面向支持 AVX-512 VNNI 的 CPU；在 832×1216 下，Muse 缩短 23%〜27%，Ryzen AI Max+ 395 约缩短 50%；v1.3 起已内置于发布版 sd-cli，无需额外配置，详见[下文](#高速引擎avx-512)）
- **用于大图的高速模式**（`--fast`；Muse 上 832×1216 缩短 37%〜39%；v1.5 起，详见[下文](#高速模式--fastv15-起)）
- **让大图线条更干净的高画质模式**（耗时约为常规的 2 倍；v1.6 起，详见[下文](#高画质模式v16-起)）
- **可在浏览器中绘制、浏览与搜索的 WebUI**（面向桌面电脑；通过 `webui.sh` 启动，无需额外安装依赖，详见[下文](#webui)）

## 高速模式（`--fast`，v1.5 起）

比常规的两阶段生成更快地绘制 832×1216 等大图。先以一半的宽高绘制，再用 [Steppe](https://huggingface.co/TensorForger/Steppe-Wan2.1)（20M，1 步）放大 2 倍。像全身图这样脸部较小时，会自动检测并重绘脸部（最多 2 张）。

```sh
bin-lowmem/sd-cli （常用参数） -W 832 -H 1216 --fast -o outputs/fast.png
```

Muse 实测（2026-12-31，AMD EPYC 9D25，4 步，`-t 2`，seed 42，各 1 次）：

| 条件（832×1216） | 常规（两阶段） | 高速 | 缩短 |
|---|---:|---:|---:|
| t2i | 127.6 秒 | **77.7 秒** | -39% |
| t2i，全身（重绘 1 张小脸） | 114.5 秒 | **92.1 秒** | -20% |
| 角色 LoRA | 126.6 秒 | **79.6 秒** | -37% |
| SnapRef | 154.7 秒 | **95.8 秒** | -38% |

- **生成的图像与常规模式不同。** 由于省去了最后的精修，常规模式的细节通常更丰富。常规模式的图像与以前相同。
- 在 Muse 上，每重绘一张小脸约需 16 秒。可用 `--no-face-fix` 关闭。
- `-W` 与 `-H` 直接填写成品尺寸。不能与 `--hires` 同时使用。
- 小于 98 万像素时会自动使用常规模式。最后一行的 `832x1216 fast` 或 `normal` 会显示实际使用的模式。
- 请在提示词中写明眼睛颜色，否则容易变成棕色。
- 在 Muse 上，内存占用最多增加 46 MB。

## 高画质模式（v1.6 起）

让 832×1216 图像的线条比常规两阶段生成更干净，耗时约为常规的 2 倍。先以一半的宽高绘制 4 步，用与高速模式相同的 Steppe 放大到 2 倍，再进行 4 步精修（常规模式为 1 步）。

使用 Agent 时，请说“用高画质画”。自行运行时，请在模型所在目录（`~/anima`）中这样指定：

```sh
bin-lowmem/sd-cli （常用参数） -W 416 -H 608 --steps 4 \
  --hires --hires-width 832 --hires-height 1216 \
  --hires-upscaler steppe-wan21 --hires-upscalers-dir . \
  --hires-sigmas 0.8,0.6,0.4,0.2,0.0 -o outputs/hq.png
```

Muse 实测（AMD EPYC 9D25，`-t 2`，各 1 次；除标有 ※ 的数值外，均测于 2027-01-02）：

| 条件（832×1216） | 常规（两阶段） | 高画质 | 耗时 |
|---|---:|---:|---:|
| t2i・1 人、上半身 | 110.3 秒 | 250.7 秒 | 2.27 倍 |
| t2i・3 人、全身 | 137.0 秒 | 267.7 秒 | 1.95 倍 |
| 角色 LoRA | 126.6 秒 ※ | 276.6 秒 | 2.18 倍 |
| SnapRef（新参考图） | 140.6 秒 ※ | 305.6 秒 | 2.17 倍 |

※ 常规模式的这两个时间是在其他日期测得的：角色 LoRA 为 2026-12-31 的 v1.5，SnapRef 为 2027-01-01 的 v1.5.1 发布前构建。提示词、种子和 CPU 型号均与高画质相同。

左侧为常规，右侧为高画质。两侧放大的是同一位置，选取的是差异较明显的部分。常规一侧所用的版本写在图片下方（未注明的为 v1.5.1）。

<img src="docs/images/muse_v16_high_quality_1_detective.jpg" width="720" alt="常规与高画质对比（侦探）">

<img src="docs/images/muse_v16_high_quality_2_character_lora.jpg" width="720" alt="常规与高画质对比（角色 LoRA）">

<img src="docs/images/muse_v16_high_quality_3_snapref.jpg" width="720" alt="常规与高画质对比（SnapRef）">

<img src="docs/images/muse_v16_high_quality_4_three_girls.jpg" width="720" alt="常规与高画质对比（3 人）">

- 构图与常规模式基本相同，但颜色、小物件等内容也会略有变化。
- 手和手臂仍可能画坏。
- Muse 实测的峰值独占内存比常规模式多 28〜33 MB。
- 最后一行与常规模式相同，显示 `832x1216 normal`。
- 目前还不能在 WebUI 中使用。

## v1.2 与 v1.3 对比（832×1216 两阶段生成，Muse 实测，2026-12-29）

<img src="docs/images/muse_v12_vs_v13_832x1216.jpg" width="560" alt="v1.2 与 v1.3 对比（832×1216 图像的上半部分）">

图中仅截取了 832×1216 竖图的上半部分，经缩小后并排展示。

在同一台 Muse VM（AMD EPYC 9D25、`libggml-cpu-zen4.so`、公开版 Q4_K_M、4+1 步、`--cfg-scale 1`、euler/beta、`-t 2`、seed 42）上，对比两个发布版 sd-cli 的实测结果：

| 条件（832×1216 两阶段） | v1.2（`anima-lowmem-6`） | v1.3（`anima-lowmem-7`） | 缩短 |
|---|---:|---:|---:|
| t2i（2 次平均） | 134.4 秒 | **103.7 秒** | **-23%** |
| 角色 LoRA | 147.4 秒 | **108.3 秒** | **-27%** |
| SnapRef（新参考图） | 176.1 秒 | **130.5 秒** | **-26%** |

- 3 种条件下，v1.2 与 v1.3 的图像均逐像素完全一致（基于 sd-cli 输出的原始 PNG 比较）。
- 角色 LoRA 与 SnapRef 为单次测量值。Muse 使用共享 CPU，每次耗时会有波动。

## v1.1 与 v1.2 对比（832×1216 两阶段生成，Muse 实测，2026-12-27）

<img src="docs/images/muse_v11_vs_v12_832x1216.jpg" width="560" alt="v1.1 与 v1.2 832x1216 对比">

在同一宿主机 Muse VM（AMD EPYC 9D25、`libggml-cpu-zen4.so`、公开版 Q4_K_M、4+1 步、`--cfg-scale 1`、euler/beta、`-t 2`）上，使用各版本默认设置（v1.1 开启 `--vae-tiling`，v1.2 关闭 `--vae-tiling`）对比的实测结果：

| 条件（832×1216 两阶段） | v1.1（`anima-lowmem-5`） | v1.2（`anima-lowmem-6`） | 缩短 |
|---|---:|---:|---:|
| t2i（seed 42） | 177.5 秒 | **139.1 秒** | **-22%** |
| 角色 LoRA（seed 45） | 200.4 秒 | **184.7 秒** | **-8%** |
| SnapRef（seed 42，命中缓存） | 227.4 秒 | **190.5 秒** | **-16%** |

- 3 种条件下 VAE 解码耗时均从约 24 秒降至约 14 秒，且无需 `--vae-tiling` 即可将峰值独占内存从 2316 MiB 降至 477 MiB。
- 3 种条件下构图基本一致且无崩坏（受 `trim_text.patch` 与 AVX-512 BF16 Flash Attention 舍入差异影响，细节略有变化）。
- 在 v1.1 开启 `--vae-tiling` 时生成的 SnapRef 缓存，在 v1.2 去掉 `--vae-tiling` 后仅会在首次重新生成（此后将复用新缓存，输出逐字节一致）。

## 从 Q3 升级到 Q4（WSL2 实测，2026-12-22）

**本节中的 Q4 数据基于自制 Q4（1316 MB）测得。** `install.sh` 下载的是公开版 Q4_K_M（1384 MB），量化方式不同，本表各项尚未针对公开版重测（Muse 上的耗时见上方表格）。

| | 旧版（Q3） | 当前（Q4＋低内存版 sd-cli） |
|---|---|---|
| 与未量化模型的接近程度（PSNR，6 组提示词平均） | 12.3 dB | 16.7 dB |
| 峰值内存 | 1876 MiB | 约 1140 MiB（采样时；解码时约 250 MiB） |
| 采样耗时（内存上限 1000 MB / 800 MB） | 83.7 秒 / 84.7 秒 | 86.6 秒 / 84.4 秒 |

- 模型体积大了约 290 MB（公开版约 360 MB），但由于先释放仅用一次的权重，并只对超出可用内存的部分从磁盘流式读取，采样时的内存占用与耗时基本保持不变。
- 末尾的图像解码跳过会被丢弃的帧，耗时缩短约 30%（WSL2 上从 7.8 秒降至 5.4 秒），输出图像不变。
- 手臂和手部崩坏问题仍可能出现，未量化模型同样如此。
- 图像像素保持 sd-cli 原始输出，仅清除了 PNG 中内嵌的生成参数。

## 示例（旧版 Q3，Muse 实测，2026-12-13）

<img src="docs/images/muse_512x512_4step.png" width="384" alt="示例">

- 512×512・4 步・`--cfg-scale 1`・euler・`-t 2`：149.9 秒（采样 122.6 秒，解码 24.4 秒），测试时 Muse CPU 较忙。
- 同条件下使用角色 LoRA：198.1 秒（采样 168.0 秒，解码 24.6 秒），约长 1.3 倍。
- 图像像素保持 sd-cli 原始输出（无缩放或修图），仅清除了 sd-cli 写入 PNG 的生成信息（提示词等）。

## 参考图还原角色（SnapRef，旧版 Q3，WSL2 实测，2026-12-17）

<img src="docs/images/snapref_reference.png" width="256" alt="参考图"> <img src="docs/images/wsl_snapref_512x512_4step.png" width="256" alt="开启 SnapRef"> <img src="docs/images/wsl_nosnapref_512x512_4step.png" width="256" alt="关闭 SnapRef">

从左至右依次为：参考图、开启 SnapRef、关闭 SnapRef（相同提示词与种子）。提示词未写发色、瞳色或服装，仅描述场景（`1girl, solo, upper body, sitting at a cafe table, holding a coffee cup, ...`）。

- 512×512・4 步・`--cfg-scale 1`・euler・`-t 2`（Intel Core i3-12100F，WSL2）：关闭 SnapRef 为 78.7 秒 → 开启后为 115.6 秒（含参考图处理 23.9 秒）。
- sd-cli 会将参考图等比缩小至约 512×512（0.25 百万像素，不放大）。
- 已确认移植实现与 ComfyUI 官方 SnapRef 节点结果一致（同模型同种子下，ComfyUI 与 sd.cpp 的差异程度与不使用 SnapRef 时相当，PSNR 35.1 dB）。详情见 [docs/benchmarks.md](docs/benchmarks.md)。
- 生成图像像素保持 sd-cli 原始输出，仅清除了 PNG 中内嵌的生成参数。

## 安装

适用于 Linux x86_64。需要 `curl`、`sha256sum`，以及用于解压 zip 的 `unzip` 或 `python3`。发布版 sd-cli 需要 glibc 2.38 及以上（Ubuntu 24.04、Debian 13 等），无法在 Ubuntu 22.04 或 Debian 12 上启动。

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- 将 sd-cli（位于 `bin-lowmem/`）与模型存放到 `~/anima/`（可通过环境变量 `ANIMA_HOME` 修改），合计约 2.1 GB。不会改动旧版的 `bin/`、`bin-snapref/` 或 `anima-q3.gguf`。
- 若仓库的 `assets/` 目录下已存在对应文件，则直接使用而跳过下载（仍会校验 SHA256）。
- 所有文件都会校验 SHA256。脚本可重复安全执行：已就绪的文件不会重复下载，中断的下载支持断点续传。
- sd-cli 依赖 `libgomp.so.1`。若缺失，`install.sh` 会中止提示，请通过 `sudo apt install libgomp1` 等命令安装。
- 如需根据参考图绘制角色（SnapRef），请执行一次 `bash ~/anima-cpu/install.sh --snapref`，这会额外下载 SnapRef v3 适配器（764 MB）。不加 `--snapref` 则不会添加任何额外文件，与此前完全一致。

### 更新方法（从 v1.2 或更早版本）

执行 `git pull` 后重新运行 `install.sh`：

```sh
git -C ~/anima-cpu pull
bash ~/anima-cpu/install.sh
```

- 只会重新下载有更新的文件。从 v1.2 升级到 v1.3 时仅更新 sd-cli（约 36 MB），模型、LoRA 和已生成的图片都会保留。从 v1.4 升级到 v1.5 时，只下载 sd-cli（约 39 MB）和高速模式所用的放大模型（39 MB）。从 v1.5 升级到 v1.5.1 时，只下载 sd-cli（约 39 MB）。从 v1.5.1 升级到 v1.6 时，无需下载任何文件。
- 作为 Agent 技能使用时，每次绘制前都会按流程执行上述两条命令，因此会自动保持最新。

### install.sh 会做什么

为便于运行前审阅，在此列出其行为：

- **下载来源（6 处）：** sd.cpp fork 的 Release（sd-cli zip 包）、Hugging Face 上的 4 个仓库（Q4 模型、文本编码器、VAE 与高速模式所用的放大模型），以及 GitHub 上的 madebyollin/taehv（轻量 VAE）。加上 `--snapref` 时还会下载 Hugging Face 上的 SnapRef v3。详情见下方“组成”表。
- **校验：** 每个文件放入目标目录前都会与 `install.sh` 中记录的 SHA256 核对，不一致则不会安装。
- **写入位置：** 仅写入 `~/anima/`（可通过 `ANIMA_HOME` 修改），不使用 sudo。
- **运行内容：** 启动一次解压后的 `sd-cli --version` 以验证其可正常运行。

## 生成方法

安装完成后，具体步骤见 [skills/anima-cpu/SKILL.md](skills/anima-cpu/SKILL.md)（包含命令示例与 LoRA 转换方法），同时兼容 Claude 等 Agent 的技能格式。

## 高速引擎（AVX-512）

由 [robustonian](https://github.com/robustonian) 贡献（[PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2)）。自 v1.3 起已内置于发布版 sd-cli，在支持的 CPU 上会自动启用。

可在支持 AVX-512 VNNI 的 CPU（AMD Zen 4 / Zen 5、Intel Ice Lake、Cascade Lake 及后续服务器处理器等）上加速采样与解码。生成结果与 v1.2 **逐像素完全一致**。不支持的 CPU 会继续使用原有代码路径，输出同样一致。实际提速幅度取决于 CPU 型号与负载情况。

2026-12-29 实测（使用与 v1.3 包含相同补丁的发布前构建测量；v1.3 发布版在 Muse 上的结果见 [v1.2 与 v1.3 对比](#v12-与-v13-对比8321216-两阶段生成muse-实测2026-12-29)）：

| 条件 | v1.2 | 高速引擎 | 缩短 |
|---|---:|---:|---:|
| Muse，832×1216，t2i | 154.5 秒 | **116.8 秒** | -24% |
| Muse，832×1216，角色 LoRA | 151.5 秒 | **128.7 秒** | -15% |
| Muse，832×1216，SnapRef | 218.7 秒 | **167.1 秒** | -24% |
| Ryzen，512×512，4 步 | 5.09 秒 | **2.52 秒** | -50% |
| Ryzen，832×1216，两阶段生成 | 11.14 秒 | **5.52 秒** | -50% |
| Ryzen，512×512，角色 LoRA | 7.47 秒 | **3.24 秒** | -57% |
| Ryzen，832×1216，两阶段生成，角色 LoRA | 13.86 秒 | **6.74 秒** | -51% |
| Ryzen，512×512，SnapRef（第 2 张起） | 6.97 秒 | **3.10 秒** | -56% |

Muse 为共享 CPU，耗时会有波动。Ryzen 为 AI Max+ 395（16 核，设定功耗 54 W）：从 `sd-cli` 启动到写入文件，两者交替运行各 3 次、每次间隔休息 8 秒，取中位数。

在 Ryzen 上，峰值独占内存：512×512 从 219 降至 172 MB，832×1216 从 518 降至 495 MB，SnapRef 第 2 张起从 725 降至 194 MB；读取新参考图时则从 830 略升至 894 MB。不支持 AVX-512 BF16 的 CPU（如 Ice Lake、Cascade Lake）提速幅度较小，在此 Ryzen 的虚拟机中约缩短 30%。

- **关闭方式：** 可通过 `SD_FAST_BLOCK=0`、`SD_FAST_CONV=0`、`SD_FAST_MATMUL=0` 分别回退到原始实现（输出图像相同）。
- **验证情况：** 在涵盖尺寸、步数、CFG、LoRA、底图、SnapRef 等共 55 组组合、GCC 11〜15，以及虚拟机模拟的 4 种 CPU（Zen 4、Cooper Lake、Ice Lake、Cascade Lake）上均逐像素一致；在 Muse、无 AVX-512 的 Core i3-12100F（公开版 Q4_K_M）以及支持 AMX 的 Xeon（Sapphire Rapids）上也均一致。除上述平台外的实机尚未测试。原理与测试详情见 [docs/benchmarks.md](docs/benchmarks.md#the-fast-engine-2026-12-29)（英文）。

## WebUI

<img src="docs/images/webui.jpg" width="720" alt="WebUI 界面">

```sh
bash ~/anima-cpu/webui.sh
```

浏览器将打开 `http://127.0.0.1:7860/`。仅依赖 Python 标准库，运行完 `install.sh` 后无需安装其他组件。面向桌面电脑设计；在 Muse VM 上仅验证了可正常启动。

- 支持标签提示补全、实时进度预览、任务队列、LoRA、参考图、底图、局部重绘、高清放大与对比表
- 可搜索、筛选和对比已生成图片（也支持读取 `sd-cli` 或 ComfyUI 的作品），1 万张图片下搜索也仅需数毫秒
- 实时显示 CPU、内存与温度（仅在浏览页面时采集）
- 空闲时自动卸载模型以释放内存
- 默认仅限本机访问；加上 `--lan` 参数后，同局域网的电脑或手机可通过启动时打印的带密钥 URL 访问

详细用法与实测数据见 [docs/webui.zh.md](docs/webui.zh.md)。

## 在 Muse 上使用的注意事项

- **安装与生成期间，Muse 的聊天响应会变慢。** Muse VM 采用共享 CPU（等效约 1.5 核），且 Agent 本身也运行在同一台 VM 的 CPU 和内存上。安装需数分钟，单张生成约需 1.5〜3.5 分钟（繁忙时段或不同设置/宿主机下可能更久），请预期期间聊天回复会较迟缓。
- 请在前台逐张生成（并发运行 2 个任务会因内存不足被强制终止）。

## 组成（仓库不包含模型文件）

本仓库不包含模型本体。`install.sh` 会从下列来源下载（Anima 与 Qwen3 为第三方提供的 GGUF 量化版本）。

| 保存文件名 | 内容 | 来源 |
|---|---|---|
| `anima-q4.gguf` | Anima Turbo v1.1 的 Q4_K_M（约 1.4 GB） | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S（约 366 MB，文本编码器） | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae（243 MB） | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1（22 MB，轻量 VAE；完整 VAE 179 秒 → 初期 27 秒，v1.2 下 512×512 约 4 秒、832×1216 约 14 秒） | madebyollin/taehv（GitHub） |
| `snapref_v3.safetensors` | SnapRef v3 适配器（764 MB，仅 `--snapref` 时下载） | 0ppxnhximxr/snapref-v3 |
| `steppe-wan21.safetensors` | Steppe Wan2.1 20M（39 MB，高速模式与高画质模式所用的放大模型） | TensorForger/Steppe-Wan2.1 |
| `bin-lowmem/` | 基于 stable-diffusion.cpp `master-1239-786ac39` 合入 SnapRef、低内存优化与高速引擎的 Linux x86_64 CPU 构建（见下文） | sepiablue-ai/stable-diffusion.cpp（fork） |

### 关于 bin-lowmem/ 中的 sd-cli

基于已移植 SnapRef 的 [sepiablue-ai/stable-diffusion.cpp](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-snapref)（分支 `anima-snapref`，c449be7），按顺序应用以下补丁：[patches/anima_lowmem.patch](patches/anima_lowmem.patch)（低内存化）、[patches/tae_skip_frames.patch](patches/tae_skip_frames.patch)（跳过解码冗余帧）、[patches/modulate_simd.patch](patches/modulate_simd.patch) 与 [patches/ggml_attention.patch](patches/ggml_attention.patch)（减少采样冗余计算，后者在 `ggml` 目录内应用）、[patches/snapref_cache.patch](patches/snapref_cache.patch)（缓存并复用 SnapRef 解析结果）、[patches/tae_bands.patch](patches/tae_bands.patch)（分带解码以降低内存）、[patches/trim_text.patch](patches/trim_text.patch)（裁剪文本空填充）以及 [patches/ggml_cpu_opt.patch](patches/ggml_cpu_opt.patch)（`im2col` 行级并行与连续访存、`quantize_row_q8_K` 的 AVX-512/AVX2 SIMD 化、AVX-512 BF16 CPU 上的 Flash Attention BF16 与 SoftMax 优化，在 `ggml` 目录中于 `ggml_attention.patch` 之后应用），随后采用官方 Linux Release 的 CMake 配置并增加 `GGML_LLAMAFILE=ON` 编译而成（可加速 LoRA 计算与解码；因浮点舍入顺序变化，图像与更早构建会有极轻微差异）。`trim_text.patch` 与 AVX-512 BF16 Flash Attention 会使舍入略有不同，在 4 步生成中同种子细节会与 v1.1 有所区别（未见画质下降）。可用 `SD_ANIMA_LOWMEM=0` 关闭低内存优化，用 `SD_ANIMA_RAM_MB=N` 指定权重内存上限（默认为可用内存 − 300 MB）；用 `SD_ANIMA_TRIM_TEXT=0` 保留文本填充，用 `SD_TAE_BAND_MB=0` 关闭分带解码，用 `SD_FA_BF16=0` 关闭 AVX-512 BF16 Flash Attention。使用 SnapRef 时的峰值内存为：同一参考图首张 2034 MiB，第 2 张起 1389 MiB（512×512，WSL2）。

v1.3 又新增了高速引擎的两个补丁：[patches/fast_engine.patch](patches/fast_engine.patch) 与 [patches/fast_ggml.patch](patches/fast_ggml.patch)（在 `ggml` 目录内、前两个补丁之后应用）。将矩阵乘法、自注意力、交叉注意力、前馈网络（含 LoRA 与 SnapRef）和卷积融合为单个操作执行，避免将中间值写回内存。累加与舍入顺序完全复刻原有代码，因此输出不会变化。已应用 sd.cpp 侧补丁的源码位于 fork 的 [anima-lowmem](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem) 分支。

v1.5 新增了高速模式与脸部重绘，以及面向支持 AVX-VNNI 的 CPU 的 [patches/avx_vnni_ggml.patch](patches/avx_vnni_ggml.patch)（在 `ggml` 目录内、`fast_ggml.patch` 之后应用）。sd.cpp 侧的源码位于 fork 的 [anima-lowmem-8](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-8) 分支。

v1.5.1 改进了可用内存较少时的处理（[更新日志](#v1512027-01-01)）。sd.cpp 侧的源码位于 fork 的 [anima-lowmem-9](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-9) 分支，`ggml` 的补丁与 v1.5 相同。读取新参考图时的省内存处理可用 `SD_SNAPREF_DIRECT_CAPTURE=0` 关闭。

v1.6 的 sd-cli 与 v1.5.1 相同（`anima-lowmem-9`）。高画质模式由现有功能组合而成。

## 许可证

本仓库中的文件（脚本与文档）采用 [MIT License](LICENSE)。该许可仅适用于本仓库内的文件；`install.sh` 下载的各模型与 stable-diffusion.cpp 分别受其各自来源的许可证约束。

`bin-lowmem/` 中的 sd-cli 是 stable-diffusion.cpp（MIT License）的 fork，包含移植自 SnapRef（Apache-2.0）的代码；相关许可声明已随 fork 和压缩包附上。SnapRef v3 适配器与 Anima 相同，适用 CircleStone Labs Non-Commercial License。高速模式使用的 Steppe，以及压缩包中的脸部检测模型（由 [light-anime-face-detector](https://github.com/cheese-roll/light-anime-face-detector) 转换而来）采用 MIT License。

`anima-q4.gguf` 是第三方对 Anima Turbo v1.1 进行量子化修改后的版本，并非官方产品。

Anima 采用 CircleStone Labs Non-Commercial License，模型及其衍生品（包括 LoRA）仅限非商用。通过 `tools/convert_lora.py` 转换的 LoRA 仍属原 LoRA 的衍生品，因此同样仅限非商用。生成的图像（Outputs）本身据说明可用于商业用途。详情请查阅官方模型卡片与 LICENSE。

## 验证状态

- **Muse VM（2026-12-27，v1.2，公开版 Q4_K_M）：** 已在 AMD EPYC 9D25（`zen4`）上验证全新安装（`install.sh --snapref`）、512×512（1 分 16 秒，峰值独占内存 205 MiB）、832×1216 两阶段生成（t2i 2 分 09 秒〜2 分 19 秒、峰值独占内存 477 MiB；角色 LoRA 3 分 05 秒；SnapRef 命中缓存 3 分 11 秒）；在 Intel Xeon Platinum 8321HC（`cooperlake`）宿主机上也已验证可跑通两阶段生成、角色 LoRA 与 SnapRef。
- **Muse VM（2026-12-29，v1.3，AMD EPYC 9D25 / `zen4`）：** 在 832×1216 两阶段生成下验证 t2i、角色 LoRA 与 SnapRef（新参考图），与 v1.2 逐像素完全一致，耗时缩短 23%〜27%。
- **Muse VM（2026-12-31，v1.5 发布前构建）：** 已在常规模式与高速模式下验证 832×1216 的 t2i、角色 LoRA 与 SnapRef。常规模式的图像与 v1.4 逐像素一致。
- **Muse VM（2027-01-01，v1.5.1 发布前构建，AMD EPYC 9D25）：** 在相同条件下用 v1.5 与 v1.5.1 绘制并比较了 10 组 832×1216 图像（常规模式、高速模式、使用新参考图的 SnapRef）。9 组逐像素一致；解码分两次进行的 1 组，颜色最多相差 1/255。
- **WSL2（Ubuntu 24.04，v1.2）：** 已用 Anima base 的 Q4 验证 512×512、832×1216 两阶段生成、角色 LoRA、SnapRef 与离线安装。
- **WSL2（Ubuntu 24.04，Core i3-12100F，无 AVX-512，v1.3）：** 已验证空目录全新安装、从 v1.2 升级，以及使用公开版 Q4_K_M 与 v1.2 逐像素一致（512×512、832×1216 两阶段生成、角色 LoRA、SnapRef）。
- **WSL2（Ubuntu 24.04，Core i3-12100F，WebUI，2026-12-30）：** 已验证从 Windows 浏览器打开并生成，结果与 `sd-cli` 逐像素一致（512×512、832×1216 两阶段生成、角色 LoRA、SnapRef）。
- **AMD Ryzen AI Max+ 395（Ubuntu 24.04，2026-12-29）：** robustonian 已验证高速引擎及 v1.3 下的 WebUI。

## 更新日志

### v1.6（2027-01-02）

- 新增高画质模式，让 832×1216 图像的线条更干净，耗时约为常规的 2 倍（Muse 实测 110 → 251 秒、137 → 268 秒，各 1 次）。对 Agent 说“用高画质画”即可使用（[详情](#高画质模式v16-起)）
- sd-cli 与模型和 v1.5.1 相同，常规模式与高速模式的图像不变

### v1.5.1（2027-01-01）

可用内存较少时，更容易把图画完。绘制方式与 v1.5 相同。

- 内存不足时，会自动将图像解码分为上下两次进行。832×1216 高速模式下，峰值独占内存由 509 MB 降至 329 MB（Muse，各 1 次）。分次解码的图像，颜色可能有极小差异（已确认的范围内最多 3/255；若重绘了小脸，脸部周围的差异可能更大）。源自 [koxn-dev](https://github.com/koxn-dev) 的调查与提案（[Issue #8](https://github.com/sepiablue-ai/anima-cpu/issues/8)）
- 降低了 SnapRef 使用新参考图绘制第一张图时的内存：峰值独占内存由 884 MB 降至 573 MB（Muse，832×1216，各 1 次），图像不变。由 [aldier-g](https://github.com/aldier-g) 贡献（[PR #6](https://github.com/sepiablue-ai/anima-cpu/pull/6)）
- 准备计算时，曾因把实际不会用到的内存也计算在内而以“内存不足”停止；现在只显示警告并继续
- 可用内存极少时，仍可能中途停止，尤其是高速模式重绘小脸时，以及 SnapRef 读取参考图时。遇到这种情况，请稍等片刻后重新绘制。在 PC 上使用时，关闭其他占用较大的程序可以腾出内存

### v1.5（2026-12-31）

- 新增用于大图的高速模式（`--fast`，WebUI 中为“高速”）。在 Muse 上绘制 832×1216 时，比常规模式缩短 37%〜39%；重绘了 1 张小脸的图像缩短 20%（[详情](#高速模式--fastv15-起)）
- 在没有 AVX-512 但支持 AVX-VNNI 的 CPU（如第 12 代 Intel Core）上，绘制更快且图像逐像素一致。Core i3-12100F 绘制 832×1216 由 90.3 秒降至 59.0 秒
- 不加 `--mmap` 也能以较少内存运行（可用 `--no-mmap` 关闭）
- 保存日志会显示图像尺寸，以及使用的是常规模式还是高速模式
- 常规模式的图像与 v1.4 相同

### v1.4（2026-12-30）

WebUI 由 [robustonian](https://github.com/robustonian) 贡献（[PR #3](https://github.com/sepiablue-ai/anima-cpu/pull/3)）。

- 新增可在浏览器中绘制、浏览和搜索的 WebUI（`webui.sh`、[docs/webui.zh.md](docs/webui.zh.md)）。不使用时一切保持原样
- sd-cli 与模型与 v1.3 相同
- WebUI 与说明文档新增简体中文支持（[zhuanqianfish](https://github.com/zhuanqianfish)，[PR #4](https://github.com/sepiablue-ai/anima-cpu/pull/4)）

### v1.3（2026-12-29）

高速引擎与 LoRA 转换工具改进由 [robustonian](https://github.com/robustonian) 贡献（[PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2)）。

- 发布版 sd-cli 内置高速引擎：在支持 AVX-512 VNNI 的 CPU 上像素级无损加速（832×1216 实测：Muse 缩短 23%〜27%，Ryzen AI Max+ 395 约缩短 50%）
- `tools/convert_lora.py` 新增支持 ComfyUI 格式 LoRA；加上 `--auto` 后仅在需要时转换，并会自动复用已转换的文件；大幅降低转换内存（132 MB 的 LoRA 由 142 MB 降至 17 MB）
- 只需执行 `git pull` 与 `install.sh` 即可更新：仅重新下载新版 sd-cli（`anima-lowmem-7`，约 36 MB），模型原样保留。此前通过 `tools/build_fast.sh` 生成的 `~/anima/bin-fast/` 已不再使用，可安全删除

### v1.2（2026-12-27）

- 大幅降低图像解码内存（Muse 实测峰值独占内存：512×512 由 624 降至 205 MiB，832×1216 由 2316 降至 477 MiB），图像不变；832×1216 不再需要指定 `--vae-tiling`
- 通过 `im2col` 并行化与连续访存加速解码（Muse 实测：512×512 由 6.54 降至 3.76 秒，832×1216 由开启分块约 24 秒／关闭 38.69 秒降至约 14 秒）
- 通过裁剪文本填充、`quantize_row_q8_K` 的 AVX-512/AVX2 SIMD 化以及 AVX-512 BF16 CPU 上的 Flash Attention 加速采样（Muse 同宿主机对比 832×1216 两阶段：t2i 177.5 → 139.1 秒 [-22%]，角色 LoRA 200.4 → 184.7 秒 [-8%]，SnapRef 227.4 → 190.5 秒 [-16%]；512×512 91.3 → 75.7 秒）。因舍入差异，同种子细节与 v1.1 略有不同（可通过 `SD_FA_BF16=0` 单独关闭 BF16 加速）
- 去掉 `--vae-tiling` 后，现有 SnapRef 缓存仅会在首次重新创建（后续将复用新缓存）

### v1.1（2026-12-23）

- 模型由 Q3 切换至 Q4
- 改为根据可用内存自适应的低内存版 sd-cli
- 加速采样、解码与 LoRA 计算
- 新增用于 832×1216 等大图的快速两阶段生成流程
- SnapRef 支持缓存并复用参考图解析结果（保留最近使用的 5 份）

### v1.0（2026-12-17）

- 基于 Q3 模型的生成、角色 LoRA 转换与加载，以及 SnapRef（无需 LoRA 还原参考图角色）
