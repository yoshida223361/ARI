"""Deterministic, offline study reports. Only the public record fields are rendered."""

import math
from html import escape

from . import claims

_ROLES = {
    "planner": "Planner",
    "methods": "Methods",
    "reproducibility": "Reproducibility",
    "editor": "Editor",
}


def _badge(value):
    color = {
        "supported": "green",
        "supports": "green",
        "mixed": "amber",
        "rework": "amber",
        "limited": "amber",
        "against": "red",
        "opposes": "red",
        "invalid": "red",
    }.get(value, "slate")
    return f'<span class="badge {color}">{escape(value.capitalize())}</span>'


def _citations(item, anchors):
    links = " ".join(
        f'<a href="#{anchors[key]}">{escape(key)}</a>' for key in item["citations"]
    )
    return f'<div class="references">Evidence {links}</div>' if links else ""


def _number(value):
    return f"{value:+.4g}" if value else "0"


def _forest(design, cells, anchors):
    """Share one axis across contrasts. The text equivalents survive printing without CSS."""
    if design["kind"] == "estimates":
        note = "An external analysis supplied these estimates and intervals. ARI did not recompute them."
        interval = "Estimate and reported interval"
        sample = "observation"
    else:
        note = f"{escape(design['direction'].capitalize())} values are better on the original scale."
        interval = "Estimate and 95% bootstrap interval"
        sample = "pair"
    threshold = design["threshold"]
    values = [-threshold, threshold]
    for cell in cells:
        values.extend((cell["low"], cell["estimate"], cell["high"]))
    if not all(math.isfinite(v) for v in values):
        raise ValueError("Expected finite effect sizes")
    # Normalise before subtraction to avoid overflow on large, opposite-signed endpoints.
    scale = max(map(abs, values)) or 1
    lo, hi = (min(values), max(values)) if any(values) else (-1, 1)

    def x(value):
        return 100 * (value / scale - lo / scale) / (hi / scale - lo / scale)

    rows = []
    for cell in cells:
        left, right = x(cell["low"]), x(cell["high"])
        point = x(cell["estimate"])
        count = f"{cell['n']:,} {sample}" + ("" if cell["n"] == 1 else "s")
        tone = {"against": "loss", "inconclusive": "unclear"}.get(
            cell["outcome"], "gain"
        )
        rows.append(f"""
        <li id="{anchors[cell["id"]]}" class="contrast">
          <div class="label"><b class="key">{escape(cell["id"])}</b>
            <div><strong>{escape(cell["stratum"])}</strong>
              <small>vs {escape(cell["baseline"])} · {count}</small></div></div>
          <div class="track {tone}" aria-hidden="true">
            <i class="zero"></i>
            <i class="range" style="left:{left:.6f}%;width:{right - left:.6f}%"></i>
            <i class="point" style="left:{point:.6f}%"></i>
          </div>
          <div class="estimate"><strong>{_number(cell["estimate"])}</strong>
            <span>[{_number(cell["low"])}, {_number(cell["high"])}]</span></div>
          <div class="outcome">{_badge(cell["outcome"])}</div>
        </li>""")
    return f"""
      <p>Positive values favor <strong>{escape(design["candidate"])}</strong>. {note}</p>
      <figure class="forest"
              style="--zero:{x(0):.6f}%;--neg:{x(-threshold):.6f}%;--cut:{x(threshold):.6f}%">
        <figcaption>
          <span><i class="sample"></i>{interval}</span>
          <span><i class="null"></i>Zero</span>
          <span><i class="cut"></i>Threshold ±{threshold:.4g} {escape(design["unit"])}</span>
        </figcaption>
        <ol>{"".join(rows)}</ol>
        <div class="axis" aria-hidden="true"><div>
          <span>{_number(lo)}</span><span>{_number(hi)}</span>
        </div></div>
      </figure>"""


def _sources(cells, anchors):
    cards = []
    for cell in cells:
        cards.append(f"""
        <li id="{anchors[cell["id"]]}">
          <div class="row">
            <h3><b class="key">{escape(cell["id"])}</b> {escape(cell["source"])}</h3>
            {_badge(cell["stance"])}</div>
          <p>{escape(cell["summary"])}</p>
        </li>""")
    return f"""
      <p>Source stances describe the supplied observations. No pooled effect was estimated.</p>
      <ol class="sources">{"".join(cards)}</ol>"""


def _reviews(record, anchors):
    cards = []
    for role in ("methods", "reproducibility"):
        review = record["reviews"][role]
        cards.append(f"""
        <article>
          <div class="row"><h3>{_ROLES[role]}</h3>{_badge(review["decision"])}</div>
          <small>{escape(record["routes"][role]["name"])}</small>
          <p>{escape(review["critique"])}</p>{_citations(review, anchors)}
        </article>""")
    return "".join(cards)


def _protocol(study, plan):
    theory = study if "hypothesis" in study else plan
    fields = (
        ("Hypothesis", theory["hypothesis"]),
        ("Rival explanation", theory["rival"]),
        ("Falsifier", theory["falsifier"]),
        ("Prediction", plan["prediction"]),
        ("Risk", plan["risk"]),
        ("Planned check", plan["check"]),
    )
    return "".join(
        f"<div><dt>{key}</dt><dd>{escape(value)}</dd></div>" for key, value in fields
    )


def _lineage(parent):
    if not parent:
        return "<p>This study starts a new line of inquiry.</p>"
    if parent.get("same_input"):
        caveat = """
          <p class="notice amber"><strong>Same input.</strong> Both studies used identical input bytes.
            Reusing those observations cannot demonstrate independent replication.</p>"""
    else:
        caveat = (
            "<p>A different file alone cannot establish independent replication.</p>"
        )
    return f"""
      <p>Prior study <code>{escape(parent["id"])}</code> asked</p>
      <p>{escape(parent["next_question"])}</p>
      {caveat}
      <small>Prior seal · <code>{escape(parent["seal"])}</code></small>"""


def _routes(routes):
    rows = []
    for key, role in _ROLES.items():
        route = routes[key]
        rows.append(f"""
        <div><dt>{role}</dt><dd><strong>{escape(route["name"])}</strong>
          <small>{escape(route["kind"])} · {escape(route["model"])}</small></dd></div>""")
    return "".join(rows)


def _checked(record: dict) -> str:
    """Only the local, reproducible statements can occupy the conclusion panel."""
    if "claims" not in record and "conclusion" not in record:
        return "<p>This record has no checked claim set.</p>"
    study, evidence = record["study"], record["evidence"]
    claims.validate(study, evidence, record.get("claims", []))
    result = claims.conclusion(study, evidence)
    if result != record.get("conclusion"):
        raise ValueError("Conclusion differs from the checked claims")
    return f"""
      <p class="lead">{escape(result)}</p>
      <small>ARI checked each statement against its recorded evidence.
        The original observations and causal interpretations still require human review.</small>"""


def render(record: dict) -> str:
    """Build a single HTML document with fragment links and no network dependencies."""
    study, evidence = record["study"], record["evidence"]
    design, cells = study["design"], evidence["cells"]
    routes, synthesis = record["routes"], record["synthesis"]
    # Anchors and CSS never contain model text, source names or record identifiers.
    anchors = {cell["id"]: f"evidence-{index}" for index, cell in enumerate(cells, 1)}
    if design["kind"] in {"paired", "estimates"}:
        display = _forest(design, cells, anchors)
        heading = (
            "Paired effects" if design["kind"] == "paired" else "Imported estimates"
        )
    else:
        display = _sources(cells, anchors)
        heading = "Source synthesis"
    labels = ["Exploratory"]
    if study["synthetic"]:
        labels.append("Synthetic data")
    scripted = [role["kind"] == "scripted" for role in routes.values()]
    if all(scripted):
        labels.append("Scripted demo · No LLM calls")
    elif any(scripted):
        labels.append("Partly scripted")
    blocked = ""
    if record["decision"] == "invalid":
        blocked = """
          <p class="notice red"><strong>Follow-up blocked.</strong>
            This study received an invalid review decision and cannot serve as a parent study.</p>"""
    title = escape(study["title"])
    author = {
        "planner": "The planner proposed the hypothesis, rival and falsifier.",
        "study": "The study file supplied the hypothesis, rival and falsifier.",
    }.get(
        record.get("theory_source", ""), "The source of the hypothesis is unspecified."
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
  <title>{title} · ARI</title>
  <style>{_CSS}</style>
</head>
<body>
  <header id="top"><div class="wrap row">
    <div class="brand">
      <svg aria-hidden="true" viewBox="0 0 40 40" width="38" height="38" fill="#a8ecd2">
        <path d="M3 8H30M9 20H37M3 32H24" stroke="currentColor" stroke-width="2"/>
        <circle cx="12" cy="8" r="4"/><circle cx="27" cy="20" r="4"/>
        <circle cx="18" cy="32" r="4"/>
      </svg>
      ARI <span>Research record</span>
    </div>
    <nav><a href="#evidence">Evidence</a><a href="#plan">Plan</a>
      <a href="#reviews">Reviews</a><a href="#next">Follow-up</a></nav>
  </div></header>
  <main class="wrap">
    <div class="hero">
      <div>
        <div class="eyebrow">{" &nbsp; / &nbsp; ".join(labels)}</div>
        <h1>{title}</h1>
        <p>{escape(study["question"])}</p>
      </div>
      <dl class="status">
        <div><dt>Finding</dt><dd>{_badge(evidence["finding"])}</dd></div>
        <div><dt>Review</dt><dd>{_badge(record["decision"])}</dd></div>
        <div><dt>Study</dt><dd><code>{escape(record["id"])}</code></dd></div>
      </dl>
    </div>
    <section id="evidence" class="paper">
      <h2><span>01</span>{heading}</h2>
      {display}
      <p class="method"><strong>Method</strong> {escape(evidence["method"])}</p>
    </section>
    <section id="plan">
      <h2><span>02</span>Study plan</h2>
      <small>{author} Planner text is unverified.</small>
      <dl class="protocol">{_protocol(study, record["plan"])}</dl>
    </section>
    <section id="reviews">
      <h2><span>03</span>Review notes</h2>
      <small>Unverified commentary. The reviewers can share biases.</small>
      <div class="reviews">{_reviews(record, anchors)}</div>
      <small>A review decision does not establish replication.</small>
    </section>
    <section class="interpretation">
      <h2><span>04</span>Evidence summary</h2>
      {_checked(record)}
      <details>
        <summary>Unverified editorial interpretation</summary>
        <p>{escape(synthesis["summary"])}</p>
        <p><strong>Limitation</strong> {escape(synthesis["limitation"])}</p>
        {_citations(synthesis, anchors)}
      </details>
    </section>
    <section id="next">
      <h2><span>05</span>Next question</h2>
      {blocked}
      <small>Unverified proposal for follow-up.</small>
      <p class="lead">{escape(synthesis["next_question"])}</p>
      {_lineage(record["parent"])}
    </section>
    <footer>
      <div class="row"><h2>Role assignments</h2><a href="#top">Back to top ↑</a></div>
      <dl class="routes">{_routes(routes)}</dl>
    </footer>
  </main>
</body>
</html>
"""


_CSS = """
* {box-sizing:border-box}
:root {
  --ink:#163434;--muted:#506361;--accent:#006951;--line:#cedbd6;--orange:#b75021;
  --serif:Georgia,Cambria,"Times New Roman",serif;
  --mono:"SFMono-Regular",Consolas,"Liberation Mono",monospace
}
body {margin:0;background:#f4f7f3;color:var(--ink);font:16px/1.55 "Segoe UI",system-ui,sans-serif;
      overflow-wrap:anywhere}
.wrap {width:min(1120px,91%);margin:auto}
.row,header,.brand,nav,.label,figcaption,.references {display:flex;align-items:center;gap:1rem}
.row {justify-content:space-between;flex-wrap:wrap}
header {background:#112f31;color:#fff;padding:16px 0}
.brand {font:700 1.85rem var(--serif);gap:.6rem}
.brand span,.eyebrow,dt {font:700 .74rem/1.65 "Segoe UI",system-ui,sans-serif;
                         letter-spacing:.09em;text-transform:uppercase}
.brand span {margin-left:.55rem;padding-left:1rem;border-left:1px solid #6f918c;color:#c5dcd8}
a {color:var(--accent);text-underline-offset:4px;font-weight:600}
a:hover {text-decoration:underline}
a:focus-visible {outline:3px solid #d77b31;outline-offset:4px}
nav {gap:1.65rem}
nav a {color:#e5f7f0;text-decoration:none;font-size:.9rem}
h1,h2,h3,p,dl,dd,figure,ol {margin:0}
h1,h2,.lead {font-family:var(--serif);font-weight:normal;line-height:1.12;letter-spacing:-.025em}
h1 {font-size:clamp(2rem,4.1vw,3.55rem);margin:.55rem 0 .9rem;text-wrap:balance}
h2 {font-size:clamp(1.7rem,3vw,2.2rem);margin-bottom:1rem}
h2 span {color:var(--accent);font:600 .93rem var(--mono);letter-spacing:0;margin-right:1rem}
h3 {font-size:1.13rem;line-height:1.4}
code,.estimate,.key,.axis {font-family:var(--mono);font-variant-numeric:tabular-nums}
code,.key,.axis {font-size:.82rem}
small {display:block;color:var(--muted);font-size:.88rem}
.hero {display:grid;grid-template-columns:1fr 16rem;gap:6%;align-items:center;padding:3.2rem 0 2.55rem}
.eyebrow,dt {color:var(--accent)}
.hero p {font-size:1.1rem;max-width:70ch;color:var(--muted)}
.status>div {display:flex;justify-content:space-between;align-items:center;
             padding:.65rem 0;border-bottom:1px solid var(--line)}
.status dt {color:var(--muted)}
.badge {display:inline-block;padding:.24rem .65rem;font-size:.81rem;font-weight:650;
        line-height:1.4;border-radius:5px}
.green {background:#d6f3e5;color:#00583f}
.red {background:#fbe2da;color:#8e3117}
.amber {background:#fff0cc;color:#774809}
.slate {background:#e5edf2;color:#314958}
.notice {border-left:4px solid currentColor;padding:.8rem 1rem}
section,footer {padding:2.35rem 0;border-top:1px solid var(--line);scroll-margin-top:1rem}
.paper,article,.sources li {background:white;border:1px solid var(--line);border-radius:12px}
.paper {padding:clamp(1rem,3.15vw,2.25rem);border-top:4px solid var(--accent)}
.paper+section {border-top:none}
.paper h2 {margin-bottom:.5rem}
.method {margin-top:1rem;color:var(--muted);font-size:.91rem}
.method strong,.interpretation p strong {color:var(--ink);margin-right:.35rem}
figcaption {margin:1.35rem 0 .82rem;flex-wrap:wrap;gap:.5rem 1.6rem;
            font-size:.89rem;color:var(--muted)}
figcaption span {display:flex;align-items:center;gap:.55rem}
.sample {position:relative;width:30px;height:2px;background:var(--accent)}
.sample:after,.point {content:"";position:absolute;width:11px;height:11px;top:50%;left:50%;
                      transform:translate(-50%,-50%);border-radius:50%;background:var(--accent)}
.null,.cut {height:1rem;border-left:2px solid #90a5a1}
.cut {border-left:2px dashed var(--orange)}
ol {padding:0;list-style:none}
li {scroll-margin-top:2rem}
li:target {outline:2px solid var(--orange);outline-offset:2px}
.contrast,.axis {display:grid;grid-template-columns:11rem 1fr 14rem 7rem;gap:1rem;align-items:center}
.contrast {min-height:4.25rem;border-top:1px solid var(--line)}
.contrast:last-child {border-bottom:1px solid var(--line)}
.label {padding:.6rem 0}
.key {font-weight:600;color:var(--accent)}
.track {position:relative;align-self:stretch;min-height:2rem;--bar:var(--accent);
        background:linear-gradient(to right,#fff4ef var(--neg),transparent var(--neg),
                                   transparent var(--cut),#edf8f3 var(--cut))}
.loss {--bar:#a8391d}
.unclear {--bar:#465b73}
.zero {position:absolute;inset:0 auto 0 var(--zero);border-left:2px solid #90a5a1}
.track:before,.track:after {position:absolute;content:"";inset:0 auto 0 var(--neg);
                            border-left:2px dashed var(--orange)}
.track:after {left:var(--cut)}
.range,.point {position:absolute;top:50%;z-index:1}
.range {height:3px;background:var(--bar);transform:translateY(-50%)}
.range:before,.range:after {content:"";position:absolute;left:0;top:-4px;
                            height:11px;border-left:2px solid var(--bar)}
.range:after {left:100%}
.point {background:var(--bar);box-shadow:0 0 0 2px #fff}
.estimate,.outcome {text-align:right}
.estimate {font-size:.94rem}
.estimate span {display:inline-block;font-size:.82rem;color:var(--muted)}
.axis div {grid-column:2;display:flex;justify-content:space-between;padding-top:.4rem;color:var(--muted)}
.sources,.reviews,.protocol,.routes {display:grid;gap:1rem;margin:1.4rem 0 .75rem}
.sources {grid-template-columns:repeat(auto-fit,minmax(min(17rem,100%),1fr))}
article,.sources li {padding:1.3rem}
.sources li {background:#f7faf8}
.sources .key {margin-right:.6rem}
article p,.sources p,#next p {margin:.8rem 0}
.protocol,.reviews {grid-template-columns:repeat(2,minmax(0,1fr));gap:1.5rem}
dd {margin-top:.3rem}
.status dd {margin:0}
.references {gap:.55rem;flex-wrap:wrap;color:var(--muted);font-size:.9rem}
.references a {font:600 .87rem var(--mono);padding:.25rem .4rem}
.reviews article {display:flex;flex-direction:column}
.reviews .references {margin-top:auto}
.lead {max-width:68ch;font-size:clamp(1.3rem,2.5vw,1.7rem);line-height:1.42}
.interpretation p,.interpretation .references {margin-top:1rem}
.interpretation small {margin-top:.8rem}
details {margin-top:1rem;border:1px solid var(--line);background:white;padding:1rem;border-radius:8px}
summary {cursor:pointer;font-weight:600}
summary:focus-visible {outline:3px solid #d77b31;outline-offset:4px}
footer h2 {font-size:1.5rem;margin:0}
.routes {grid-template-columns:repeat(4,minmax(0,1fr))}
@media(max-width:960px) {
  .contrast,.axis {grid-template-columns:9rem 1fr 9rem 7rem;gap:.7rem}
  .estimate span {display:block}
  .hero {gap:1.5rem;grid-template-columns:1fr 14rem}
}
@media(max-width:760px) {
  nav {gap:1rem;flex-wrap:wrap}
  .hero,.reviews,.protocol {grid-template-columns:1fr}
  .hero {padding:2rem 0}
  .routes {grid-template-columns:repeat(2,minmax(0,1fr))}
  .contrast {grid-template-columns:1fr auto;gap:.4rem;padding:.7rem 0}
  .track {grid-row:2;grid-column:1/-1;margin:0 6px}
  .outcome {grid-row:1;grid-column:2}
  .label {padding:0}
  .estimate {grid-row:3;grid-column:1/-1;text-align:center}
  .estimate span {display:inline}
  .axis {display:block}
}
@media print {
  body,header {background:white;color:black;font-size:10pt}
  .brand span {color:black}
  .wrap {width:100%}
  nav,footer a {display:none}
  .hero,section,.paper {padding:.8rem 0}
  article,.paper,.sources li {border:0}
  h2,h3 {break-after:avoid}
  article,li,.protocol>div {break-inside:avoid}
  .range,.point {print-color-adjust:exact}
}
"""
