# anima-cpu への協力について

[English](#contributing-to-anima-cpu)

不具合の報告、提案、PR をありがとうございます。個人が空いた時間で運営しているので、先に次のことをご了承ください。

- PR の確認と取り込みには、時間がかかることがあります。新しい版を作るときに、まとめて見ることが多いです。
- 内容がよくても、方針や保守の手間に合わないときは、取り込まずに閉じることがあります。
- PR をそのまま取り込まず、一部だけ使ったり、別の形で直したりすることがあります。

## 先に Issue で相談してほしいもの

小さな不具合や誤字の修正は、そのまま PR を出して大丈夫です。次のものは、先に [Issue](https://github.com/sepiablue-ai/anima-cpu/issues) で相談し、返事を待ってから作業を始めてください。相談のない PR は、中を見ずに閉じることがあります。

- 新しい機能やオプション
- 高速化、省メモリ化など、エンジン（`patches/`）の変更
- 絵が変わる変更
- 行数やファイル数の多い変更

同じ内容の Issue や PR がないかも、先に確かめてください。

## PR に書いてほしいこと

- 何が問題で、どう直したか。1つの PR には、1つの内容だけを入れてください。
- 確かめた方法と結果。速度やメモリの変更は、CPU、絵の大きさ、ステップ数、変更前と変更後の値も書いてください。
- 確かめていないこと。

WebUI の変更は、モデルなしで動くテストも通してください。

```sh
python3 webui/tests/test_webui.py
```

## 不具合の報告

anima-cpu の版、使った環境（Muse、WSL2 など）と CPU、実行したコマンドか頼んだ文、エラーの全文を書いてください。トークンや個人のパスなどは、消してから貼ってください。

---

# Contributing to anima-cpu

Thank you for bug reports, suggestions and pull requests. One person maintains this project in their spare time, so please note:

- Reviewing and merging a PR can take a while. PRs are often looked at together when a new version is being prepared.
- A good PR may still be closed if it does not fit the direction of the project or would take too much work to maintain.
- Only part of a PR may be used, or the problem may be fixed in another way.

## Open an issue first for

Small bug fixes and typo fixes can go straight to a PR. For the following, please open an [issue](https://github.com/sepiablue-ai/anima-cpu/issues) and wait for a reply before you start. A PR without that discussion may be closed without a review.

- New features and options
- Engine changes (`patches/`), such as speed or memory improvements
- Anything that changes the generated images
- Changes with many lines or files

Please also check that there is no issue or PR on the same subject.

## What to write in a PR

- What was wrong and how you fixed it. Keep each PR to one subject.
- How you tested it, and the results. For speed or memory, include the CPU, image size, steps, and the numbers before and after.
- What you have not tested.

For WebUI changes, please also run the tests that need no model:

```sh
python3 webui/tests/test_webui.py
```

## Reporting a bug

Please include the anima-cpu version, your environment (Muse, WSL2 and so on) and CPU, the command or the request you used, and the full error message. Remove tokens and personal paths before you post.
