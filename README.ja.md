# anima-cpu

[English](README.md) | [한국어](README.ko.md) | 日本語 | [简体中文](README.zh.md)

## このフォーク独自の作業

これは [sepiablue-ai/anima-cpu](https://github.com/sepiablue-ai/anima-cpu) の upstream **v1.6** をベースにした個人フォークです。以下は upstream のドキュメントで、WebUI に小さなフォーク変更を加え、エンジン作業は参照用パッチと文書で公開しています。

**目的**

- **サーバー向け Intel Xeon CPU** 環境（**AVX/AVX-512 と AMX** 対応、主に VPS 仕様）で、GPU なしに Anima Turbo v1.1 を決定論的に高速化し実用的に動かす。
- fast-block エンジンに AMX-INT8 DiT 経路、AMX と bit-identical な AVX-512 twin カーネル、attention/VAE fusion、Q8_0 GGUF 対応を追加し、真の BF16 DiT + BF16 テキスト基準と比較する。
- 速度と品質を犠牲にせず RAM を削減する。`att32` は fast-block int8 キャッシュを構築した後、不要になった元の mmap 重みページを `madvise(MADV_PAGEOUT)` で解放する。512x512 1step CLI で peak RSS が **3677 → 2665MB**、出力は bit-identical。WebUI の q6_K `sd-server` RSS は **4486 → 3733MB**。
- WebUI でテキストエンコーダを選択可能にし（Settings → Engine → Text encoder）、Qwen3-0.6B 量子化を評価する。既定は q6_K、最高品質は BF16 を選択可能（1step 複数プロンプト平均 **+1.65dB**、RAM **+675MB**、テスト上速度ペナルティなし）。

**upstream 参考値と本フォーク性能の比較**

upstream 列は upstream README の実測値です（Muse VM、共有 AMD EPYC 9D25、公開 Q4_K_M モデル + q4 テキスト）。本フォーク列はテスト用 VPS（2 スレッド、`-t 2`）で、本フォークの既定 **Anima Turbo v1.1 Q8_0 DiT + Qwen3-0.6B q6_K テキスト**、`--cfg-scale 1`、euler/beta、4 ステップ、seed 42、`--mmap` + pageout で測定しました。フォークの時間はプロセス開始から PNG 保存までの wall 時間で、注記がなければ 1 回測定、ホスト負荷で変動します。ハードウェアと既定モデルが異なるため、列をまたぐ絶対時間より各列内の行の比較を見てください。

| 設定 | upstream v1.2 (Muse) | upstream v1.1 (Muse) | 本フォーク (テスト用 VPS, Q8+q6) |
|---|---:|---:|---:|
| 512×512、4 ステップ | 1 分 16 秒（空き RAM 少: 1 分 32 秒） | 1 分 31 秒 | **17.4〜21.9 秒**（2 回、更新） |
| 832×1216、二段階生成（t2i） | 2 分 09 秒〜2 分 19 秒 | 2 分 58 秒〜3 分 15 秒（混雑時: 5 分 10 秒） | **26.6 秒**（更新） |
| 832×1216、二段階生成（キャラクター LoRA） | 3 分 05 秒 | 3 分 20 秒 | 未測定 |
| 832×1216、二段階生成（SnapRef、キャッシュヒット） | 3 分 11 秒（初回: 3 分 45 秒） | 3 分 47 秒 | **32.8 秒** |
| 512×512、キャラクター LoRA | 未測定 | 2 分 38 秒（混雑時） | 未測定 |
| 512×512、SnapRef、初回 / 次の画像 | 未測定 | 3 分 15 秒〜3 分 28 秒 / 2 分 38 秒（混雑時） | **29.3 秒 / 20.1 秒** |

**832×1216 fast モード vs 通常モード（4 ステップ）**

| 条件（832×1216） | upstream 通常 (Muse) | upstream fast (Muse) | upstream 変化 | 本フォーク通常 | 本フォーク fast | フォーク変化 |
|---|---:|---:|---:|---:|---:|---:|
| t2i | 127.6 秒 | 77.7 秒 | -39% | **26.6 秒** | **18.2 秒** | **-32%** |
| t2i、全身（小さい顔を 1 つ描き直し） | 114.5 秒 | 92.1 秒 | -20% | 28.6 秒 | 19.7 秒 | -31% |
| キャラクター LoRA | 126.6 秒 | 79.6 秒 | -37% | 未測定 | 未測定 | - |
| SnapRef | 154.7 秒 | 95.8 秒 | -38% | 32.8 秒 | 26.1 秒 | -20% |

SnapRef は `snapref_v3.safetensors` と参照画像 `docs/images/snapref_reference.png` を使用し、キャッシュヒットは保存済み解析結果を再利用します。フォーク値は 2027-01-02 時点の fast-block ビルドで更新しました：512×512 行は 2 回（範囲表示）、ほかは各 1 回で、ホスト負荷により変動します。テスト素材にキャラクター LoRA ファイルがないため、キャラクター LoRA は未測定です。upstream v1.2/v1.1 および v1.5 の数値は下の upstream README から転記しました。

テスト用の公式スタイル LoRA（`anima-greg-rutkowski-style`）で LoRA 対応を検証しました。diffusion テンソル 896/896 が forward モードで適用されます。テスト VPS では 512×512 4 ステップのスタイル LoRA が fast-block AMX 経路で動作し（更新測定: wall 約 18.7 秒、sample 17.8 秒；以前の 1 ペア測定: sample 約 19.9 秒 vs generic fallback 約 34.4 秒、ホスト負荷変動あり）、反復実行と AVX twin 強制で **MSE 0**（同一 fast-block 条件で bit-identical）を確認しました。`--fast` 832×1216 4 ステップ + スタイル LoRA も正常完了しました（更新測定: wall 約 27.0 秒、sample 19.7 秒、Steppe upscaler と顔検出が動作、confidence 1.000）。上の表のキャラクター LoRA 行はキャラクター LoRA 資産がないため未測定のままです。スタイル LoRA の出力は LoRA なしの出力と意図的に異なります。
`--fast` のベンチマーク値はすべて 4 ステップ・`qwen3-q6_K` text encoder の性能測定プロトコルによるもので、品質の基準例ではありません。低ステップの fast 出力は手・髪・線画に局所的なアーティファクトが出ることがあります。品質確認には本番用 BF16 text encoder（`qwen_3_06b_base.safetensors`）で 8 ステップ以上、または normal two-stage を使ってください: [4 ステップ BF16 例](docs/images/fast_bf16_4step_example.png)、[8 ステップ BF16 例](docs/images/fast_bf16_8step_example.png)（同じプロンプト・seed）。

**含まれるもの**

- `webui/`: テキストエンコーダのドロップダウン、自動優先順位 `q6_K → BF16 → q4`、q8 prefetch など
- `patches/independent/stable-diffusion-att32.patch`, `patches/independent/ggml-att32.patch`: `sepiablue-ai/stable-diffusion.cpp` の `anima-lowmem` ブランチ（base `8ce5f18e5bd9`）と `leejet/ggml`（`5db9ef6`）向け参照パッチ。適用・ビルド手順は `patches/independent/README.md`
- `docs/independent-amx-q8.md`: 測定結果、精度実験、注意事項

**範囲と注意**

- モデルとバイナリは含みません。モデルと upstream のライセンスはそのままです。
- 参照パッチは `anima-lowmem` ベース `8ce5f18` 向けに開発しましたが、upstream v1.5（`anima-lowmem-8` / `9aeabbd`、ggml `5db9ef6`、本パッチの後に upstream `avx_vnni_ggml.patch` を適用）にもきれいに適用できます。そのマージビルドをテストしました：通常の 512x512 出力は att32 と bit-identical、`--fast`（832x1216、小さい顔の描き直しを含む）は CLI と本フォーク WebUI の両方で動作しました。`--no-mmap` では pageout が自動的に無効になります。`/proc/self/maps` ガードが file-backed マッピングだけを pageout するため、`--no-mmap` では peak RSS は約 4GB、sampling は約 4.3 秒のまま（swap による遅延なし）で、出力は bit-identical です。既定の mmap モードでは pageout が有効に働きます（peak RSS 約 2.7GB、オフで 4GB）。`SD_WQ_PAGEOUT=0` で明示的に無効にできます。
- 以下の upstream `install.sh` と v1.6 ドキュメントは、通常の upstream リリースをインストールする正式な手順です。

**Intel SMT と AMX を活用する理由**

テスト用 VPS は物理コア 2 × SMT2 = 論理 CPU 4 を提供します。`-t 2` 生成器はワーカー 2 スレッドだけを使うため、兄弟の論理 CPU はほぼ余っています。インテルの AMX 対応 CPU では AMX TMUL は AVX-512 FMA 経路とは別の実行ユニットです。マイクロベンチで一方の兄弟の AVX-512 ループが約 100% を保つ間、もう一方の兄弟の AMX-INT8 は約 96% を同時に維持しました。このフォークの目的は、同じ AVX-512 ユニットにスレッドを増やすのではなく、余った SMT 容量で AMX-INT8 タイルを動かし（決定論のため bit-identical な AVX-512 VNNI twin 経路と併用）、速度を得ることです。

**upstream エンジンとの実測速度**

同じテスト用 VPS（2 スレッド、512x512、seed 77、Q8_0 DiT + q6_K テキスト）、upstream 元の `sd-cli` vs 本フォークの `att32` `sd-cli`。順次・交互実行で、ホスト負荷により変動します。

| ステップ | upstream 元 (sample / wall) | 本フォーク att32 (sample / wall) | 倍率 (sample / wall) |
|---|---:|---:|---:|
| 1 | 26.18–27.76 秒 / 28.17–29.56 秒 | **4.68–4.87 秒 / 5.44–5.77 秒** | **約 5.6× / 約 5.1×** |
| 4 | 100.40 秒 / 102.11 秒 | **12.90 秒 / 13.71 秒** | **約 7.8× / 約 7.4×** |

upstream 元はこの作業開始時の未修正エンジンです。高速化は fast-block int8/AMX 経路、Q8 fast matmul、attention/VAE fusion、pageout によるものです。比較は両側とも同じ Q8+q6 モデルで行いました。

**RAM 使用量と pageout 最適化**

元の anima-cpu の既定は Anima Q4 + Qwen3 q4 ですが、本フォークの既定は画質の忠実度のため **Anima Q8_0 + Qwen3 q6_K** を使います。この変更で DiT の重みと fast-block int8 キャッシュが大きくなり RAM 使用量が増えます。`att32` はキャッシュ構築後に不要になった元の mmap 重みページを解放し、CLI peak RSS **3677 → 2665MB**、WebUI q6_K `sd-server` RSS **4486 → 3733MB** に減らしました。出力は bit-identical で速度損失は観測されていません。この最適化後も Q8+q6 既定は元の upstream Q4+q4 基準（元のエンジン peak RSS 約 1.43GB）より多く使います。これは高精度な既定値のコストで、リークではありません。

---

**バージョン: v1.6**（[変更履歴](#変更履歴)。モデルの Anima Turbo v1.1 とは別の番号）

GPUなしのCPU環境（Muse VMなど、空きメモリ約1.1GB）で Anima のイラストを生成するための手順とスクリプトです。

非公式のプロジェクトで、Anima の開発元（CircleStone Labs）、stable-diffusion.cpp、SnapRef とは関係ありません。

## 何ができるか

- stable-diffusion.cpp（sd-cli）+ 最小構成モデルで、CPUのみでAnimaのイラストを生成
- Muse VM での実測（今の Q4 モデル、AMD EPYC 9D25 / `zen4`）。Muse は共有CPUのため、混み具合や空きメモリで2倍近く変わる:

  | 設定 | v1.2（空いているとき） | v1.1 参考値 |
  |---|---|---|
  | 512×512・4ステップ | 1分16秒（空きメモリ少: 1分32秒） | 1分31秒 |
  | 832×1216・二段階生成（t2i） | 2分09秒〜2分19秒 | 2分58秒〜3分15秒（混雑時 5分10秒） |
  | 832×1216・二段階生成（キャラLoRAあり） | 3分05秒 | 3分20秒 |
  | 832×1216・二段階生成（SnapRef、キャッシュあり） | 3分11秒（初回 3分45秒） | 3分47秒 |
  | 512×512・キャラLoRAあり | 未計測 | 2分38秒（混雑時） |
  | 512×512・参照画像あり（SnapRef）、初回 / 2枚目 | 未計測 | 3分15秒〜3分28秒 / 2分38秒（混雑時） |

  v1.2 の値は `anima-lowmem-6`（2026-12-27、EPYC 9D25）で計測。同一ホスト比較の詳細は下の比較画像と [docs/benchmarks.md](docs/benchmarks.md)（英語）。
  v1.3 は絵が同じまま、さらに短い。測った条件が違うので、この表には入れず、[v1.2 と v1.3 の比較](#v12-と-v13-の比較8321216-二段階生成muse-実測2026-12-29)に載せた。
  - 832×1216 などの大きい画像は、半分のサイズで描いてから拡大して仕上げる二段階生成で、時間が約4割になる（Muse の実測で 1段階約7分 → v1.1 で 2分58秒〜3分15秒 → v1.2 で 2分09秒〜2分19秒）。v1.2 では `--vae-tiling` も不要になった。同じシードでも1段階とは構図が変わる
  - キャラLoRAを使うと以前（Q3）は約1.3倍かかった。WSL2（512×512）では上乗せがほぼなくなり、Muse の 832×1216 二段階生成では v1.1 の 200.4秒 → v1.2 で 184.7秒（-8%）になった
- sd-scripts形式・ComfyUI形式のキャラLoRAを sd.cpp 形式に変換して適用可能（`tools/convert_lora.py`、手順は SKILL.md）
- **LoRAなしで、参照画像1枚からキャラを再現**（[SnapRef](https://github.com/ArcAnima/SnapRef) v3 を sd.cpp に移植。`-r 画像 --snapref snapref_v3.safetensors`）。同じ参照画像の2枚目からは、保存した解析結果を使うので短くなる（Muse 実測：v1.2 832×1216 二段階で 3分45秒 → 3分11秒、v1.1 512×512 混雑時で 3分15秒 → 2分38秒）
- **絵を1画素も変えずに速く描く高速エンジン**（AVX-512 VNNI のある CPU 用。832×1216 の実測で、Muse は 23〜27%、Ryzen AI Max+ 395 は約50%の短縮。v1.3 から配布版の sd-cli に入っていて、設定はいらない。[下の説明](#高速エンジンavx-512)）
- **大きい絵を速く描く高速モード**（`--fast`。Muse の 832×1216 で 37〜39% 短い。v1.5 から。[下の説明](#高速モード--fastv15-から)）
- **大きい絵の線をきれいにする高画質モード**（時間は通常の約2倍。v1.6 から。[下の説明](#高画質モードv16-から)）
- **ブラウザで描いて、見て、探せる WebUI**（パソコン向け。`webui.sh` で起動し、追加のインストールは不要。[下の説明](#webui)）

## 高速モード（`--fast`、v1.5 から）

832×1216 などの大きい絵を、通常の二段階生成より速く描く。半分の大きさで描き、[Steppe](https://huggingface.co/TensorForger/Steppe-Wan2.1)（20M、1ステップ）で2倍に拡大する。全身の絵のように顔が小さいときは、顔を自動で見つけて描き直す（大きいほうから2つまで）。

```sh
bin-lowmem/sd-cli （いつもの指定） -W 832 -H 1216 --fast -o outputs/fast.png
```

Muse の実測（2026-12-31、AMD EPYC 9D25、4ステップ、`-t 2`、seed 42、各1回）:

| 条件（832×1216） | 通常（二段階） | 高速 | 短縮 |
|---|---:|---:|---:|
| t2i | 127.6秒 | **77.7秒** | -39% |
| t2i・全身（小さい顔を1つ描き直し） | 114.5秒 | **92.1秒** | -20% |
| キャラLoRA | 126.6秒 | **79.6秒** | -37% |
| SnapRef | 154.7秒 | **95.8秒** | -38% |

- **通常モードとは別の絵になる。** 仕上げの描き込みがないぶん、細部は通常モードのほうが出やすい。通常モードの絵は、これまでと変わらない。
- 小さい顔の描き直しは、Muse で1つにつき約16秒かかる。`--no-face-fix` で切れる。
- `-W` と `-H` には、仕上がりの大きさをそのまま指定する。`--hires` とは一緒に使えない。
- 98万画素より小さい絵では、自動で通常モードになる。どちらで描いたかは、最後の行の `832x1216 fast` か `normal` で分かる。
- 目の色をプロンプトに書かないと、茶色になりやすい。
- 専有メモリの増え方は、Muse の実測で最大 46 MB。

## 高画質モード（v1.6 から）

832×1216 の絵の線を、通常の二段階生成よりきれいにする。時間は通常の約2倍かかる。半分の大きさで4ステップ描き、高速モードと同じ Steppe で2倍に拡大してから、仕上げを4ステップ描く（通常の仕上げは1ステップ）。

エージェントには「高画質で描いて」と頼む。自分で実行するときは、モデルのあるフォルダ（`~/anima`）で次のように指定する。

```sh
bin-lowmem/sd-cli （いつもの指定） -W 416 -H 608 --steps 4 \
  --hires --hires-width 832 --hires-height 1216 \
  --hires-upscaler steppe-wan21 --hires-upscalers-dir . \
  --hires-sigmas 0.8,0.6,0.4,0.2,0.0 -o outputs/hq.png
```

Muse の実測（AMD EPYC 9D25、`-t 2`、各1回。※ のほかは 2027-01-02）:

| 条件（832×1216） | 通常（二段階） | 高画質 | 時間 |
|---|---:|---:|---:|
| t2i・1人、上半身 | 110.3秒 | 250.7秒 | 2.27倍 |
| t2i・3人、全身 | 137.0秒 | 267.7秒 | 1.95倍 |
| キャラLoRA | 126.6秒 ※ | 276.6秒 | 2.18倍 |
| SnapRef（新しい参照画像） | 140.6秒 ※ | 305.6秒 | 2.17倍 |

※ 通常の時間は別の日に測った。キャラLoRA は 2026-12-31 の v1.5、SnapRef は 2027-01-01 の v1.5.1 公開前のビルド。どちらも高画質と同じプロンプトとシードで、CPU も同じ種類。

左が通常、右が高画質。左右で同じ場所を拡大したもので、差が見えやすい場所を選んでいる。通常側の版は、画像の下に書いてある（書いていないものは v1.5.1）。

<img src="docs/images/muse_v16_high_quality_1_detective.jpg" width="720" alt="通常と高画質の比較（探偵）">

<img src="docs/images/muse_v16_high_quality_2_character_lora.jpg" width="720" alt="通常と高画質の比較（キャラLoRA）">

<img src="docs/images/muse_v16_high_quality_3_snapref.jpg" width="720" alt="通常と高画質の比較（SnapRef）">

<img src="docs/images/muse_v16_high_quality_4_three_girls.jpg" width="720" alt="通常と高画質の比較（3人）">

- 構図は通常モードとほぼ同じだが、色や小物など、絵の中身も少し変わる。
- 手や腕の崩れがなくなるわけではない。
- 専有メモリの最大は、Muse の実測で通常より 28〜33 MB 多い。
- 最後の行の表示は、通常モードと同じ `832x1216 normal`。
- WebUI からは、まだ使えない。

## v1.2 と v1.3 の比較（832×1216 二段階生成、Muse 実測、2026-12-29）

<img src="docs/images/muse_v12_vs_v13_832x1216.jpg" width="560" alt="v1.2 と v1.3 の比較（832×1216 の絵の上半身）">

画像は、832×1216 の縦長の絵から上半身だけを切り出し、縮小して並べたもの。

同じ Muse VM（AMD EPYC 9D25、`libggml-cpu-zen4.so`、公開版 Q4_K_M、4ステップ＋仕上げ1ステップ、`--cfg-scale 1`、euler/beta、`-t 2`、seed 42）で、公開版の sd-cli どうしを比べた実測。

| 条件（832×1216 二段階） | v1.2（`anima-lowmem-6`） | v1.3（`anima-lowmem-7`） | 短縮 |
|---|---:|---:|---:|
| t2i（2回の平均） | 134.4秒 | **103.7秒** | **-23%** |
| キャラLoRA | 147.4秒 | **108.3秒** | **-27%** |
| SnapRef（新しい参照画像） | 176.1秒 | **130.5秒** | **-26%** |

- 3条件とも、v1.2 と v1.3 の絵は全画素一致（sd-cli が出力した元の PNG どうしで比較）。
- キャラLoRA と SnapRef は各1回の値。Muse は共有CPUなので、時間は毎回変わる。

## v1.1 と v1.2 の比較（832×1216 二段階生成、Muse 実測、2026-12-27）

<img src="docs/images/muse_v11_vs_v12_832x1216.jpg" width="560" alt="v1.1 vs v1.2 832x1216比較">

同一ホストの Muse VM（AMD EPYC 9D25、`libggml-cpu-zen4.so`、公開版 Q4_K_M、4ステップ＋仕上げ1ステップ、`--cfg-scale 1`、euler/beta、`-t 2`）で、各版の標準設定（v1.1 は `--vae-tiling` あり、v1.2 は `--vae-tiling` なし）を比較した実測です。

| 条件（832×1216 二段階） | v1.1（`anima-lowmem-5`） | v1.2（`anima-lowmem-6`） | 短縮 |
|---|---:|---:|---:|
| t2i（seed 42） | 177.5秒 | **139.1秒** | **-22%** |
| キャラLoRA（seed 45） | 200.4秒 | **184.7秒** | **-8%** |
| SnapRef（seed 42、キャッシュあり） | 227.4秒 | **190.5秒** | **-16%** |

- VAEデコードはいずれも約24秒 → 約14秒に短縮し、`--vae-tiling` なしで専有メモリを 2316 MiB → 477 MiB まで削減しています。
- 3条件とも構図はほぼ一致し、破綻はありません（`trim_text.patch` と AVX-512 BF16 Flash Attention の丸め差により細部がわずかに変わります）。
- v1.1 で `--vae-tiling` 付きで作成した SnapRef キャッシュは、v1.2 で `--vae-tiling` を外すと初回のみ再作成されます（2枚目以降は新しいキャッシュが再利用され、出力はバイト単位で一致します）。

## Q3 から Q4 への変更（WSL2 実測、2026-12-22）

**この節の Q4 の数値は、自作の Q4（1316MB）で測ったもの。** install.sh が取得するのは公開版の Q4_K_M（1384MB）で、圧縮のしかたが違い、この表の項目は未計測（Muse での時間は上の表）。

| | 以前（Q3） | 今（Q4＋低メモリ版 sd-cli） |
|---|---|---|
| 圧縮前のモデルとの近さ（PSNR、6プロンプト平均） | 12.3 dB | 16.7 dB |
| 最大メモリ | 1876 MiB | 約 1140 MiB（描画中。画像への変換中は約 250 MiB） |
| サンプリング（メモリ上限 1000 MB / 800 MB） | 83.7秒 / 84.7秒 | 86.6秒 / 84.4秒 |

- モデルは約290MB大きいが（公開版は約360MB）、1回で済む計算の重みを先に手放し、空きメモリに入らない分だけをディスクから流し読みするので、描画のメモリと時間はほぼ変わらない。
- 最後に画像へ変換する処理は、捨てるフレームの計算を省いて約3割短くなった（WSL2で 7.8秒 → 5.4秒）。出力画像は変わらない。
- 腕や手の破綻は残る。圧縮前のモデルでも出る。
- 画像の画素は sd-cli が出力したまま。PNG に埋め込まれる生成情報だけを削除している。

## 作例（以前の Q3、Muse 実測、2026-12-13）

<img src="docs/images/muse_512x512_4step.png" width="384" alt="作例">

- 512×512・4ステップ・`--cfg-scale 1`・euler・`-t 2` で 149.9秒（サンプリング 122.6秒、デコード 24.4秒）。Muse の CPU が混んでいる時間帯の値。
- 同じ条件でキャラLoRA を使うと 198.1秒（サンプリング 168.0秒、デコード 24.6秒）で、約1.3倍かかった。
- 画像の画素は sd-cli が出力したまま（リサイズや補正などの加工なし）。PNG に埋め込まれる生成情報（プロンプトなど）だけを削除している。

## 参照画像からキャラを再現（SnapRef、以前の Q3、WSL2 実測、2026-12-17）

<img src="docs/images/snapref_reference.png" width="256" alt="参照画像"> <img src="docs/images/wsl_snapref_512x512_4step.png" width="256" alt="SnapRefあり"> <img src="docs/images/wsl_nosnapref_512x512_4step.png" width="256" alt="SnapRefなし">

左から、参照画像・SnapRefあり・SnapRefなし（同じプロンプトとシード）。プロンプトには髪・目・服を書かず、シーンだけ（`1girl, solo, upper body, sitting at a cafe table, holding a coffee cup, ...`）。

- 512×512・4ステップ・`--cfg-scale 1`・euler・`-t 2`（Intel Core i3-12100F、WSL2）で、SnapRefなし78.7秒 → あり115.6秒（参照画像の処理23.9秒を含む）。
- 参照画像は sd-cli が約512×512（0.25メガピクセル、縦横比維持、拡大はしない）に縮小して使う。
- 実装は ComfyUI の公式 SnapRef ノードと同じ結果になることを確認済み（同じモデル・シードで、ComfyUI と sd.cpp の差は SnapRef なしのときと同程度、PSNR 35.1 dB）。詳細は [docs/benchmarks.md](docs/benchmarks.md)。
- 生成画像の画素は sd-cli が出力したまま。PNG に埋め込まれる生成情報だけを削除している。

## インストール

Linux x86_64 用。`curl` と `sha256sum`、zip 展開用に `unzip` か `python3` が必要。配布版の sd-cli は glibc 2.38 以降（Ubuntu 24.04、Debian 13 など）で動き、Ubuntu 22.04 や Debian 12 では起動しない。

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- `~/anima/` に sd-cli（`bin-lowmem/`）とモデルを置く（保存先は環境変数 `ANIMA_HOME` で変更可）。合計約2.1GB。以前の `bin/`・`bin-snapref/`・`anima-q3.gguf` には触らない。
- リポジトリの `assets/` にファイルがあれば、ダウンロードせずにそれを使う（SHA256 は同じように照合する）。
- 全ファイルの SHA256 を照合する。何度実行してもよく、揃っているものは取り直さず、途中で切れたダウンロードは続きから取る。
- sd-cli は `libgomp.so.1` を使う。無い環境では install.sh が止まるので、`sudo apt install libgomp1` などで入れる。
- 参照画像からキャラを描く（SnapRef）ときは `bash ~/anima-cpu/install.sh --snapref` を一度実行する。SnapRef v3 のアダプタ（764MB）を追加で取得する。`--snapref` を付けなければ何も追加されず、これまでと同じ。

### 更新のしかた（v1.2 など、以前の版から）

`git pull` してから、`install.sh` をもう一度実行する。

```sh
git -C ~/anima-cpu pull
bash ~/anima-cpu/install.sh
```

- 新しくなったものだけを取り直す。v1.2 から v1.3 では sd-cli（約36MB）だけで、モデル・LoRA・描いた絵はそのまま残る。v1.4 から v1.5 では、sd-cli（約39MB）と、高速モード用の拡大モデル（39MB）だけ。v1.5 から v1.5.1 では、sd-cli（約39MB）だけ。v1.5.1 から v1.6 では、取り直すものはない。
- エージェントのスキルとして使う場合は、描く前に毎回この2つを実行する手順になっているので、自動で更新される。

### install.sh がすること

実行する前に中身を確認できるよう、動作をまとめておきます。

- **ダウンロード先（6か所）:** sd.cpp の fork のリリース（sd-cli の zip）、Hugging Face の4リポジトリ（Q4 モデル、テキストエンコーダ、VAE、高速モード用の拡大モデル）、GitHub の madebyollin/taehv（軽量VAE）。`--snapref` のときは Hugging Face の SnapRef v3 も。詳細は下の「構成」の表。
- **確認:** どのファイルも、置く前に install.sh に書かれた SHA256 と照合し、一致しなければ置かない。
- **書き込み先:** `~/anima/`（`ANIMA_HOME` で変更可）だけ。sudo は使わない。
- **実行するもの:** 展開した sd-cli を `--version` で1回起動して、動くことを確かめる。

## 生成のしかた

インストール後、手順は [skills/anima-cpu/SKILL.md](skills/anima-cpu/SKILL.md) にまとめてある（コマンド例、LoRA の変換）。Claude などのエージェントのスキルとしても使える形式。

## 高速エンジン（AVX-512）

[robustonian さん](https://github.com/robustonian)作（[PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2)）。v1.3 から配布版の sd-cli に入っていて、対応する CPU では自動で使われる。

AVX-512 VNNI のある CPU（AMD Zen 4 / Zen 5、Intel Ice Lake や Cascade Lake 以降のサーバー用など）で、描画と画像への変換を速くする。描く絵は v1.2 と **1画素も変わらない**。対応していない CPU では元の計算のまま動き、絵も同じ。どれだけ速くなるかは、CPU と混み具合で変わる。

2026-12-29 の実測（v1.3 と同じパッチを当てた、公開前のビルドで計測）。公開した v1.3 の Muse での値は、[v1.2 と v1.3 の比較](#v12-と-v13-の比較8321216-二段階生成muse-実測2026-12-29)にある:

| 条件 | v1.2 | 高速エンジン | 短縮 |
|---|---:|---:|---:|
| Muse、832×1216・t2i | 154.5秒 | **116.8秒** | -24% |
| Muse、832×1216・キャラLoRA | 151.5秒 | **128.7秒** | -15% |
| Muse、832×1216・SnapRef | 218.7秒 | **167.1秒** | -24% |
| Ryzen、512×512・4ステップ | 5.09秒 | **2.52秒** | -50% |
| Ryzen、832×1216・二段階生成 | 11.14秒 | **5.52秒** | -50% |
| Ryzen、512×512・キャラLoRA | 7.47秒 | **3.24秒** | -57% |
| Ryzen、832×1216・二段階生成・キャラLoRA | 13.86秒 | **6.74秒** | -51% |
| Ryzen、512×512・SnapRef（2枚目から） | 6.97秒 | **3.10秒** | -56% |

Muse は共有CPUなので、時間は毎回変わる。Ryzen は AI Max+ 395（16コア、電力 54 W の設定）で、`sd-cli` の起動から保存まで、2つを交互に3回ずつ、毎回8秒休ませた中央値。

Ryzen での専有メモリの最大は、512×512 で 219 → 172 MB、832×1216 で 518 → 495 MB、SnapRef の2枚目からで 725 → 194 MB。新しい参照画像を読むときは 830 → 894 MB と少し増える。AVX-512 BF16 のない CPU（Ice Lake、Cascade Lake など）では短縮が小さくなり、この Ryzen の上の仮想マシンでは約3割だった。

- **切るとき:** `SD_FAST_BLOCK=0`・`SD_FAST_CONV=0`・`SD_FAST_MATMUL=0` で、それぞれを元の計算に戻せる（絵は同じ）。
- **確かめたこと:** 大きさ・ステップ数・CFG・LoRA・下絵・SnapRef などを変えた55通りで、すべての画素が一致。GCC 11〜15 と、仮想マシンで切り替えた4種類の CPU（Zen 4、Cooper Lake、Ice Lake、Cascade Lake）でも一致。Muse でも同じ絵になった。AVX-512 のない Core i3-12100F でも、公開版の Q4_K_M で v1.2 と全画素一致。AMX のある Xeon（Sapphire Rapids）でも一致。ここに挙げたもののほかの実機では、まだ試していない。仕組みと計測の詳細は [docs/benchmarks.md](docs/benchmarks.md#the-fast-engine-2026-12-29)（英語）。

## WebUI

<img src="docs/images/webui.jpg" width="720" alt="WebUI の画面">

```sh
bash ~/anima-cpu/webui.sh
```

ブラウザで `http://127.0.0.1:7860/` が開く。Python の標準ライブラリだけで動くので、`install.sh` のあとに入れるものはない。パソコンで使うためのもので、Muse の VM では、起動することだけを確かめた。

- 日本語で打つと英語のタグが出る入力欄、途中経過の表示、待ち列、LoRA・参照画像・下絵・部分修正・高精細化・比較表
- 描いた絵の検索・絞り込み・比較（`sd-cli` や ComfyUI で描いた絵も）。1万枚でも検索は数ミリ秒
- CPU・メモリ・温度の表示（見ている間だけ測る）
- 使わない間はモデルを手放し、メモリを空ける
- 起動したパソコンからしか開けない。`--lan` を付けたときだけ、同じネットワークの PC やスマホからも、起動時に表示される鍵付きの URL で開ける

使い方と実測は [docs/webui.md](docs/webui.md)。

## Muse で使うときの注意

- **インストール中と生成中は、Muse のチャットの返事が遅くなる。** Muse の VM は共有CPU（実効1.5コア相当）で、エージェント自身も同じ VM の CPU とメモリを使うため。インストールは数分、生成は1枚あたり約1分半〜3分半（混んでいるときや設定・ホストCPUによってはさらにかかる）なので、その間はチャットの応答が重くなることを見込んでおく。
- 生成は1枚ずつ、フォアグラウンドで行う（2つ同時に動かすとメモリ不足で強制終了される）。

## 構成（モデルは同梱しない）

モデル本体はこのリポジトリに入れない。install.sh が次の配布元から取得する（Anima と Qwen3 は第三者による GGUF 量子化版）。

| 保存名 | 中身 | 配布元 |
|---|---|---|
| `anima-q4.gguf` | Anima Turbo v1.1 の Q4_K_M（約1.4GB） | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S（約366MB、テキストエンコーダ） | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae（243MB） | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1（22MB、軽量VAE。フルVAE 179秒 → 初期27秒、v1.2 では512×512で約4秒・832×1216で約14秒） | madebyollin/taehv（GitHub） |
| `snapref_v3.safetensors` | SnapRef v3 アダプタ（764MB、`--snapref` のときだけ） | 0ppxnhximxr/snapref-v3 |
| `steppe-wan21.safetensors` | Steppe Wan2.1 20M（39MB、高速モードと高画質モード用の拡大モデル） | TensorForger/Steppe-Wan2.1 |
| `bin-lowmem/` | stable-diffusion.cpp `master-1239-786ac39` に SnapRef、低メモリ化、高速エンジンを加えた Linux x86_64 CPU版（下記） | sepiablue-ai/stable-diffusion.cpp（fork） |

### bin-lowmem/ の sd-cli について

SnapRef を移植した [sepiablue-ai/stable-diffusion.cpp](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-snapref)（ブランチ `anima-snapref`、c449be7）に、[patches/anima_lowmem.patch](patches/anima_lowmem.patch)（低メモリ化）と [patches/tae_skip_frames.patch](patches/tae_skip_frames.patch)（画像への変換の無駄を省く）、[patches/modulate_simd.patch](patches/modulate_simd.patch) と [patches/ggml_attention.patch](patches/ggml_attention.patch)（計算の無駄を省く。後者は `ggml` フォルダで当てる）、[patches/snapref_cache.patch](patches/snapref_cache.patch)（SnapRef の解析結果を保存して使い回す）、[patches/tae_bands.patch](patches/tae_bands.patch)（画像への変換を横長の帯に分けて行い、メモリを減らす）、[patches/trim_text.patch](patches/trim_text.patch)（文章の空き枠の計算を省く）、[patches/ggml_cpu_opt.patch](patches/ggml_cpu_opt.patch)（`im2col` の行単位並列化と連続アクセス化、`quantize_row_q8_K` の AVX-512/AVX2 SIMD 化、AVX-512 BF16 対応 CPU での Flash Attention BF16 化と SoftMax 最適化。`ggml` フォルダで `ggml_attention.patch` の後に当てる）をこの順に当て、公式の Linux リリースと同じ CMake 設定に `GGML_LLAMAFILE=ON` を加えてビルドしたもの（LoRA の計算とデコードが速くなる。小数の丸め順が変わるので、以前のビルドと画像がごくわずかに違う）。`trim_text.patch` や AVX-512 BF16 Flash Attention は計算の丸めがごくわずかに変わり、4ステップの生成では同じシードでも細部が v1.1 と変わる（画質の低下は見られない）。`SD_ANIMA_LOWMEM=0` で低メモリ化を切り、`SD_ANIMA_RAM_MB=N` で重みに使うメモリを指定できる（既定は空きメモリ − 300MB）。`SD_ANIMA_TRIM_TEXT=0` で空き枠の省略を、`SD_TAE_BAND_MB=0` で帯に分ける処理を、`SD_FA_BF16=0` で AVX-512 BF16 Flash Attention をそれぞれ切れる。SnapRef を使うときの最大メモリは、参照画像ごとの1枚目が 2034 MiB、2枚目から 1389 MiB（512×512、WSL2）。

v1.3 では、さらに高速エンジンの [patches/fast_engine.patch](patches/fast_engine.patch) と [patches/fast_ggml.patch](patches/fast_ggml.patch)（`ggml` フォルダで、ほかの2つの後に当てる）を加えた。行列の掛け算、自己注意・クロス注意・フィードフォワード（LoRA と SnapRef を含む）、畳み込みを、それぞれまとめて1つの計算として行い、途中の値をメモリに書き出さない。足し算と丸めの順序は元の計算をそのまま写しているので、結果は変わらない。sd.cpp 側のパッチを当てたソースは、fork のブランチ [anima-lowmem](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem) にある。

v1.5 では、高速モードと顔の描き直し、AVX-VNNI のある CPU 用の [patches/avx_vnni_ggml.patch](patches/avx_vnni_ggml.patch)（`ggml` フォルダで、`fast_ggml.patch` の後に当てる）を加えた。sd.cpp 側のソースは、fork のブランチ [anima-lowmem-8](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-8) にある。

v1.5.1 では、空きメモリが少ないときの動きを変えた（[変更履歴](#v1512027-01-01)）。sd.cpp 側のソースは、fork のブランチ [anima-lowmem-9](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-9) にある。`ggml` に当てるパッチは v1.5 と同じ。新しい参照画像を読むときの省メモリは、`SD_SNAPREF_DIRECT_CAPTURE=0` で切れる。

v1.6 の sd-cli は、v1.5.1 と同じ（`anima-lowmem-9`）。高画質モードは、いまある機能の組み合わせで描く。

## ライセンス

このリポジトリのファイル（スクリプトとドキュメント）は [MIT License](LICENSE)。適用されるのはこのリポジトリ内のファイルだけで、install.sh がダウンロードするモデルと stable-diffusion.cpp には、それぞれの配布元のライセンスが適用される。

`bin-lowmem/` の sd-cli は stable-diffusion.cpp（MIT License）の fork で、SnapRef のコード（Apache-2.0）を移植した部分を含む。ライセンス表記は fork と zip に同梱。SnapRef v3 のアダプタは Anima と同じ CircleStone Labs Non-Commercial License。高速モードで使う Steppe と、zip に入っている顔検出のモデル（[light-anime-face-detector](https://github.com/cheese-roll/light-anime-face-detector) を変換したもの）は MIT License。

`anima-q4.gguf` は Anima Turbo v1.1 を第三者が量子化した改変版で、公式の製品ではない。

Animaは CircleStone Labs Non-Commercial License。モデルと派生物（LoRA含む）は非商用目的のみ。`tools/convert_lora.py` で変換したLoRAも元のLoRAの派生物なので、同じく非商用のみ。生成画像（Outputs）自体は商用利用可とされている。詳細は公式モデルカードとLICENSEを確認すること。

## 状態

- **Muse の VM（2026-12-27、v1.2、公開版の Q4_K_M）:** 新規導入（`install.sh --snapref`）、512×512（1分16秒、専有メモリ最大 205 MiB）、832×1216 二段階生成（t2i 2分09秒〜2分19秒・専有メモリ最大 477 MiB、キャラLoRA 3分05秒、SnapRef キャッシュあり 3分11秒）を AMD EPYC 9D25（`zen4`）で確認済み。Intel Xeon Platinum 8321HC（`cooperlake`）ホストでも二段階生成・キャラLoRA・SnapRef の完走を確認済み。
- **Muse の VM（2026-12-29、v1.3、AMD EPYC 9D25 / `zen4`）:** 832×1216 二段階生成の t2i・キャラLoRA・SnapRef（新しい参照画像）で、v1.2 と全画素一致、時間は 23〜27% 短縮を確認済み。
- **Muse の VM（2026-12-31、v1.5 の公開前のビルド）:** 832×1216 の t2i・キャラLoRA・SnapRef を、通常モードと高速モードで確認済み。通常モードの絵は v1.4 と全画素一致。
- **Muse の VM（2027-01-01、v1.5.1 の公開前のビルド、AMD EPYC 9D25）:** 832×1216 の通常・高速・SnapRef（新しい参照画像）を、v1.5 と同じ条件で10組描いて比べた。9組は全画素一致。変換を2回に分けた1組は、色の差が最大 1/255。
- **WSL2（Ubuntu 24.04、v1.2）:** 512×512、832×1216 二段階生成、キャラLoRA、SnapRef、オフライン導入を Anima base の Q4 で確認済み。
- **WSL2（Ubuntu 24.04、Core i3-12100F、AVX-512 なし、v1.3）:** 空のフォルダへの新規導入と、v1.2 からの更新、公開版の Q4_K_M で v1.2 と全画素一致（512×512、832×1216 二段階生成、キャラLoRA、SnapRef）を確認済み。
- **WSL2（Ubuntu 24.04、Core i3-12100F、WebUI、2026-12-30）:** Windows のブラウザから開いて描き、`sd-cli` と全画素一致（512×512、832×1216 二段階生成、キャラLoRA、SnapRef）を確認済み。
- **AMD Ryzen AI Max+ 395（Ubuntu 24.04、2026-12-29）:** 高速エンジンと、v1.3 での WebUI を robustonian さんが確認済み。

## 変更履歴

### v1.6（2027-01-02）

- 832×1216 の絵の線をきれいにする高画質モードを追加。時間は通常の約2倍（Muse の実測で 110 → 251秒、137 → 268秒。各1回）。エージェントに「高画質で描いて」と頼むと使える（[くわしく](#高画質モードv16-から)）
- sd-cli とモデルは v1.5.1 のまま。通常モードと高速モードの絵は変わらない

### v1.5.1（2027-01-01）

空きメモリが少ないときに、最後まで描けることが増えた。絵の描き方は v1.5 と同じ。

- 空きメモリが足りないときは、絵に変換する計算を自動で上下2回に分ける。832×1216 の高速モードで、専有メモリの最大が 509 → 329 MB（Muse、各1回）。分けた絵は、色がごくわずかに変わることがある（確かめた範囲で最大 3/255。小さい顔を描き直した絵では、顔のまわりの差がもっと大きくなることがある）。[koxn-dev さん](https://github.com/koxn-dev)の調査と提案から（[Issue #8](https://github.com/sepiablue-ai/anima-cpu/issues/8)）
- SnapRef で、新しい参照画像を使う1枚目のメモリを減らした。専有メモリの最大が 884 → 573 MB（Muse、832×1216、各1回）。絵は変わらない。[aldier-g さん](https://github.com/aldier-g)の貢献（[PR #6](https://github.com/sepiablue-ai/anima-cpu/pull/6)）
- 計算の準備で、実際には使わない分まで数えて「メモリ不足」で止まることがあったのを、警告だけにして続けるようにした
- 空きがとても少ないと、まだ途中で止まることがある。とくに、高速モードで小さい顔を描き直すときと、SnapRef で参照画像を読み込むとき。止まったら、少し時間をおいてから、もう一度描く。PCで使っている場合は、ほかの重い処理を閉じると空きが増える

### v1.5（2026-12-31）

- 大きい絵を速く描く高速モードを追加（`--fast`、WebUI では「高速」）。Muse の 832×1216 の実測で、通常より 37〜39% 短い。小さい顔を1つ描き直した絵では 20%（[くわしく](#高速モード--fastv15-から)）
- AVX-512 がなく AVX-VNNI のある CPU（Intel の第12世代 Core など）で、絵を1画素も変えずに速く描く。Core i3-12100F の 832×1216 で 90.3 → 59.0 秒
- `--mmap` を付けなくても、少ないメモリで動く（切るときは `--no-mmap`）
- 保存のログに、絵の大きさと、通常と高速のどちらで描いたかを表示
- 通常モードの絵は v1.4 と同じ

### v1.4（2026-12-30）

WebUI は、[robustonian さん](https://github.com/robustonian)の貢献（[PR #3](https://github.com/sepiablue-ai/anima-cpu/pull/3)）。

- ブラウザで描いて、見て、探せる WebUI を追加（`webui.sh`、[docs/webui.md](docs/webui.md)）。使わなければ、これまでと同じように動く
- sd-cli とモデルは v1.3 と同じ
- WebUI と説明書が簡体字中国語に対応（[zhuanqianfish さん](https://github.com/zhuanqianfish)、[PR #4](https://github.com/sepiablue-ai/anima-cpu/pull/4)）

### v1.3（2026-12-29）

高速エンジンと LoRA 変換の改良は、[robustonian さん](https://github.com/robustonian)の貢献（[PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2)）。

- 配布版の sd-cli に高速エンジンを追加。AVX-512 VNNI のある CPU で、絵を1画素も変えずに速く描く（832×1216 の実測で、Muse は 23〜27%、Ryzen AI Max+ 395 は約50%の短縮）
- `tools/convert_lora.py` が ComfyUI 形式の LoRA にも対応。`--auto` を付けると、必要なときだけ変換し、2回目からは変換済みのファイルを自動で見つけて使う。変換のメモリを削減（132 MB の LoRA で 142 → 17 MB）
- 更新は `git pull` して `install.sh` を実行するだけ。新しい sd-cli（`anima-lowmem-7`、約36MB）だけを取り直し、モデルはそのまま使う。`tools/build_fast.sh` で作った `~/anima/bin-fast/` は、もう使わないので消してよい

### v1.2（2026-12-27）

- 画像への変換に使うメモリを削減（Muse 実測で、512×512 の専有メモリは 624 → 205 MiB、832×1216 は 2316 → 477 MiB）。画像は変わらない。832×1216 でも分割の指定（`--vae-tiling`）がいらなくなった
- `im2col` の並列化・連続アクセス化により、画像への変換（デコード）を高速化（Muse 実測で 512×512 が 6.54 → 3.76 秒、832×1216 が `--vae-tiling` あり約24秒／なし38.69秒 → 約14秒）
- テキストの空き枠省略、`quantize_row_q8_K` の AVX-512/AVX2 SIMD 化、AVX-512 BF16 対応 CPU での Flash Attention 高速化により、描画を短縮（Muse 同一ホスト比較 832×1216 二段階：t2i 177.5 → 139.1 秒 [-22%]、キャラLoRA 200.4 → 184.7 秒 [-8%]、SnapRef 227.4 → 190.5 秒 [-16%]；512×512 91.3 → 75.7 秒）。丸めの違いで、同じシードでも画像の細部が v1.1 と変わる（`SD_FA_BF16=0` で BF16 のみ無効化可）
- `--vae-tiling` を外した場合、既存の SnapRef キャッシュは初回のみ再作成される（2枚目以降は新しいキャッシュを再利用）

### v1.1（2026-12-23）

- モデルを Q3 から Q4 に変更
- 空きメモリに合わせて動く低メモリ版の sd-cli に変更
- 描画、デコード、LoRA の計算を高速化
- 832×1216 などの大きい画像を短い時間で描く二段階生成の手順を追加
- SnapRef で、参照画像の解析結果を保存して使い回す（最後に使った5件を残す）

### v1.0（2026-12-17）

- Q3 モデルでの生成、キャラLoRA の変換と適用、SnapRef（LoRAなしで参照画像のキャラを描く）
