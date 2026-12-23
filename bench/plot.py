"""Render the paired accuracy differences from the published aggregate results."""

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUMMARY = HERE / "results" / "summary.json"
CHART = HERE.parent / "docs" / "comparison.svg"
MODELS = (("qwen", "Qwen2.5-1.5B"), ("smol", "SmolLM2-1.7B"))
GROUPS = (
    ("C-A", "Primary", "C − A  ·  One direct answer", "#006968", "#e5f4f2"),
    (
        "C-A4",
        "Exploratory",
        "C − A4  ·  Four direct votes (equal calls)",
        "#5845a1",
        "#f0edfb",
    ),
)
INK, MUTED = "#152d40", "#41596b"


def points(value):
    return f"{value * 100:+.2f}".replace("-", "−") if value else "0.00"


def position(value):
    """Place zero at x=390 with 14 pixels per percentage point."""
    if not -0.16 <= value <= 0.06:
        raise ValueError("Expand the plot axis to fit the new intervals")
    return f"{390 + 1400 * value:.2f}"


def render(comparisons, holm):
    svg = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "xml:lang": "en",
            "width": "800",
            "height": "428",
            "viewBox": "0 0 800 428",
            "role": "img",
            "aria-labelledby": "title",
            "aria-describedby": "description",
            "font-family": "Arial, Helvetica, sans-serif",
        },
    )
    title = "Claim verification accuracy"
    sample = "All attempts  ·  100 synthetic claims × 3 seeds"
    subtitle = (
        "Change in percentage points. "
        "Negative values favor the baseline over four-role review (C)."
    )
    ET.SubElement(svg, "title", id="title").text = title
    description = ET.SubElement(svg, "desc", id="description")
    details = [sample + ".", subtitle]

    def label(x, y, text, size=15, color=INK, bold=False, anchor="start"):
        ET.SubElement(
            svg,
            "text",
            {
                "x": str(x),
                "y": str(y),
                "fill": color,
                "text-anchor": anchor,
                "font-size": str(size),
                "font-weight": "bold" if bold else "normal",
            },
        ).text = text

    def line(x1, y1, x2, y2, color, width=1):
        ET.SubElement(
            svg,
            "line",
            x1=str(x1),
            y1=str(y1),
            x2=str(x2),
            y2=str(y2),
            stroke=color,
            **{"stroke-width": str(width)},
        )

    ET.SubElement(svg, "rect", width="800", height="428", fill="white")
    label(20, 33, title, 23, bold=True)
    label(780, 32, sample, 14, MUTED, anchor="end")
    label(20, 58, subtitle, 14, MUTED)

    for index, (contrast, kind, baseline, color, tint) in enumerate(GROUPS):
        top = 78 + 148 * index
        details.append(f"{kind}. {baseline}.")
        ET.SubElement(
            svg, "rect", x="8", y=str(top), width="784", height="34", rx="4", fill=tint
        )
        label(20, top + 22, kind, 15, color, bold=True)
        label(126, top + 22, baseline, 15, bold=True)
        for x, heading in ((521, "Change"), (634, "95% CI"), (750, "Holm p")):
            label(x, top + 22, heading, 14, bold=True, anchor="middle")

        for tick in (-15, -10, -5, 0, 5):
            x = position(tick / 100)
            line(x, top + 39, x, top + 111, "#8299a9" if tick == 0 else "#dce5ec")
            number = f"{tick:+d}".replace("-", "−") if tick else "0"
            label(x, top + 130, number, 13, MUTED, bold=tick == 0, anchor="middle")

        for row, (model, name) in enumerate(MODELS):
            key = f"{model}:{contrast}"
            data = comparisons[key]
            low, high = data["ci95"]
            change = data["change"]
            y = top + 56 + 38 * row
            label(20, y + 5, name)
            line(position(low), y, position(high), y, color, 3)
            for end in (low, high):
                line(position(end), y - 6, position(end), y + 6, color, 2)
            x = position(change)
            if contrast == "C-A":
                ET.SubElement(svg, "circle", cx=x, cy=str(y), r="6", fill=color)
                p = f"{holm[key]:.3f}"
            else:
                ET.SubElement(
                    svg, "path", d=f"M{x} {y - 7} l7 7 -7 7 -7 -7 Z", fill=color
                )
                p = "—"
            label(521, y + 5, points(change), 16, color, bold=True, anchor="middle")
            label(634, y + 5, f"[{points(low)}, {points(high)}]", anchor="middle")
            label(750, y + 5, p, anchor="middle")
            details.append(
                f"{name} changed by {points(change)} percentage points, "
                f"95% CI from {points(low)} to {points(high)}."
                + (f" Holm p = {p}." if p != "—" else "")
            )

    (clusters,) = {
        comparisons[f"{model}:{contrast}"]["clusters"]
        for contrast, *_ in GROUPS
        for model, _ in MODELS
    }
    notes = [
        f"Unadjusted 95% CIs are percentile bootstrap intervals from 10,000 resamples of {clusters} clusters.",
        f"Holm correction covers {len(holm)} exact sign-flip tests. Exploratory comparisons have no adjusted p value.",
    ]
    line(20, 373, 780, 373, "#dce5ec")
    for i, note in enumerate(notes):
        label(20, 395 + 20 * i, note, 14, MUTED)
    description.text = " ".join(details + notes)
    ET.indent(svg)
    return ET.tostring(svg, encoding="unicode") + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Fail if the saved SVG is stale"
    )
    args = parser.parse_args()
    data = json.loads(SUMMARY.read_text(encoding="utf-8"))
    chart = render(data["comparisons"], data["holm"])
    if args.check:
        if not CHART.exists() or CHART.read_text(encoding="utf-8") != chart:
            parser.error("Regenerate docs/comparison.svg with python -m bench.plot")
    else:
        CHART.write_bytes(chart.encode("utf-8"))


if __name__ == "__main__":
    main()
