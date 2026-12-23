"""Recreate the public dashboard from measured aggregates, not individual prompts."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "bench/results"


def javascript():
    def read(name):
        return json.loads((RESULTS / name).read_text(encoding="utf8"))

    gates = read("numeric.json")["all"]
    decision = read("selection.json")
    if decision["decision"] != "hold" or decision["candidate"] != "consensus":
        raise ValueError("The dashboard describes a different selection record")
    rows = []
    for key, label in [
        ("D", "旧版・引用欄"),
        ("editor", "改良版・引用欄と文章"),
        ("E", "改良版・構造化表も照合"),
    ]:
        group = gates[key]
        rows.append(
            dict(
                label=label,
                correct=group["detected"],
                total=group["detected"] + group["missed"],
            )
        )
    steps = []
    for key, label in (("dev", "開発用"), ("validation", "検証用")):
        before, after = decision[key]["C"], decision[key]["consensus"]
        steps.append(
            dict(
                label=f"{label}の{before['attempts']}試行",
                detail=f"呼び出しは{before['calls']}回から{after['calls']}回、誤答は{before['wrong']}件から{after['wrong']}件、誤った主張の受理は{before['false_accept']}件から{after['false_accept']}件に変化しました。",
            )
        )
    steps.append(
        dict(
            label="採用を保留",
            detail="検証時に誤った主張を通す回数が増えました。元の総括手順を維持します。",
        )
    )
    payload = dict(
        benchmark=dict(
            title="仕込んだ誤りを何件見つけたか",
            unit="検出率（12種類の人工的な誤り）",
            rows=rows,
            note="上の2行は同じ文章と引用欄で比較。3行目には照合対象の表も渡しました。自由文だけを変えた数値誤記・言い換え120件はすべて見逃しました。正常な対照720件の誤拒否は各方式とも0件です。",
            href="../docs/numeric.md",
        ),
        improvement=dict(
            title="査読が一致したら総括を省けるか",
            steps=steps,
            note="実モデルによる英語の二択課題。各段階は別々の12問を3回ずつ実行しました。上の人工的な誤りの検査とは別の実験です。",
            href="../docs/self-improvement.md",
        ),
    )
    return (
        "window.ARI_RESULTS = "
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + ";\n"
    ).encode()


if __name__ == "__main__":
    (HERE / "results.js").write_bytes(javascript())
