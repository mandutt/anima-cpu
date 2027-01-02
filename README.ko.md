# anima-cpu

[English](README.md) | **한국어** | [日本語](README.ja.md) | [简体中文](README.zh.md)

## 이 포크의 독자 작업

이 저장소는 [sepiablue-ai/anima-cpu](https://github.com/sepiablue-ai/anima-cpu) upstream **v1.6**을 기반으로 한 개인 포크입니다. 아래에는 upstream 문서가 그대로 이어지며, WebUI에는 소규모 포크 변경이, 엔진 작업은 참고용 패치와 문서로 정리되어 있습니다.

**목적**

- **서버용 Intel Xeon CPU** 환경(**AVX/AVX-512와 AMX** 지원, 주로 VPS 사양)에서 Anima Turbo v1.1을 결정론적으로 가속해 실용적으로 실행합니다.
- fast-block 엔진에 AMX-INT8 DiT 경로, AMX와 bit-identical한 AVX-512 twin 커널, attention/VAE fusion, Q8_0 GGUF 지원을 추가하고, 진짜 BF16 DiT + BF16 텍스트 기준과 비교합니다.
- 속도와 품질을 잃지 않고 램을 줄입니다. `att32`는 fast-block int8 캐시를 만든 뒤 더 이상 쓰지 않는 원본 mmap 가중치 페이지를 `madvise(MADV_PAGEOUT)`로 방출합니다. 512x512 1step CLI에서 peak RSS가 **3677 → 2665MB**로 줄고 출력은 bit-identical이었으며, WebUI q6_K RSS는 **4486 → 3733MB**로 줄었습니다.
- WebUI에서 텍스트 인코더를 선택할 수 있게 하고(Settings → Engine → Text encoder), Qwen3-0.6B 양자화들을 평가합니다. 기본값은 q6_K이며, 최고 품질을 원하면 BF16을 선택할 수 있습니다(1step 다중 프롬프트 평균 **+1.65dB**, 램 **+675MB**, 테스트상 속도 페널티 없음).

**Intel SMT와 AMX를 활용하는 이유**

테스트 VPS는 물리 코어 2개 × SMT2 = 논리 CPU 4개를 제공합니다. `-t 2` 생성기는 워커 스레드 2개만 쓰므로 형제 논리 CPU가 대부분 남습니다. 인텔 AMX 지원 CPU에서 AMX TMUL은 AVX-512 FMA 경로와 별개의 실행 유닛입니다. 마이크로벤치에서 한 형제의 AVX-512 루프가 약 100%를 유지하는 동안 다른 형제의 AMX-INT8은 약 96%를 동시에 유지했습니다. 이 포크의 목표는 같은 AVX-512 유닛에 스레드를 더 얹는 대신, 남아 있던 SMT 용량에서 AMX-INT8 타일을 돌려(결정론적 결과를 위해 bit-identical AVX-512 VNNI twin 경로와 함께) 속도를 얻는 것입니다.

**원본 엔진 대비 실측 속도**

같은 테스트 VPS(스레드 2개, 512×512, seed 77, Q8_0 DiT + q6_K 텍스트), upstream 원본 `sd-cli` vs 이 포크의 `att32` `sd-cli`. 순차·교차 실행이며 호스트 부하에 따라 시간이 변합니다.

| 스텝 | upstream 원본 (sample / wall) | 이 포크 att32 (sample / wall) | 배율 (sample / wall) |
|---|---:|---:|---:|
| 1 | 26.18–27.76초 / 28.17–29.56초 | **4.68–4.87초 / 5.44–5.77초** | **약 5.6× / 약 5.1×** |
| 4 | 100.40초 / 102.11초 | **12.90초 / 13.71초** | **약 7.8× / 약 7.4×** |

upstream 원본은 이 작업을 시작할 때 들어 있던 수정 전 엔진입니다. 포크의 속도 향상은 fast-block int8/AMX 경로, Q8 fast matmul, attention/VAE fusion, pageout에서 나옵니다. 엔진 비교는 양쪽 모두 같은 Q8+q6 모델로 측정했습니다.

**램 소모와 페이지아웃 최적화**

원래 anima-cpu의 기본 세팅은 Anima Q4 + Qwen3 q4이지만, 이 포크의 기본 세팅은 더 나은 이미지 충실도를 위해 **Anima Q8_0 + Qwen3 q6_K**를 사용합니다. 이 변경으로 더 큰 DiT 가중치와 fast-block int8 캐시 때문에 램 소모가 늘어납니다. 이를 상쇄하기 위해 `att32`는 캐시를 만든 뒤 더 이상 쓰지 않는 원본 mmap 가중치 페이지를 방출합니다: CLI peak RSS **3677 → 2665MB**, WebUI q6_K `sd-server` RSS **4486 → 3733MB**로 줄었고 출력은 bit-identical이며 속도 손실은 관측되지 않았습니다. 이 최적화 후에도 Q8+q6 기본 세팅은 원래 upstream Q4+q4 기준선(원본 엔진 peak RSS 약 1.43GB)보다 램을 더 많이 씁니다. 이는 더 높은 정밀도 기본값의 비용이며 메모리 누수가 아닙니다.

**upstream 참고 측정치와 이 포크 성능 비교**

upstream 열은 upstream README의 측정값입니다(Muse VM, 공유 AMD EPYC 9D25, 공개 Q4_K_M 모델 + q4 텍스트). 이 포크 열은 테스트 VPS(2스레드, `-t 2`)에서 이 포크의 기본 **Anima Turbo v1.1 Q8_0 DiT + Qwen3-0.6B q6_K 텍스트**로 측정했습니다: `--cfg-scale 1`, euler/beta, 4스텝, seed 42, `--mmap` + pageout. 포크 시간은 프로세스 시작부터 PNG 저장까지의 총 wall 시간이며, 별도 표기가 없으면 1회 측정이고 호스트 부하에 따라 변합니다. 하드웨어와 기본 모델이 다르므로 열 간 절대 시간보다 각 열 안에서 행을 비교하십시오.

| 설정 | Upstream v1.2 (Muse) | Upstream v1.1 (Muse) | 이 포크 (테스트 VPS, Q8+q6) |
|---|---:|---:|---:|
| 512×512, 4스텝 | 1분 16초 (빈 RAM 적음: 1분 32초) | 1분 31초 | **17.4–21.9초** (2회, 갱신) |
| 832×1216, 2단계 생성(t2i) | 2분 09초〜2분 19초 | 2분 58초〜3분 15초 (혼잡: 5분 10초) | **26.6초** (갱신) |
| 832×1216, 2단계 생성(캐릭터 LoRA) | 3분 05초 | 3분 20초 | 미측정 |
| 832×1216, 2단계 생성(SnapRef, 캐시 히트) | 3분 11초 (최초: 3분 45초) | 3분 47초 | **32.8초** |
| 512×512, 캐릭터 LoRA | 미측정 | 2분 38초 (혼잡) | 미측정 |
| 512×512, SnapRef, 최초 / 다음 그림 | 미측정 | 3분 15초〜3분 28초 / 2분 38초 (혼잡) | **29.3초 / 20.1초** |

**832×1216 fast 모드 vs 일반 모드 (4스텝)**

| 조건(832×1216) | Upstream 일반 (Muse) | Upstream fast (Muse) | Upstream 변화 | 이 포크 일반 | 이 포크 fast | 포크 변화 |
|---|---:|---:|---:|---:|---:|---:|
| t2i | 127.6초 | 77.7초 | -39% | **26.6초** | **18.2초** | **-32%** |
| t2i, 전신(작은 얼굴 1개 다시 그리기) | 114.5초 | 92.1초 | -20% | 28.6초 | 19.7초 | -31% |
| 캐릭터 LoRA | 126.6초 | 79.6초 | -37% | 미측정 | 미측정 | - |
| SnapRef | 154.7초 | 95.8초 | -38% | 32.8초 | 26.1초 | -20% |

SnapRef는 `snapref_v3.safetensors`와 참조 이미지 `docs/images/snapref_reference.png`를 사용했으며, 캐시 히트는 저장된 분석 결과를 재사용합니다. 포크 수치는 2027-01-02 현재 fast-block 빌드로 갱신했습니다: 512×512 행은 2회(범위 표기), 나머지는 각 1회이며 호스트 부하에 따라 변합니다. 테스트 자산에 캐릭터 LoRA 파일이 없어 캐릭터 LoRA는 측정하지 못했습니다. Upstream v1.2/v1.1 및 v1.5 수치는 아래 upstream README에서 옮겼습니다.

테스트용 공식 스타일 LoRA(`anima-greg-rutkowski-style`)로 LoRA 지원을 검증했습니다: diffusion 텐서 896/896개가 forward 모드로 적용됩니다. 테스트 VPS에서 512×512 4스텝 스타일 LoRA는 fast-block AMX 경로로 동작했고(갱신 측정: wall 약 18.7초, sample 17.8초; 이전 한 쌍 측정: sample 약 19.9초 vs generic fallback 약 34.4초, 호스트 부하 변동 있음), 반복 실행과 AVX twin 강제에서 **MSE 0**(동일 fast-block 조건 bit-identical)을 확인했습니다. `--fast` 832×1216 4스텝 + 스타일 LoRA도 정상 완료됐습니다(갱신 측정: wall 약 27.0초, sample 19.7초, Steppe 업스케일러·얼굴 검출 실행, confidence 1.000). 위 표의 캐릭터 LoRA 행은 캐릭터 LoRA 자산이 없어 여전히 미측정이며, 스타일 LoRA 출력은 LoRA 없는 출력과 의도적으로 다릅니다.
위 `--fast` 벤치마크 수치는 모두 4스텝·`qwen3-q6_K` text encoder를 쓰는 성능 측정 프로토콜이며 품질 기준 예시가 아닙니다. 저스텝 fast 출력은 손·머리카락·선화에 국소 아티팩트가 보일 수 있습니다. 품질 확인은 운영용 BF16 text encoder(`qwen_3_06b_base.safetensors`)와 8스텝 이상 또는 normal two-stage를 사용하세요: [4스텝 BF16 예시](docs/images/fast_bf16_4step_example.png), [8스텝 BF16 예시](docs/images/fast_bf16_8step_example.png) (동일 프롬프트·seed).

**포함 내용**

- `webui/`: 텍스트 인코더 드롭다운, 자동 우선순위 `q6_K → BF16 → q4`, q8 prefetch 및 관련 WebUI 변경
- `patches/independent/stable-diffusion-att32.patch`, `patches/independent/ggml-att32.patch`: `sepiablue-ai/stable-diffusion.cpp` `anima-lowmem` 브랜치(base `8ce5f18e5bd9`)와 `leejet/ggml`(`5db9ef6`) 기준 참고 패치. 적용/빌드 방법은 `patches/independent/README.md`
- `docs/independent-amx-q8.md`: 측정 결과, 정밀도 실험, 주의사항

**범위와 주의사항**

- 모델과 바이너리는 포함하지 않습니다. 모델 및 upstream 라이선스는 그대로입니다.
- 참고 패치는 `anima-lowmem` base `8ce5f18` 기준으로 개발했지만 upstream v1.5(`anima-lowmem-8` / `9aeabbd`, ggml `5db9ef6`, 우리 패치 뒤에 upstream `avx_vnni_ggml.patch` 적용)에도 깨끗하게 적용됩니다. 이 병합 빌드를 테스트했습니다: 일반 512×512 출력은 att32와 bit-identical이었고, `--fast`(832×1216, 작은 얼굴 다시 그리기 포함)는 CLI와 포크 WebUI 모두에서 정상 동작했습니다. `--no-mmap`에서는 pageout이 자동으로 비활성화됩니다. `/proc/self/maps` 가드가 file-backed 매핑만 pageout하므로, `--no-mmap`에서는 peak RSS가 약 4GB, sampling이 약 4.3초로 유지되고(swap으로 인한 느려짐 없음) 출력은 bit-identical입니다. 기본 mmap 모드에서는 pageout이 계속 동작합니다(peak RSS 약 2.7GB vs 끄면 4GB). `SD_WQ_PAGEOUT=0`으로 명시적으로 끌 수 있습니다.
- 아래의 upstream `install.sh`와 v1.6 문서는 일반 upstream 릴리스를 설치하는 정식 절차입니다.

---

**버전: v1.6** ([변경 내역](#변경-내역); 모델 Anima Turbo v1.1의 버전 번호와는 별개)

GPU가 없는 CPU 환경(Muse VM 등, 빈 메모리 약 1.1GB)에서 Anima 일러스트를 생성하기 위한 절차와 스크립트입니다.

비공식 프로젝트이며, Anima 개발사(CircleStone Labs), stable-diffusion.cpp, SnapRef와 관련이 없습니다.

## 할 수 있는 일

- stable-diffusion.cpp(sd-cli)와 최소 구성 모델로 CPU만으로 Anima 일러스트를 생성
- Muse VM에서 실측(현재의 Q4 모델, AMD EPYC 9D25 / `zen4`). Muse는 CPU를 공유하므로 혼잡도와 빈 메모리에 따라 시간이 거의 2배까지 변합니다:

  | 설정 | v1.2 (CPU 한가할 때) | v1.1 참고값 |
  |---|---|---|
  | 512×512, 4스텝 | 1분 16초 (빈 메모리 적음: 1분 32초) | 1분 31초 |
  | 832×1216, 2단계 생성(t2i) | 2분 09초〜2분 19초 | 2분 58초〜3분 15초 (혼잡 시 5분 10초) |
  | 832×1216, 2단계 생성(캐릭터 LoRA) | 3분 05초 | 3분 20초 |
  | 832×1216, 2단계 생성(SnapRef, 캐시 히트) | 3분 11초 (최초 3분 45초) | 3분 47초 |
  | 512×512, 캐릭터 LoRA | 미측정 | 2분 38초 (혼잡 시) |
  | 512×512, 참조 이미지 있음(SnapRef), 최초 / 2번째 | 미측정 | 3분 15초〜3분 28초 / 2분 38초 (혼잡 시) |

  v1.2 수치는 `anima-lowmem-6`(2026-12-27, EPYC 9D25)에서 측정했습니다. 동일 호스트 비교와 상세 내용은 아래 및 [docs/benchmarks.md](docs/benchmarks.md)를 참조하십시오.
  v1.3은 그림이 같으면서 더 짧습니다. 측정 조건이 달라 이 표에는 넣지 않았고, [v1.2 vs v1.3](#v12-vs-v13-2단계-8321216-muse-실측-2026-12-29)에 실었습니다.
  - 832×1216 같은 큰 그림은 절반 크기로 그린 뒤 확대해 마무리하는 2단계 생성으로 시간이 약 40% 줄어듭니다(Muse 실측: 1단계 약 7분 → v1.1 2분 58초〜3분 15초 → v1.2 2분 09초〜2분 19초). v1.2에서는 `--vae-tiling`도 필요 없어졌습니다. 같은 시드라도 1단계와 구도가 달라집니다.
  - 캐릭터 LoRA는 예전(Q3)에는 약 1.3배 걸렸습니다. WSL2(512×512)에서는 추가 시간이 거의 없고, Muse 832×1216 2단계에서는 v1.1 200.4초 → v1.2 184.7초(-8%)가 됐습니다.
- sd-scripts 형식·ComfyUI 형식 캐릭터 LoRA를 sd.cpp 형식으로 변환해 적용 (`tools/convert_lora.py`, 절차는 SKILL.md)
- **LoRA 없이 참조 이미지 1장에서 캐릭터 재현** ([SnapRef](https://github.com/ArcAnima/SnapRef) v3를 sd.cpp에 이식; `-r 이미지 --snapref snapref_v3.safetensors`). 같은 참조 이미지의 2번째 그림부터는 저장한 분석 결과를 재사용해 더 빨라집니다(Muse 실측: v1.2 832×1216 2단계에서 3분 45초 → 3분 11초; v1.1 512×512 혼잡 시 3분 15초 → 2분 38초)
- **그림을 1픽셀도 바꾸지 않고 더 빠르게 그리는 고속 엔진** (AVX-512 VNNI가 있는 CPU용; 832×1216 실측에서 Muse 23〜27%, Ryzen AI Max+ 395 약 50% 단축; v1.3부터 배포판 sd-cli에 포함되며 설정 불필요, 아래 참조)
- **큰 그림을 빠르게 그리는 고속 모드** (`--fast`; Muse 832×1216에서 37〜39% 단축; v1.5부터, 아래 참조)
- **큰 그림의 선을 깔끔하게 만드는 고화질 모드** (보통의 약 2배 시간; v1.6부터, 아래 참조)
- **브라우저에서 그리고 보고 검색하는 WebUI** (PC용; `webui.sh`로 시작하며 추가 설치 불필요, 아래 참조)

## 고속 모드 (`--fast`, v1.5부터)

832×1216 같은 큰 그림을 보통의 2단계 생성보다 빠르게 그립니다. 절반 너비·높이로 그린 뒤 [Steppe](https://huggingface.co/TensorForger/Steppe-Wan2.1)(20M, 1스텝)로 2배 확대합니다. 전신 그림처럼 얼굴이 작을 때는 얼굴을 자동으로 찾아 큰 것부터 최대 2개까지 다시 그립니다.

```sh
bin-lowmem/sd-cli (평소 지정) -W 832 -H 1216 --fast -o outputs/fast.png
```

Muse 실측(2026-12-31, AMD EPYC 9D25, 4스텝, `-t 2`, seed 42, 각 1회):

| 조건(832×1216) | 보통(2단계) | 고속 | 단축 |
|---|---:|---:|---:|
| t2i | 127.6초 | **77.7초** | -39% |
| t2i·전신(작은 얼굴 1개 다시 그리기) | 114.5초 | **92.1초** | -20% |
| 캐릭터 LoRA | 126.6초 | **79.6초** | -37% |
| SnapRef | 154.7초 | **95.8초** | -38% |

- **보통 모드와는 다른 그림이 됩니다.** 마무리 디테일 작업이 빠져 일반 모드가 세부가 더 잘 나오는 경우가 많습니다. 보통 모드 그림은 이전과 같습니다.
- 작은 얼굴 다시 그리기는 Muse에서 1개당 약 16초 걸립니다. `--no-face-fix`로 끌 수 있습니다.
- `-W`와 `-H`에는 최종 완성 크기를 그대로 지정합니다. `--hires`와 함께 쓸 수 없습니다.
- 98만 화소 미만에서는 자동으로 보통 모드가 됩니다. 마지막 줄의 `832x1216 fast` 또는 `normal`로 어느 모드로 그렸는지 알 수 있습니다.
- 눈 색을 프롬프트에 쓰지 않으면 갈색이 되기 쉽습니다.
- 전용 메모리 증가는 Muse 실측 최대 46MB입니다.

## 고화질 모드 (v1.6부터)

832×1216 그림의 선을 보통 2단계 생성보다 깔끔하게 그립니다. 시간은 보통의 약 2배입니다. 절반 너비·높이로 4스텝 그리고, 고속 모드처럼 [Steppe](https://huggingface.co/TensorForger/Steppe-Wan2.1)로 2배 확대한 뒤, 마무리를 4스텝 그립니다(보통 모드는 마무리 1스텝).

에이전트에게는 "고화질로 그려줘"라고 요청하면 됩니다. 직접 실행할 때는 모델이 있는 폴더(`~/anima`)에서 다음과 같이 지정합니다.

```sh
bin-lowmem/sd-cli (평소 지정) -W 416 -H 608 --steps 4 \
  --hires --hires-width 832 --hires-height 1216 \
  --hires-upscaler steppe-wan21 --hires-upscalers-dir . \
  --hires-sigmas 0.8,0.6,0.4,0.2,0.0 -o outputs/hq.png
```

Muse 실측(AMD EPYC 9D25, `-t 2`, 각 1회; 2027-01-02, \* 표시 제외):

| 832×1216 | 보통(2단계) | 고화질 | 시간 |
|---|---:|---:|---:|
| t2i, 1인 상반신 | 110.3초 | 250.7초 | 2.27× |
| t2i, 3인 전신 | 137.0초 | 267.7초 | 1.95× |
| 캐릭터 LoRA | 126.6초 \* | 276.6초 | 2.18× |
| SnapRef(새 참조 이미지) | 140.6초 \* | 305.6초 | 2.17× |

\* 보통 모드 시간은 다른 날 측정했습니다: 캐릭터 LoRA는 2026-12-31 v1.5, SnapRef는 2027-01-01 v1.5.1 공개 전 빌드. 프롬프트, seed, CPU 종류는 고화질과 동일합니다.

왼쪽이 보통, 오른쪽이 고화질입니다. 양쪽 모두 같은 부위를 확대했으며 차이가 잘 보이는 곳을 골랐습니다. 보통 쪽에 사용한 버전은 각 그림 아래에 적혀 있습니다(표시가 없으면 v1.5.1).

<img src="docs/images/muse_v16_high_quality_1_detective.jpg" width="720" alt="보통과 고화질 비교(탐정)">

<img src="docs/images/muse_v16_high_quality_2_character_lora.jpg" width="720" alt="보통과 고화질 비교(캐릭터 LoRA)">

<img src="docs/images/muse_v16_high_quality_3_snapref.jpg" width="720" alt="보통과 고화질 비교(SnapRef)">

<img src="docs/images/muse_v16_high_quality_4_three_girls.jpg" width="720" alt="보통과 고화질 비교(3인)">

- 구도는 보통 모드와 거의 같지만 색·작은 사물 등 내용은 조금 달라집니다.
- 손·팔이 깨지는 문제는 여전히 생길 수 있습니다.
- Muse에서 전용 메모리 최대값은 보통 모드보다 28〜33MB 높습니다.
- 마지막 줄의 표시는 보통 모드와 같이 `832x1216 normal`입니다.
- 아직 WebUI에서는 사용할 수 없습니다.

## v1.2 vs v1.3 (2단계 832×1216, Muse 실측, 2026-12-29)

<img src="docs/images/muse_v12_vs_v13_832x1216.jpg" width="560" alt="v1.2 vs v1.3 비교(832x1216 이미지 상단)">

832×1216 세로 이미지에서 상반신만 잘라 축소해 나란히 놓은 이미지입니다.

같은 Muse VM(AMD EPYC 9D25, `libggml-cpu-zen4.so`, 공개판 Q4_K_M, 4스텝+마무리 1스텝, `--cfg-scale 1`, euler/beta, `-t 2`, seed 42)에서 각 버전 공개판 sd-cli끼리 비교한 실측입니다.

| 조건(832×1216 2단계) | v1.2 (`anima-lowmem-6`) | v1.3 (`anima-lowmem-7`) | 단축 |
|---|---:|---:|---:|
| t2i(2회 평균) | 134.4초 | **103.7초** | **-23%** |
| 캐릭터 LoRA | 147.4초 | **108.3초** | **-27%** |
| SnapRef(새 참조 이미지) | 176.1초 | **130.5초** | **-26%** |

- 세 조건 모두 v1.2와 v1.3 그림은 모든 픽셀이 일치합니다(sd-cli가 출력한 원본 PNG끼리 비교).
- 캐릭터 LoRA와 SnapRef는 각 1회 측정값입니다. Muse CPU는 공유라 시간은 매번 달라집니다.

## v1.1 vs v1.2 (2단계 832×1216, Muse 실측, 2026-12-27)

<img src="docs/images/muse_v11_vs_v12_832x1216.jpg" width="560" alt="v1.1 vs v1.2 832x1216 비교">

같은 Muse VM 호스트(AMD EPYC 9D25, `libggml-cpu-zen4.so`, 공개판 Q4_K_M, 4스텝+마무리 1스텝, `--cfg-scale 1`, euler/beta, `-t 2`)에서 각 버전 표준 설정(v1.1은 `--vae-tiling` 있음, v1.2는 없음)으로 비교한 실측입니다.

| 조건(832×1216 2단계) | v1.1 (`anima-lowmem-5`) | v1.2 (`anima-lowmem-6`) | 단축 |
|---|---:|---:|---:|
| t2i(seed 42) | 177.5초 | **139.1초** | **-22%** |
| 캐릭터 LoRA(seed 45) | 200.4초 | **184.7초** | **-8%** |
| SnapRef(seed 42, 캐시 히트) | 227.4초 | **190.5초** | **-16%** |

- VAE 디코딩은 세 조건 모두 약 24초 → 약 14초로 줄었고, `--vae-tiling` 없이 전용 메모리를 2316 MiB → 477 MiB로 줄였습니다.
- 세 조건 모두 구도는 거의 일치하고 파탄은 없습니다(`trim_text.patch`와 AVX-512 BF16 Flash Attention의 반올림 차이로 세부가 약간 변합니다).
- v1.1에서 `--vae-tiling`으로 만든 SnapRef 캐시는 v1.2에서 `--vae-tiling`을 빼면 최초 1회만 다시 만들어집니다(2번째부터 새 캐시를 재사용하며 출력은 바이트 단위로 일치).

## Q3에서 Q4로의 변경 (WSL2 실측, 2026-12-22)

**이 절의 Q4 수치는 자체 제작 Q4(1316MB)로 측정한 것입니다.** install.sh가 받는 것은 공개판 Q4_K_M(1384MB)이며 압축 방식이 달라 이 표의 항목은 미측정입니다(Muse 시간은 위 표 참조).

| | 이전(Q3) | 현재(Q4 + 저메모리 sd-cli) |
|---|---|---|
| 압축 전 모델과의 근접도(PSNR, 6개 프롬프트 평균) | 12.3 dB | 16.7 dB |
| 최대 메모리 | 1876 MiB | 약 1140 MiB(샘플링 중; 이미지 변환 중 약 250 MiB) |
| 샘플링(메모리 상한 1000 MB / 800 MB) | 83.7초 / 84.7초 | 86.6초 / 84.4초 |

- 모델은 약 290MB 커졌지만(공개판은 약 360MB), 한 번만 쓰는 계산의 가중치를 먼저 놓아주고 빈 메모리에 들어가지 않는 부분만 디스크에서 흘려 읽으므로 샘플링 메모리와 시간은 거의 변하지 않습니다.
- 마지막 이미지 변환은 버려질 프레임 계산을 생략해 약 30% 빨라졌습니다(WSL2에서 7.8초 → 5.4초). 출력 이미지는 변하지 않습니다.
- 팔·손 파탄은 남아 있습니다. 압축 전 모델에서도 나타납니다.
- 이미지 픽셀은 sd-cli가 출력한 그대로이며, PNG에 포함된 생성 정보만 제거했습니다.

## 작례(이전 Q3, Muse 실측, 2026-12-13)

<img src="docs/images/muse_512x512_4step.png" width="384" alt="예시">

- 512×512, 4스텝, `--cfg-scale 1`, euler, `-t 2`: 149.9초(샘플링 122.6초, 디코딩 24.4초), Muse CPU가 혼잡한 시간대의 값입니다.
- 같은 조건에서 캐릭터 LoRA 사용 시 198.1초(샘플링 168.0초, 디코딩 24.6초)로 약 1.3배 걸렸습니다.
- 이미지 픽셀은 sd-cli 출력 그대로이며(리사이즈·보정 없음), PNG에 sd-cli가 넣는 생성 정보(프롬프트 등)만 제거했습니다.

## 참조 이미지에서 캐릭터 재현(SnapRef, 이전 Q3, WSL2 실측, 2026-12-17)

<img src="docs/images/snapref_reference.png" width="256" alt="참조 이미지"> <img src="docs/images/wsl_snapref_512x512_4step.png" width="256" alt="SnapRef 사용"> <img src="docs/images/wsl_nosnapref_512x512_4step.png" width="256" alt="SnapRef 미사용">

왼쪽부터 참조 이미지, SnapRef 사용, SnapRef 미사용(같은 프롬프트·시드). 프롬프트에는 머리·눈·옷을 쓰지 않고 장면만 썼습니다(`1girl, solo, upper body, sitting at a cafe table, holding a coffee cup, ...`).

- 512×512, 4스텝, `--cfg-scale 1`, euler, `-t 2`(Intel Core i3-12100F, WSL2): SnapRef 없이 78.7초, 사용 시 115.6초(참조 처리 23.9초 포함).
- sd-cli는 참조 이미지를 약 512×512(0.25 메가픽셀, 종횡비 유지, 확대 안 함)로 축소해 사용합니다.
- 구현은 ComfyUI 공식 SnapRef 노드와 같은 결과임을 확인했습니다(같은 모델·시드에서 ComfyUI와 sd.cpp 차이는 SnapRef 없을 때와 비슷한 수준, PSNR 35.1 dB). 자세한 내용은 [docs/benchmarks.md](docs/benchmarks.md).
- 이미지 픽셀은 sd-cli가 출력한 그대로이며, PNG에 포함된 생성 정보만 제거했습니다.

## 설치

Linux x86_64용입니다. `curl`, `sha256sum`, zip 해제용 `unzip` 또는 `python3`이 필요합니다. 배포판 sd-cli는 glibc 2.38 이상(Ubuntu 24.04, Debian 13 등)에서 동작하며 Ubuntu 22.04나 Debian 12에서는 시작하지 않습니다.

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- `~/anima/`에 sd-cli(`bin-lowmem/`)와 모델을 둡니다(저장 위치는 환경변수 `ANIMA_HOME`으로 변경 가능). 합계 약 2.1GB. 이전 `bin/`, `bin-snapref/`, `anima-q3.gguf`는 건드리지 않습니다.
- 저장소 `assets/`에 파일이 있으면 다운로드하지 않고 사용합니다(SHA256 검증은 동일).
- 모든 파일의 SHA256을 검증합니다. 여러 번 실행해도 안전하며, 이미 있는 파일은 다시 받지 않고 중단된 다운로드는 이어서 받습니다.
- sd-cli는 `libgomp.so.1`을 사용합니다. 없는 환경에서는 install.sh가 멈추므로 `sudo apt install libgomp1` 등으로 설치하십시오.
- 참조 이미지에서 캐릭터를 그리는 경우(SnapRef)는 `bash ~/anima-cpu/install.sh --snapref`를 한 번 실행합니다. SnapRef v3 어댑터(764MB)를 추가로 받습니다. `--snapref`를 붙이지 않으면 아무것도 추가되지 않고 이전과 같습니다.

### 업데이트 방법(v1.2 이전 버전에서)

`git pull` 후 `install.sh`를 다시 실행합니다.

```sh
git -C ~/anima-cpu pull
bash ~/anima-cpu/install.sh
```

- 바뀐 것만 다시 받습니다. v1.2에서 v1.3은 sd-cli(약 36MB)만이며 모델·LoRA·그린 그림은 그대로 남습니다. v1.4에서 v1.5는 sd-cli(약 39MB)와 고속 모드용 확대 모델(39MB)만 받습니다. v1.5에서 v1.5.1은 sd-cli(약 39MB)만 받습니다. v1.5.1에서 v1.6은 아무것도 받지 않습니다.
- 에이전트가 스킬로 사용하는 경우, 그릴 때마다 이 두 명령을 실행하는 절차라 자동으로 업데이트됩니다.

### install.sh가 하는 일

실행 전에 내용을 확인할 수 있도록 정리하면:

- **다운로드 대상(6곳):** sd.cpp fork 릴리스(sd-cli zip), Hugging Face 4개 저장소(Q4 모델, 텍스트 인코더, VAE, 고속 모드용 확대 모델), GitHub madebyollin/taehv(경량 VAE). `--snapref` 시 Hugging Face의 SnapRef v3도 추가.
- **검증:** 모든 파일은 놓기 전에 install.sh에 적힌 SHA256과 비교하며 일치하지 않으면 놓지 않습니다.
- **쓰기 대상:** `~/anima/`만(`ANIMA_HOME`으로 변경 가능). sudo를 쓰지 않습니다.
- **실행:** 압축을 푼 sd-cli를 `--version`으로 1회 실행해 동작을 확인합니다.

## 생성 방법

설치 후 절차는 [skills/anima-cpu/SKILL.md](skills/anima-cpu/SKILL.md)에 정리되어 있습니다(명령 예시, LoRA 변환). Claude 등 에이전트용 스킬 형식이기도 합니다.

## 고속 엔진(AVX-512)

[robustonian](https://github.com/robustonian)이 만들었습니다([PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2)). v1.3부터 배포판 sd-cli에 포함되며, 지원 CPU에서는 자동으로 사용됩니다.

AVX-512 VNNI가 있는 CPU(AMD Zen 4 / Zen 5, Intel Ice Lake, Cascade Lake 이후 서버 CPU 등)에서 그리기와 이미지 변환을 빠르게 합니다. 그리는 그림은 v1.2와 **1픽셀도 바뀌지 않습니다**. 지원하지 않는 CPU는 원래 계산을 그대로 쓰며 그림도 같습니다. 얼마나 빨라지는지는 CPU와 혼잡도에 따라 다릅니다.

2026-12-29 실측(v1.3과 같은 패치를 넣은 공개 전 빌드). 공개 v1.3의 Muse 수치는 [v1.2 vs v1.3](#v12-vs-v13-2단계-8321216-muse-실측-2026-12-29) 참조:

| | v1.2 | 고속 엔진 | 단축 |
|---|---:|---:|---:|
| Muse, 832×1216, t2i | 154.5초 | **116.8초** | -24% |
| Muse, 832×1216, 캐릭터 LoRA | 151.5초 | **128.7초** | -15% |
| Muse, 832×1216, SnapRef | 218.7초 | **167.1초** | -24% |
| Ryzen, 512×512, 4스텝 | 5.09초 | **2.52초** | -50% |
| Ryzen, 832×1216, 2단계 생성 | 11.14초 | **5.52초** | -50% |
| Ryzen, 512×512, 캐릭터 LoRA | 7.47초 | **3.24초** | -57% |
| Ryzen, 832×1216, 2단계 생성·캐릭터 LoRA | 13.86초 | **6.74초** | -51% |
| Ryzen, 512×512, SnapRef(2번째부터) | 6.97초 | **3.10초** | -56% |

Muse CPU는 공유라 시간은 매번 달라집니다. Ryzen은 AI Max+ 395(16코어, 54W 설정)이며, `sd-cli` 시작부터 저장까지 두 버전을 번갈아 각 3회, 매번 8초 쉬게 한 뒤의 중앙값입니다.

Ryzen에서 전용 메모리 최대값은 512×512에서 219 → 172MB, 832×1216에서 518 → 495MB, SnapRef 2번째부터 725 → 194MB였습니다. 새 참조 이미지를 읽을 때는 830 → 894MB로 약간 늘어납니다. AVX-512 BF16이 없는 CPU(Ice Lake, Cascade Lake 등)에서는 단축 효과가 작아 이 Ryzen 위 가상머신에서 약 3할이었습니다.

- **끄기:** `SD_FAST_BLOCK=0`, `SD_FAST_CONV=0`, `SD_FAST_MATMUL=0`으로 각각 원래 계산으로 되돌립니다(그림은 동일).
- **확인한 것:** 크기·스텝 수·CFG·LoRA·밑그림·SnapRef 등을 바꾼 55가지 조건에서 모두 모든 픽셀이 일치했고, GCC 11〜15와 가상머신에서 전환한 4종 CPU(Zen 4, Cooper Lake, Ice Lake, Cascade Lake)에서도 일치했습니다. Muse에서도 같은 그림이었으며, AVX-512가 없는 Core i3-12100F(공개판 Q4_K_M)와 AMX가 있는 Xeon(Sapphire Rapids)에서도 일치했습니다. 여기 명시한 것 이외의 실기에서는 아직 시험하지 않았습니다. 구조와 측정 상세는 [docs/benchmarks.md](docs/benchmarks.md#the-fast-engine-2026-12-29)(영어).

## WebUI

<img src="docs/images/webui.jpg" width="720" alt="WebUI">

```sh
bash ~/anima-cpu/webui.sh
```

브라우저에서 `http://127.0.0.1:7860/`이 열립니다. Python 표준 라이브러리만으로 동작하므로 `install.sh` 이후 추가 설치가 없습니다. PC용이며, Muse VM에서는 시작만 확인했습니다.

- 일본어 입력 시 영어 태그 제안이 나오는 입력란, 진행 중 미리보기, 대기열, LoRA·참조 이미지·밑그림·부분 수정·고해상도화·비교표
- 그린 그림 검색·필터·비교(`sd-cli`나 ComfyUI로 그린 그림도 포함). 1만 장에서도 검색은 수 밀리초
- CPU·메모리·온도 표시(보는 동안만 측정)
- 쓰지 않을 때는 모델을 놓아 메모리를 비웁니다
- 실행한 PC에서만 열 수 있습니다. `--lan`을 붙인 경우에만 같은 네트워크의 PC·스마트폰에서 시작 시 표시되는 키가 붙은 URL로 열 수 있습니다

사용법과 실측은 [docs/webui.en.md](docs/webui.en.md)를 참조하십시오.

## Muse에서 사용할 때 주의

- **설치 중과 생성 중에는 Muse 채팅 응답이 느려집니다.** Muse VM은 CPU를 공유(실효 1.5코어 상당)하며 에이전트 자신도 같은 VM의 CPU와 메모리를 씁니다. 설치는 수 분, 생성은 1장당 약 1분 30초〜3분 30초(혼잡하거나 설정·호스트 CPU에 따라 더 길어짐)이므로 그동안 채팅 응답이 무거워질 것을 예상하십시오.
- 생성은 1장씩 포그라운드에서 실행하십시오(2개를 동시에 돌리면 메모리 부족으로 강제 종료됩니다).

## 구성(모델은 동봉하지 않음)

모델 본체는 이 저장소에 넣지 않습니다. install.sh가 아래 배포원에서 받습니다(Anima와 Qwen3는 제3자 GGUF 양자화판).

| 저장 이름 | 내용 | 배포원 |
|---|---|---|
| `anima-q4.gguf` | Anima Turbo v1.1 Q4_K_M(약 1.4GB) | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S(약 366MB, 텍스트 인코더) | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae(243MB) | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1(22MB, 경량 VAE. 풀 VAE 179초 → 초기 27초, v1.2에서 512×512 약 4초·832×1216 약 14초) | madebyollin/taehv(GitHub) |
| `snapref_v3.safetensors` | SnapRef v3 어댑터(764MB, `--snapref` 시에만) | 0ppxnhximxr/snapref-v3 |
| `steppe-wan21.safetensors` | Steppe Wan2.1 20M(39MB, 고속 모드와 고화질 모드용 확대 모델) | TensorForger/Steppe-Wan2.1 |
| `bin-lowmem/` | stable-diffusion.cpp `master-1239-786ac39`에 SnapRef, 저메모리화, 고속 엔진을 더한 Linux x86_64 CPU 빌드(아래) | sepiablue-ai/stable-diffusion.cpp(fork) |

### bin-lowmem/의 sd-cli에 대해

[sepiablue-ai/stable-diffusion.cpp](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-snapref)(`anima-snapref` 브랜치, c449be7)에 SnapRef를 이식한 것에 [patches/anima_lowmem.patch](patches/anima_lowmem.patch)(저메모리), [patches/tae_skip_frames.patch](patches/tae_skip_frames.patch)(디코딩 계산 감소), [patches/modulate_simd.patch](patches/modulate_simd.patch)와 [patches/ggml_attention.patch](patches/ggml_attention.patch)(샘플링 계산 감소; 후자는 `ggml` 안에 적용), [patches/snapref_cache.patch](patches/snapref_cache.patch)(SnapRef가 이미지에서 읽은 결과 저장·재사용), [patches/tae_bands.patch](patches/tae_bands.patch)(행 밴드 단위 디코딩으로 메모리 절감), [patches/trim_text.patch](patches/trim_text.patch)(텍스트 패딩 생략), [patches/ggml_cpu_opt.patch](patches/ggml_cpu_opt.patch)(행 병렬 순차 `im2col`, AVX-512/AVX2 `quantize_row_q8_K`, AVX-512 BF16 flash attention, SoftMax reduction 끌어올리기; `ggml_attention.patch` 뒤에 `ggml` 안에 적용)을 이 순서로 적용하고 upstream Linux 릴리스의 CMake 옵션에 `GGML_LLAMAFILE=ON`(LoRA·디코딩 고속화; 반올림 순서가 달라져 이전 빌드와 그림이 아주 약간 다름)을 더해 빌드했습니다. `trim_text.patch`와 AVX-512 BF16 flash attention은 반올림이 아주 약간 달라져 4스텝에서는 같은 시드라도 세부가 v1.1과 다릅니다(품질 저하는 관측되지 않음). `SD_ANIMA_LOWMEM=0`으로 저메모리화를 끄고, `SD_ANIMA_RAM_MB=N`으로 가중치용 메모리를 지정합니다(기본: 사용 가능 메모리 − 300MB). `SD_ANIMA_TRIM_TEXT=0`은 텍스트 패딩 유지, `SD_TAE_BAND_MB=0`은 밴드 디코딩 끄기, `SD_FA_BF16=0`은 AVX-512 BF16 flash attention 끄기입니다. SnapRef 사용 시 peak 메모리는 512×512 WSL2에서 첫 그림 2034MiB, 이후 1389MiB입니다.

v1.3에서 고속 엔진 패치 2개 [patches/fast_engine.patch](patches/fast_engine.patch)와 [patches/fast_ggml.patch](patches/fast_ggml.patch)(앞의 두 패치 뒤에 `ggml` 안에 적용)가 추가됐습니다. 행렬곱, self-attention, cross-attention, feed-forward(LoRA·SnapRef 포함), convolution을 각각 중간값을 메모리에 쓰지 않고 하나의 연산으로 계산합니다. 덧셈과 반올림 순서는 원래 코드와 같아 결과가 변하지 않습니다. sd.cpp에 패치를 적용한 소스는 fork의 [anima-lowmem](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem) 브랜치입니다.

v1.5에서는 얼굴 다시 그리기가 포함된 고속 모드와 AVX-VNNI CPU용 [patches/avx_vnni_ggml.patch](patches/avx_vnni_ggml.patch)(`fast_ggml.patch` 뒤에 `ggml` 안에 적용)가 추가됐습니다. sd.cpp 소스는 fork의 [anima-lowmem-8](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-8) 브랜치입니다.

v1.5.1은 빈 메모리가 적을 때의 동작을 바꿉니다([변경 내역](#v151-2027-01-01)). sd.cpp 소스는 fork의 [anima-lowmem-9](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-lowmem-9) 브랜치이며 `ggml` 패치는 v1.5와 같습니다. `SD_SNAPREF_DIRECT_CAPTURE=0`으로 새 참조 이미지를 읽을 때의 저메모리화를 끌 수 있습니다.

v1.6의 sd-cli는 v1.5.1과 같습니다(`anima-lowmem-9`). 고화질 모드는 이미 있는 옵션을 조합한 것입니다.

## 라이선스

이 저장소의 파일(스크립트와 문서)은 [MIT License](LICENSE)입니다. 적용 범위는 이 저장소의 파일뿐이며, install.sh가 다운로드하는 모델과 stable-diffusion.cpp는 각 배포원의 라이선스를 따릅니다.

`bin-lowmem/`의 sd-cli는 stable-diffusion.cpp(MIT License)의 fork이며 SnapRef(Apache-2.0)에서 이식한 코드를 포함합니다. 라이선스 표기는 fork와 zip에 동봉되어 있습니다. SnapRef v3 어댑터는 Anima와 같은 CircleStone Labs Non-Commercial License입니다. 고속 모드에 쓰는 Steppe와 zip에 든 얼굴 검출 모델([light-anime-face-detector](https://github.com/cheese-roll/light-anime-face-detector)를 변환한 것)은 MIT License입니다.

`anima-q4.gguf`는 Anima Turbo v1.1을 제3자가 양자화한 개조판이며 공식 제품이 아닙니다.

Anima는 CircleStone Labs Non-Commercial License입니다. 모델과 파생물(LoRA 포함)은 비상업 목적으로만 사용할 수 있습니다. `tools/convert_lora.py`로 변환한 LoRA도 원본 LoRA의 파생물이므로 마찬가지로 비상업 전용입니다. 생성 이미지(Outputs) 자체는 상업적 이용이 가능하다고 되어 있습니다. 자세한 내용은 공식 모델 카드와 LICENSE를 확인하십시오.

## 상태

- **Muse VM(2026-12-27, v1.2, 공개판 Q4_K_M):** 신규 설치(`install.sh --snapref`), 512×512(1분 16초, 전용 메모리 최대 205MiB), 832×1216 2단계 생성(t2i 2분 09초〜2분 19초, 전용 메모리 최대 477MiB; 캐릭터 LoRA 3분 05초; SnapRef 캐시 히트 3분 11초)을 AMD EPYC 9D25(`zen4`)에서 확인했습니다. Intel Xeon Platinum 8321HC(`cooperlake`) 호스트에서도 832×1216 2단계 생성·캐릭터 LoRA·SnapRef 완주를 확인했습니다.
- **Muse VM(2026-12-29, v1.3, AMD EPYC 9D25 / `zen4`):** 832×1216 2단계 생성의 t2i·캐릭터 LoRA·SnapRef(새 참조 이미지)에서 v1.2와 모든 픽셀이 일치하고 시간이 23〜27% 단축됨을 확인했습니다.
- **Muse VM(2026-12-31, v1.5 공개 전 빌드):** 832×1216의 t2i·캐릭터 LoRA·SnapRef를 보통 모드와 고속 모드로 확인했습니다. 보통 모드 그림은 v1.4와 모든 픽셀이 일치합니다.
- **Muse VM(2027-01-01, v1.5.1 공개 전 빌드, AMD EPYC 9D25):** 832×1216에서 v1.5와 v1.5.1로 같은 조건의 그림 10쌍(보통 모드, 고속 모드, 새 참조 이미지 SnapRef)을 그렸습니다. 9쌍은 모든 픽셀이 일치했습니다. 디코딩이 두 부분으로 나뉜 1쌍은 색 차이가 최대 1/255였습니다.
- **WSL2(Ubuntu 24.04, v1.2):** 512×512, 832×1216 2단계 생성, 캐릭터 LoRA, SnapRef, 오프라인 설치를 Anima base Q4로 확인했습니다.
- **WSL2(Ubuntu 24.04, Core i3-12100F, AVX-512 없음, v1.3):** 빈 폴더 신규 설치, v1.2에서 업데이트, 공개판 Q4_K_M으로 v1.2와 모든 픽셀 일치(512×512, 832×1216 2단계, 캐릭터 LoRA, SnapRef)를 확인했습니다.
- **WSL2(Ubuntu 24.04, Core i3-12100F, WebUI, 2026-12-30):** Windows 브라우저에서 열어 그리고 `sd-cli`와 모든 픽셀 일치(512×512, 832×1216 2단계, 캐릭터 LoRA, SnapRef)를 확인했습니다.
- **AMD Ryzen AI Max+ 395(Ubuntu 24.04, 2026-12-29):** 고속 엔진과 v1.3 WebUI를 robustonian이 확인했습니다.

## 변경 내역

### v1.6 (2027-01-02)

- 832×1216 그림의 선을 더 깔끔하게 그리는 고화질 모드 추가(보통의 약 2배 시간; Muse 110 → 251초, 137 → 268초, 각 1회). 에이전트에게 "고화질로" 요청하거나 [직접 명령](#고화질-모드-v16부터)으로 실행
- sd-cli와 모델은 v1.5.1과 동일. 보통 모드와 고속 모드 그림은 변하지 않음

### v1.5.1 (2027-01-01)

빈 메모리가 적을 때도 더 많은 그림을 끝까지 그립니다. 그리는 방식은 v1.5와 같습니다.

- 메모리가 부족하면 그림을 정해진 두 부분(상단·하단)으로 나눠 디코딩합니다. 832×1216 고속 모드에서 전용 메모리 최대값이 509 → 329MB로 줄었습니다(Muse, 각 1회). 이렇게 나눈 그림은 색이 아주 약간 다를 수 있습니다(확인 범위에서 최대 3/255; 작은 얼굴을 다시 그린 그림에서는 얼굴 주변 차이가 더 클 수 있음). [koxn-dev](https://github.com/koxn-dev)의 조사·제안([issue #8](https://github.com/sepiablue-ai/anima-cpu/issues/8))
- 새 참조 이미지로 첫 그림을 그릴 때 SnapRef 메모리가 줄어듭니다: 전용 메모리 최대값 884 → 573MB(Muse, 832×1216, 각 1회). 그림은 변하지 않습니다. [aldier-g](https://github.com/aldier-g)의 기여([PR #6](https://github.com/sepiablue-ai/anima-cpu/pull/6))
- 실제로 쓰지 않는 메모리까지 계산한 추정 때문에 메모리 부족으로 중단되던 문제를 경고로만 처리합니다
- 빈 메모리가 매우 적으면 여전히 중간에 멈출 수 있습니다. 특히 고속 모드에서 작은 얼굴을 다시 그릴 때와 SnapRef가 참조 이미지를 읽을 때 그렇습니다. 그럴 때는 잠시 후 다시 그리십시오. PC에서는 다른 무거운 프로그램을 닫으면 메모리가 늘어납니다

### v1.5 (2026-12-31)

- 큰 그림 고속 모드 추가(`--fast`, WebUI에서는 "고속"). Muse 832×1216에서 보통 모드보다 37〜39% 짧고, 작은 얼굴 1개를 다시 그린 그림에서는 20% 짧습니다([상세](#고속-모드---fast-v15부터))
- AVX-512 없이 AVX-VNNI만 있는 CPU(Intel 12세대 Core 등)에서 그림을 1픽셀도 바꾸지 않고 빠르게 그림: Core i3-12100F의 832×1216에서 90.3 → 59.0초
- `--mmap`을 붙이지 않아도 적은 메모리로 동작(`--no-mmap`으로 끔)
- 저장 로그에 그림 크기와 보통/고속 모드 여부 표시
- 보통 모드 그림은 v1.4와 동일

### v1.4 (2026-12-30)

WebUI는 [robustonian](https://github.com/robustonian)의 기여([PR #3](https://github.com/sepiablue-ai/anima-cpu/pull/3))입니다.

- 브라우저에서 그리고 보고 검색하는 WebUI 추가(`webui.sh`, [docs/webui.en.md](docs/webui.en.md)). 쓰지 않으면 이전과 동일하게 동작
- sd-cli와 모델은 v1.3과 동일
- WebUI와 설명서가 간체 중국어 지원([zhuanqianfish](https://github.com/zhuanqianfish), [PR #4](https://github.com/sepiablue-ai/anima-cpu/pull/4))

### v1.3 (2026-12-29)

고속 엔진과 LoRA 변환 개선은 [robustonian](https://github.com/robustonian)의 기여([PR #2](https://github.com/sepiablue-ai/anima-cpu/pull/2))입니다.

- 배포판 sd-cli에 고속 엔진 추가: AVX-512 VNNI가 있는 CPU에서 같은 그림을 1픽셀도 바꾸지 않고 더 빠르게(832×1216 Muse 23〜27%, Ryzen AI Max+ 395 약 50% 단축)
- `tools/convert_lora.py`가 ComfyUI 형식 LoRA도 지원. `--auto`를 붙이면 필요할 때만 변환하고 2번째부터는 변환된 파일을 자동으로 찾음. 변환 메모리 절감(132MB LoRA에서 142 → 17MB)
- 업데이트는 `git pull` 후 `install.sh`만 실행: 새 sd-cli(`anima-lowmem-7`, 약 36MB)만 받고 모델은 그대로. `tools/build_fast.sh`로 만든 `~/anima/bin-fast/`는 더 이상 쓰지 않으므로 지워도 됨

### v1.2 (2026-12-27)

- 이미지 변환에 쓰는 메모리 절감(Muse 실측: 512×512 전용 메모리 624 → 205MiB, 832×1216 2316 → 477MiB). 그림은 변하지 않고 832×1216에서도 `--vae-tiling`이 필요 없어짐
- `im2col` 병렬화·연속 접근화로 이미지 변환(디코딩) 고속화(Muse 실측: 512×512 6.54 → 3.76초, 832×1216 `--vae-tiling` 있음 약 24초/없음 38.69초 → 약 14초)
- 텍스트 빈 패딩 생략, `quantize_row_q8_K` AVX-512/AVX2 SIMD화, AVX-512 BF16 지원 CPU의 Flash Attention 고속화로 그리기 단축(Muse 동일 호스트 비교 832×1216 2단계: t2i 177.5 → 139.1초[-22%], 캐릭터 LoRA 200.4 → 184.7초[-8%], SnapRef 227.4 → 190.5초[-16%]; 512×512 91.3 → 75.7초). 반올림 차이로 같은 시드라도 세부가 v1.1과 달라짐(`SD_FA_BF16=0`으로 BF16만 끄기 가능)
- `--vae-tiling`을 뺀 경우 기존 SnapRef 캐시는 최초 1회만 다시 만들어짐(2번째부터 새 캐시 재사용)

### v1.1 (2026-12-23)

- 모델을 Q3에서 Q4로 변경
- 빈 메모리에 맞춰 동작하는 저메모리 sd-cli
- 그리기·디코딩·LoRA 계산 고속화
- 832×1216 같은 큰 그림을 짧은 시간에 그리는 2단계 생성 절차 추가
- SnapRef가 참조 이미지 분석 결과를 저장해 재사용(마지막 5건 보존)

### v1.0 (2026-12-17)

- Q3 모델에서 생성, 캐릭터 LoRA 변환·적용, SnapRef(LoRA 없이 참조 이미지의 캐릭터 그리기)
