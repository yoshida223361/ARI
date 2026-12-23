"""Recreate the public dashboard from measured aggregates, not individual prompts."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "bench/results"


def model_comparison(final):
    """Keep the description of the paired, fully answered test tied to its data."""
    reference = final["qwen"]["A"]
    total = reference["total"]
    seeds = reference["per_seed"].keys()
    if not seeds or total <= 0 or total % len(seeds):
        raise ValueError("Expected an equal number of questions per seed")

    rows = []
    for key, label, size in (("qwen", "Qwen2.5", "1.5B"), ("smol", "SmolLM2", "1.7B")):
        single, team = final[key]["A"], final[key]["C"]
        for result, calls in ((single, 1), (team, 4)):
            if not (
                result["total"] == result["answered"] == total
                and result["per_seed"].keys() == seeds
                and result["calls"] == calls * total
                and 0 <= result["correct"] <= total
            ):
                raise ValueError(f"Check the held-out conditions for {key}")
        if team["correct"] >= single["correct"]:
            raise ValueError("Review the interpretation of the held-out comparison")
        rows.append(
            dict(label=label, size=size, A=single["correct"], C=team["correct"])
        )

    return dict(
        title="役割を4つに分けると正答率は上がるか",
        description=(
            "実モデルに英語の証拠と主張を示し、証拠が主張を支持するかを尋ねました。"
            "最終回答は Yes / No の二択に制限しました。"
            "Aは単独で判定し、Cでは同じモデルが4役を担いました。"
        ),
        sample=(
            f"開発・検証用と分けた合成{total // len(seeds)}問 × {len(seeds)}シード。"
            f"各条件で全{total}試行に回答しました。"
        ),
        total=total,
        rows=rows,
        finding="両モデルともCの正答率がAを下回り、4役の優位性は確認できませんでした。",
        note="この試験では研究全体の質は評価していません。",
        href="../docs/benchmark-methodology.md",
    )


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
        models=model_comparison(read("summary.json")["final"]),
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
