# ARI · Autonomous Research Institute

**複数のLLMに研究の立案・査読・総括を分担させ、各結論を手元の計算結果までたどれるようにするPython製の研究ツールです。**

[English](docs/english.md) · [設計と検証](docs/design.md) · [モデルの接続](docs/providers.md) · [テスト](.github/workflows/ci.yml)

たとえば、新しいセンサー補正法が未補正の値より正確なら、採用してよいでしょうか。下の合成実験では、単純な定数補正も対照に加えると、バッチBで新手法の誤差が平均 **0.423 °C増加**します。ARIは計算前に比較対象を固定し、全4件を図に残します。要約役が最後の1件を引用から落とすと、レポートの確定を止めます。

![ARIの実行画面。4比較のうちE4だけが実用上の基準を超えて悪化している](docs/preview.png)

## まず手元で再現する

Python 3.11以上で、リポジトリのルートから実行します。標準ライブラリだけで動きます。

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/sensors
python -m ari verify runs/sensors --data examples/sensors.csv
```

生成された `runs/sensors/report.html` をブラウザで開きます。`mixed` は改善と悪化が両方あるという計算結果、`limited` は探索的な記録として扱うという査読区分です。デモの文章は定型文で、モデル呼び出しは0回です。`verify` は入力から集計をやり直し、保存した証拠と照合します。

## 役割ごとにモデルを選ぶ

| 役割 | 担当 | 見える情報 |
| --- | --- | --- |
| `planner` | 仮説の予測、リスク、検証方法を提案 | 計画と前の研究からの引き継ぎ |
| `methods` | 比較条件や不確実性を査読 | 計画、立案結果、証拠 |
| `reproducibility` | 再現に必要な条件と出典を点検 | もう一人の査読者と同じ資料 |
| `editor` | 反対の証拠も含めて総括し、次の問いを提出 | 上記の資料と両方の査読 |

[設定例](examples/team.json)はローカルのOpenAI互換サーバーでQwenとLlamaを使う構成です。モデル名を手元の環境に合わせて変更できます。全役を1モデルに割り当てることも、OpenAI互換API、Anthropic、Gemini、Codex CLIを組み合わせることもできます。

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/live --team examples/team.json --allow-models
```

**モデルへの送信範囲を確認してください。** 数値CSVの個別行はローカルで処理します。計画、集計、外部推定値、資料の要約、前段の回答は役割に応じてモデルに渡ります。接続先によっては課金が発生します。[設定と注意点](docs/providers.md)を参照してください。

## 分野を変えて試す

同じ実行手順で、研究計画と入力ファイルを差し替えます。サンプルはすべて架空です。

| 調査 | 入力と方法 | 結果 |
| --- | --- | --- |
| [センサー校正](examples/sensors.json) | [同じ対象を3手法で測定](examples/sensors.csv) | 比較先により結論が逆転 |
| [材料強度](examples/materials.json) | [乾燥・高湿度での対応比較](examples/materials.csv) | 両条件で設定した改善幅を超過 |
| [望遠鏡の追尾](examples/astronomy.json) | [外部解析の推定値と区間](examples/estimates.json) | 強風下で結論を保留 |
| [都市の野鳥調査](examples/ecology.json) | [相反する観察記録](examples/observations.json) | 出典と立場を保持して記述 |

```sh
python -m ari run examples/materials.json examples/materials.csv -o runs/materials
python -m ari run examples/astronomy.json examples/estimates.json -o runs/astronomy
python -m ari run examples/ecology.json examples/observations.json -o runs/ecology
python -m ari list runs
```

専門的な統計手法には、解析済みの推定値と区間を取り込む `estimates` を使えます。資料調査では、自分で選定した出典の要約を `synthesis` に渡します。分野ごとの実験設計、資料の収集、原典確認は研究者が担います。

## 実装の見どころ

- [研究の進行制御](ari/engine.py)は同じ資料を2人の査読者に並列で渡します。双方の回答を受け取るまで互いの指摘を見せません。
- [計算と判定](ari/evidence.py)は数値の方向をそろえ、閾値と区間から判定します。モデルが文章で結果を書き換えても集計値は変わりません。
- [保存と再開](ari/archive.py)は入力、設定、実装、工程ごとの応答をハッシュで照合します。中断した場合は同じコマンドで保存済みの工程を再利用します。
- [統合テスト](tests/test_pipeline.py)では3種類のAPIをローカルで再現し、並列性、引用漏れ、片方の査読だけが失敗した場合の再開を検証します。

```sh
python -m ari series examples/sensors.json examples/sensors.csv examples/sensors-next.csv -o runs/series
python -m ari list runs/series
python -m unittest discover -s tests -v
```

[設計ノート](docs/design.md)に、2回目の結果、実モデルで確認した範囲、検証の限界をまとめました。出力は探索的な研究記録です。モデルの誤読や出典自体の誤りは人が検討してください。

開発には生成AIを使用しました。公開版には独自の実装と合成例を収録しています。
