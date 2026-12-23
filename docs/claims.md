# 引用がそろっていても、結論は誤り得る

[センサーの合成実験](../examples/sensors.json)では、未補正値と比べると両バッチで新手法が優勢です。バッチBで定数補正と比較したE4は逆でした。平均絶対誤差が0.423 °C増えています。

旧版（`72c784b`）の総括検査に「All four comparisons showed improvement.」という誤った文と、正しい引用一覧E1〜E4を渡すと受理されました。これは人為的に誤りを入れた再現試験です。

## 何を検査するか

[主張の生成と照合](../ari/claims.py)は、計画に固定された比較ごとに1件の主張を作ります。`record.json` の `claims` に全件、`conclusion` に全体の件数と最も不利な点推定を残します。計算と照合はローカルで実行します。モデルの文章はどちらの値にも入りません。

| E4と結び付く主張C4 | 確認する内容 |
| --- | --- |
| `target`、`stratum`、`baseline` | 新手法 `adaptive`、バッチB、対照 `offset` の組 |
| `estimate`、`unit`、`direction` | 改善を正とした平均差が約 −0.423 °C で、点推定の方向は悪化 |
| `low`、`high`、`threshold`、`outcome` | 95%区間は約 [−0.486, −0.359] °C。全体が −0.2 °C を下回り、判定は `against` |
| `scope`、`inference`、`limitation` | 説明できる範囲はこの比較に限る。組間の独立を仮定し、多重比較は未補正 |
| `generated_by`、`evidence_ids` | 生成者はARI、根拠はE4。`references.E4` から数値の位置とハッシュを参照可能 |

点推定の符号と、実用閾値を区間全体が超えたかは別の判断です。[望遠鏡の例](../examples/estimates.json)では強風下で点推定が正でも、区間はゼロをまたぐため `inconclusive` です。外部推定値では元の解析を再計算しません。資料調査では、要約・出典・立場の対応を照合し、因果関係や効果量を導出しません。

## 実際に確かめる

リポジトリ直下で実行します。

```sh
python -m ari run examples/sensors.json examples/sensors.csv -o runs/checked
python -m ari verify runs/checked --data examples/sensors.csv
python -m unittest discover -s tests -p test_claims.py -v
```

次は保存した記録に手を加えず、メモリ上だけで単位の取り違えを再現する例です。最後の行でC4の単位不一致を表す `ValueError` が発生します。

```python
from pathlib import Path
from ari import archive, claims

record = archive.load(Path("runs/checked/record.json"))
items = record["claims"]
claims.validate(record["study"], record["evidence"], items)
items[3]["unit"] = "°F"
claims.validate(record["study"], record["evidence"], items)
```

`validate` は計画と証拠を基に、順番、件数、項目の集合、値、型の一致を求めます。表示用に丸めた値や表記だけ異なる同値の数値も、記録の置き換えには使えません。元の入力を含めて照合するには `verify --data` を使います。

## 何を人が確認するか

`check_prose` は総括のうち、英語と日本語の限られた直接表現について点推定との矛盾を検出します。先の誤文や「E4は改善幅が小さい」は拒否します。否定、例外、言い換えの判別は不完全で、誤拒否もあり得ます。自由文中の数値や因果の説明を網羅的に検査する機能はありません。

[回帰テスト](../tests/test_claims.py)には、数値を「999 degrees」と誤記した自由文がこの検査を通る例も残しています。こうした文が検証済みの結論を置き換えないよう、HTMLでは編集者の解釈を「Unverified editorial interpretation」に折りたたみ、JSONにも `narrative_status` を記録します。原典、標本の取り方、解釈の妥当性は引き続き人が確認します。
