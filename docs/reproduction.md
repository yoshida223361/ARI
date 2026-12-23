# 再現手順

リポジトリのルートで実行します。Python 3.11以上を使います。まずはモデルもAPIキーも使わない検証を推奨します。既存の出力と実装が違うときは、元の研究記録を保存したまま別の出力先を指定してください。

## ブラウザで追う

ダウンロードしたフォルダーで [demo/index.html](../demo/index.html) を開きます。HTMLだけを別の場所に移動すると、同梱の記録やスタイルを読み込めません。GitHub上でHTMLのソースが見える場合はリポジトリを展開してから開いてください。[操作方法](../demo/README.md)

## 標準ライブラリで確かめる

```sh
python -m unittest discover -s tests -v
python -m demo.prepare --check
python -B bench/tasks/audit_bank.py
python -m bench.analysis
python -m bench.plot --check
```

`bench.analysis` は回答、採点鍵、役割別の判定、試行の対応、構成、改善案の選別と運用実験を照合し、[保存済みの集計](../bench/results/summary.json)と比較します。最後に図の一致も確認します。推論は行いません。

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/checked --until plan
python -m ari status runs/checked
python -m ari run examples/sensors.json examples/sensors.csv -o runs/checked
python -m ari verify runs/checked --data examples/sensors.csv
python -m ari run examples/materials.json examples/materials.csv -o runs/materials
python -m ari run examples/astronomy.json examples/estimates.json -o runs/astronomy
python -m ari run examples/ecology.json examples/observations.json -o runs/ecology
python -m ari list runs
```

`verify` だけでは記録を照合し、`--data` があれば入力から再計算します。以前のバージョンで出力した記録にはそのバージョンを使用します。途中までの記録は `status` で進行状況を確認できます。

## 固定計画と適応的な選択を比べる

```sh
python -m ari series examples/sensors.json examples/sensors.csv examples/sensors-next.csv -o runs/fixed
python -m ari history runs/fixed/round-001 runs/fixed/round-002
python -m ari explore examples/sensors.json examples/sensors.csv examples/sensors-next.csv -o runs/adaptive --rounds 2 --seconds 60 --max-rows 100 --max-cells 4 --max-calls 0
python -m ari verify-loop runs/adaptive examples/sensors.csv examples/sensors-next.csv
```

2回目の `runs/adaptive/round-002-plan/registration.json` に候補と採点が残ります。候補を入れ替えると内部でCSVの列順を変更するため、元ファイルを使った検証には `verify-loop` を使います。元の計画、入力の並び、候補選択、変換後の入力、親の記録、および完了済みラウンドの集計を点検します。`--seconds` はラウンド間の制限です。`--max-calls` は起動ごとの上限です。モデル利用には [接続設定](providers.md) が別途必要です。

## 旧版と同じコードで故障注入を再実行する

履歴を含むGitの作業コピーで、次のように旧版を別フォルダーに展開します。すでに同名のフォルダーがある場合は新しい名前を使います。現在のブランチを切り替えません。

```sh
git worktree add --detach ../ari-baseline 72c784bda4fff6df9ef215a4e46edf4d317ec55c
python -m bench.numeric --baseline ../ari-baseline --check
```

[判定の詳細](numeric.md)に示したDを、元のファイルのハッシュを照合した上で別のPythonプロセスから呼び出します。Git履歴を含まないZIPでも保存済み集計の照合は可能です。

## 任意の再推論

モデルを再度実行する場合のみ、Node.js、[node-llama-cpp](https://www.npmjs.com/package/node-llama-cpp)、Vulkan対応環境と重みを別の作業ディレクトリに用意します。実験時の構成はNode.js 24、node-llama-cpp 3.22.5、4スレッドです。モデルは [Qwen](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) と [SmolLM2](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF) から各 Q4_K_M を取得し、[実行記録](../bench/raw)の設定ファイルのSHA-256を確認します。重みとランタイムの再配布は行いません。

下はWindows x64のPowerShell例です。`../ari-local` の直下に重みを置き、ドライバーは同じフォルダーにコピーします。再推論先は公開候補の記録から分けます。CPUを使う場合は `bench.runner` に `--backend cpu` を追加して保存先も変更してください。

```powershell
npm.cmd install --prefix ../ari-local --ignore-scripts --no-fund --no-audit --omit=optional node-llama-cpp@3.22.5 @node-llama-cpp/win-x64@3.22.5 @node-llama-cpp/win-x64-vulkan@3.22.5
Copy-Item -LiteralPath bench/model.mjs -Destination ../ari-local/model.mjs
$q = "../ari-local/qwen2.5-1.5b-instruct-q4_k_m.gguf"
$s = "../ari-local/smollm2-1.7b-instruct-q4_k_m.gguf"
$d = "../ari-local/model.mjs"
python -m bench.runner bench/tasks/pilot.jsonl runs/repeat/qwen-pilot.jsonl $d $q --arms A B C A4 C1 CS consensus tiebreak --repeats 1
python -m bench.runner bench/tasks/pilot.jsonl runs/repeat/smol-pilot.jsonl $d $s --arms A B C A4 C1 CS consensus tiebreak --repeats 1
python -m bench.runner bench/tasks/dev.jsonl runs/repeat/qwen-dev.jsonl $d $q --arms C consensus tiebreak
python -m bench.runner bench/tasks/validation.jsonl runs/repeat/qwen-validation.jsonl $d $q --arms C consensus tiebreak
python -m bench.runner bench/tasks/final.jsonl runs/repeat/qwen-final.jsonl $d $q --arms A B C A4 C1 CS consensus
python -m bench.runner bench/tasks/final.jsonl runs/repeat/smol-final.jsonl $d $s --arms A B C A4
python -m bench.runner bench/tasks/numeric.jsonl runs/repeat/qwen-numeric.jsonl $d $q --arms A
python -m bench.live ../ari-baseline runs/repeat/live.jsonl $d $q
python -m bench.mixed runs/repeat/mixed.jsonl $d $q $s
```

`bench.runner` は一試行ごとに保存し、同じ指紋の設定で未完了の試行から再開します。応答エラーの行は残します。`bench.live` は専用のローカルHTTPサーバーを一時的に使います。公開済み課題を使った再推論は再現性の点検です。モデル出力、処理時間やハードウェア依存の乱数結果は厳密一致を保証しません。新たな方式の評価には未使用の課題が必要です。
