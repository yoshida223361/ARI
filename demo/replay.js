"use strict";

// Offline replay. Only precomputed public fixtures are loaded, never a model.
const {records, injection} = window.ARI_REPLAY;
const studies = {
  sensors: {
    title: ["新しい補正法、", "どちらのバッチでも有効？"],
    question: "同じ温度を3手法で測ります。全条件で絶対誤差を0.2 °Cより大きく減らせるかを調べます。",
    hypothesis: "適応補正なら、どちらのバッチでも未補正と定数補正の両方に対して、誤差を0.2 °C超減らせる。",
    rival: "少なくとも一方のバッチでは、一定の値を引く定数補正で十分かもしれない。",
    falsifier: "1件でも区間全体が −0.2 °C を下回れば、全条件で改善するという仮説と矛盾する。",
    next: "別の標本で同じ比較をすると、定数補正に対する優劣は変わるだろうか？",
    verdict: "全条件で改善するという主張は支持できません。バッチBで定数補正と比べると、新手法の誤差はむしろ大きくなりました。",
    field: "絶対誤差の改善量",
    follow: "next",
  },
  materials: {
    title: ["湿度が高くても、", "塗膜は強度を上げる？"],
    question: "同じ板から切り出した試験片を組にして、塗膜の有無による引張強度の差を比較します。",
    hypothesis: "乾燥・高湿度の両方で、塗膜により引張強度が2 MPaを超えて増す。",
    rival: "湿度が高くなると塗膜の効果は小さくなるかもしれない。",
    falsifier: "いずれかの条件で明確に強度が下がれば、両条件での利点と矛盾する。",
    next: "別の板でも、2 MPaを超える差が両条件で観察されるだろうか？",
    verdict: "両条件で区間全体が基準の2 MPaを上回りました。今回の組について改善を支持します。",
    field: "引張強度の増加量",
  },
  astronomy: {
    title: ["風が強い夜でも、", "望遠鏡の追尾は正確になる？"],
    question: "静穏時と強風時で予測追尾と固定追尾を比較します。ここでは架空の外部解析結果を読み込みます。",
    hypothesis: "予測追尾は、両条件で平均の指向誤差を0.08秒角より大きく減らす。",
    rival: "不規則な突風があると効果が弱まるかもしれない。",
    falsifier: "片方でも区間全体が −0.08 秒角を下回れば、両条件で改善するという主張と矛盾する。",
    next: "別の観測群でも強風時の差は同じ方向になるだろうか？",
    verdict: "静穏時は改善を支持します。強風時は点推定が正でも、区間がゼロをまたぐため両条件での改善は保留です。",
    field: "指向誤差の改善量",
  },
  ecology: {
    title: ["定点で観察しても、", "歩いて探すのと", "同じ種類数を記録できる？"],
    question: "都市の3地点で集めた架空の観察メモから、記録が食い違う理由を検討します。",
    hypothesis: "時間が同じなら、定点観察と歩行調査で記録できる種類数は同程度だ。",
    rival: "障害物が視界を遮ると、定点で見つかる種類が減るかもしれない。",
    falsifier: "観察条件をそろえても定点観察の記録種数が少なければ、仮説に疑問が生じる。",
    next: "各地点で時間帯と天候をそろえると、手法による差は残るだろうか？",
    verdict: "記録が一致せず、時間帯や天候もそろっていません。出典ごとの見解を残し、全体の効果を判定しません。",
    field: "出典ごとの観察",
  },
};
studies.next = {
  ...studies.sensors,
  title: ["別の標本でも、", "同じ差が出る？"],
  question: "先行研究の比較条件と判定基準を固定し、各バッチで別の8組を調べます。",
  verdict: "未補正に対する改善は今回も見られました。定数補正との差は、どちらのバッチでも実用上の基準を超えると判断できません。",
  next: "別の標本を追加しても、定数補正との差は同じ傾向になるだろうか？",
  follow: "sensors",
};

const roleText = {
  paired: [
    "同じバッチ内の測定値に共通の誤差があり得る。各組が独立かを調べ、計画した対照をすべて比較する。",
    "区間は組同士の独立性を仮定しています。複数の比較を行うことへの補正はありません。",
    "入力から集計を再現できても、どのように測定対象を選んだかは検証できません。",
  ],
  estimates: [
    "区間が上流工程の不確実性を見落としているかもしれない。推定方法、対象の選び方、区間の作り方を原典で調べる。",
    "基準を共通に適用するには、条件ごとの推定値や区間の定義が比較可能である必要があります。",
    "照合できるのは渡された推定値です。上流の計算は再現できません。",
  ],
  synthesis: [
    "地点ごとに観察範囲と条件が違う可能性がある。すべての資料を同一の採用基準で点検する。",
    "資料ごとに手法が異なる可能性があります。立場をまとめて一つの効果とみなせません。",
    "予定した資料はそろいましたが、観察の原本は確認できていません。",
  ],
};
const labels = {
  batch_a: "バッチA", batch_b: "バッチB", raw: "未補正", offset: "定数補正", adaptive: "適応補正",
  dry: "乾燥", humid: "高湿度", untreated: "未処理", coated: "塗膜あり",
  calm: "静穏時", windy: "強風時", predictive: "予測追尾", fixed: "固定追尾",
  park: "公園", courtyard: "中庭", greenway: "緑道",
  supported: "改善", against: "悪化", inconclusive: "保留", mixed: "結果が混在",
  descriptive: "出典別に記述", supports: "支持", opposes: "反対", uncertain: "不明",
  improvement: "改善方向", deterioration: "悪化方向", unchanged: "差なし",
};
const sources = {
  park: "開けた公園では、夜明けの20分間に両手法とも9種を記録。調査は1日のみ。",
  courtyard: "定点で4種、同じ時間の歩行調査で7種。うち3種は壁の向こうにいた。",
  greenway: "定点観察は夜明け、歩行調査は雨上がり。時間帯も天候も異なる。",
};
const $ = id => document.getElementById(id);
const esc = value => String(value).replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[c]);
const fmt = (x, decimals = 4) => (x < 0 ? "−" : x > 0 ? "+" : "") +
  Number(Math.abs(x).toFixed(decimals)).toString();
const interval = c => `[${fmt(c.low)}, ${fmt(c.high)}]`;
const unit = d => d.unit === "arcsec" ? "秒角" : esc(d.unit);
const badge = key => `<span class="badge ${esc(key)}">${esc(labels[key])}</span>`;
let name = "sensors";
let step = 0;
let selected = "E1";
const current = () => records[name];
const intro = () => name === "sensors" && step < 2;
const cells = () => current().evidence.cells.filter(c => !intro() || c.baseline === "raw");

// One scale and one ordering across all five steps, including the initial partial view.
function plot() {
  const r = current(), d = r.study.design;
  const heading = `<div class="section-title"><h2>${esc(studies[name].field)}</h2>
    <span class="type">${d.kind === "paired" ? "対応のある比較" :
      d.kind === "estimates" ? "外部推定値" : "観察記録"}</span></div>`;
  if (d.kind === "synthesis") {
    $("plot").innerHTML = heading + `<p class="caption">各地点の記録を選択すると原文を確認できます。</p>
      <div class="cards">${cells().map(c => `
      <button class="source-card" type="button" data-cell="${esc(c.id)}" aria-pressed="${c.id === selected}">
        <span><b class="id">${esc(c.id)}</b>${labels[c.source]} ${badge(c.stance)}</span>
        <span>${sources[c.source]}</span>
      </button>`).join("")}</div>`;
    return;
  }
  const bound = Math.max(d.threshold, ...r.evidence.cells.flatMap(c => [c.high, -c.low]));
  const span = Math.ceil(bound * 10) / 10 || 1;
  const x = v => 50 + 46 * v / span;
  const bars = cells().map(c => `
    <button type="button" data-cell="${esc(c.id)}" aria-pressed="${c.id === selected}"
        class="effect ${esc(c.outcome)}" aria-label="${esc(c.id)} ${labels[c.stratum]}、${labels[c.baseline]}との比較、${fmt(c.estimate)} ${unit(d)}、区間 ${interval(c)}、${labels[c.outcome]}。根拠を選択">
      <span class="pair"><b class="id">${esc(c.id)}</b><span>${labels[c.stratum]}<small>対 ${labels[c.baseline]}</small></span></span>
      <span class="rail" aria-hidden="true">
        <i class="range" style="left:${x(c.low)}%;width:${x(c.high)-x(c.low)}%"></i>
        <i class="dot" style="left:${x(c.estimate)}%"></i>
      </span>
      <span class="number">${fmt(c.estimate)}<small>${interval(c)}</small></span>
      ${badge(c.outcome)}
    </button>`).join("");
  $("plot").innerHTML = heading + `
    <p class="caption">右ほど${labels[d.candidate]}が有利です。単位は${unit(d)}です。</p>
    <div class="key"><span><i class="whisker"></i>平均差と${d.kind === "paired" ? "95%区間" : "報告された90%区間"}</span>
      <span><i class="margin"></i>判定基準 ±${d.threshold}</span></div>
    <div class="forest" style="--neg:${x(-d.threshold)}%;--pos:${x(d.threshold)}%">
      ${bars}
      <div class="axis" aria-hidden="true"><span>−${span}</span><span>0</span><span>+${span}</span></div>
    </div>
    ${intro() ? `<p class="hint">未補正との2比較を表示中。定数補正との2比較は次の工程で開きます。</p>` : ""}
    <p class="footnote">${d.kind === "paired" ?
      "組単位で2,000回再標本化した探索的な区間です。多重比較は未補正です。" :
      "架空の外部解析によるWelch区間です。ARIは元の推定を再実行していません。"}</p>
    <a class="text-link" href="#trace">選択中の ${esc(selected)} の根拠をたどる ↓</a>`;
}

function guide(focus = false) {
  const r = current(), info = studies[name];
  const e = r.evidence;
  if (name !== "sensors") {
    $("guide").innerHTML = `
      <div class="eyebrow">総合判定</div><h2 id="guide-title" tabindex="-1">${labels[e.finding]}</h2>
      <p>${info.verdict}</p><p class="note">査読区分は探索限定です。実データでの有効性を保証しません。</p>
      <a href="#trace" class="primary">入力からたどる ↓</a>`;
    return;
  }
  const [a, , b, loss] = e.cells;
  const injectionId = injection.alteredClaim;
  const steps = [
    ["未補正より正確です", `<p>誤差はバッチAで ${fmt(a.estimate).slice(1)} °C、Bで ${fmt(b.estimate).slice(1)} °C 減りました。新手法を採用しますか？</p>`, "総括案を読む"],
    ["この総括は正しい？", `<p class="note">回帰テスト用に挿入した誤文です。実際のAIの回答ではありません。</p>
      <blockquote lang="en">${esc(injection.summary)}</blockquote>
      <p>「4比較すべてで改善した」<br>引用　${injection.citations.map(esc).join("・")}</p>`, "残りの2比較を開く"],
    ["定数補正と比べると？", `<p>バッチBのE4では、誤差が平均 <strong>${fmt(-loss.estimate).slice(1)} °C 増加</strong>しました。区間全体も −0.2 °C を下回ります。</p>
      <p class="note">別の実モデル試験の記録では、小型AIがこの悪化を「改善幅が小さい」と誤読しました（要旨）。</p>`, "総括案を検査する"],
    ["全件改善の主張を拒否", `<div class="compare">
      <div><b>旧版</b><span>引用IDは4件とも存在<br>誤文が通過</span></div>
      <div><b>改良版</b><span>全件改善の文とE4が矛盾<br>誤文を拒否</span></div>
      </div><p class="note">別の試験で、構造化主張 ${esc(injectionId)} の方向を「改善」に変えた場合も不一致を検出しました。</p>`, "根拠からまとめ直す"],
    ["全条件での採用は保留", `<p>${info.verdict}</p><p class="note">次の問い　${info.next}</p>`, "別の標本で検証する"],
  ];
  const [title, body, action] = steps[step];
  $("guide").innerHTML = `
    <div class="eyebrow">記録の再生 <span>0${step+1} / 05</span></div>
    <div class="progress" aria-hidden="true">${steps.map((_, i) => `<i class="${i<=step?"active":""}"></i>`).join("")}</div>
    <h2 tabindex="-1" id="guide-title">${title}</h2>${body}
    <div class="actions">
      ${step ? '<button id="back" type="button" aria-label="前の工程に戻る">←</button>' : ""}
      <button class="primary" id="advance" type="button">${action} →</button>
    </div>`;
  if (focus) $("guide-title").focus({preventScroll:true});
}

// Recompute only the descriptive mean from the displayed CSV rows.
// The intervals and decisions come from the verified Python run.
function pairedTrace(record, c) {
  const d = record.study.design;
  const rows = record.rows.filter(row => row.stratum === c.stratum);
  const columns = d.direction === "lower" ? [c.baseline, d.candidate] : [d.candidate, c.baseline];
  const differences = rows.map(row => Number(row[columns[0]]) - Number(row[columns[1]]));
  const mean = differences.reduce((sum,n) => sum + n, 0) / rows.length;
  const agrees = rows.length === c.n && Math.abs(c.estimate - mean) < 1e-10;
  return `<div class="trace-flow">
    <div><small>同じ条件の測定</small><b>${rows.length} 組</b></div>
    <span>→</span>
    <div><small>各組の差</small><b>${labels[columns[0]]} − ${labels[columns[1]]}</b></div>
    <span>→</span>
    <div><small>差の平均</small><b class="result">${fmt(mean)} ${unit(d)}</b></div>
    <span>→</span>
    <div><small>保存値との照合</small><b id="match">${agrees ? "一致" : "不一致"}</b></div>
  </div>
  <details class="inside" id="rows">
    <summary>全${rows.length}組の測定値と差を見る</summary>
    <div class="table-scroll">
    <table>
      <caption>${esc(record.input)}　${labels[c.stratum]}の${d.direction === "lower" ? "絶対誤差" : "引張強度"}（${unit(d)}）</caption>
      <thead><tr><th scope="col">ID</th><th scope="col">${labels[columns[0]]}</th><th scope="col">${labels[columns[1]]}</th><th scope="col">差</th></tr></thead>
      <tbody>${rows.map((row,i) => `<tr><th scope="row">${esc(row.id)}</th><td>${esc(row[columns[0]])}</td><td>${esc(row[columns[1]])}</td>
      <td>${fmt(differences[i])}</td></tr>`).join("")}</tbody>
      <tfoot><tr><th scope="row" colspan="3">差の平均</th><td>${fmt(mean)}</td></tr></tfoot>
    </table></div>
    <p class="footnote">平均のみブラウザで再計算しています。一致の許容差は絶対値で10⁻¹⁰未満です。区間は保存値を使います。</p>
  </details>`;
}

function trace() {
  const r = current(), d = r.study.design;
  const c = r.evidence.cells.find(c => c.id === selected);
  const item = r.claims.find(s => s.evidence_ids.includes(c.id));
  const qualitative = d.kind === "synthesis";
  const input = d.kind === "paired" ? pairedTrace(r,c) :
    d.kind === "estimates" ?
    `<p>入力は固定追尾から予測追尾を引いた平均誤差の差です。原観測値は含まれません。</p>
      <pre>${esc(JSON.stringify(r.rows.find(row => row.stratum === c.stratum), null, 2))}</pre>` :
    `<p>${sources[c.source]}</p><blockquote lang="en">${esc(c.summary)}</blockquote>
      <p class="footnote">地点別の要約と立場をそのまま記録します。多数決による結論は出しません。</p>`;
  const title = qualitative ? labels[c.source] : `${labels[c.stratum]}・${labels[c.baseline]}と比較`;
  const description = qualitative ? "入力資料の立場を照合" :
    `点推定は${labels[item.direction]}。区間 ${interval(c)} ${unit(d)} は${
      c.outcome === "supported" ? "正の基準を上回ります" : c.outcome === "against" ?
      "負の基準を下回ります" : "どちらの基準も完全には超えていません"}。`;
  $("trace").innerHTML = `
    <div class="section-title"><h2>入力と根拠</h2>
      <div class="choices" role="group" aria-label="根拠を選択">
        ${cells().map(cell => `<button type="button" data-cell="${esc(cell.id)}" aria-pressed="${selected === cell.id}">${esc(cell.id)}</button>`).join("")}
      </div>
    </div>
    <h3><b class="id">${esc(c.id)}</b>${title} ${badge(c.outcome || c.stance)}</h3>
    ${input}
    <details class="inside">
      <summary>主張 ${esc(item.claim_id)} と根拠 ${esc(c.id)} の対応を見る</summary>
      <p>${description}</p>
      <pre>${esc(JSON.stringify(item, null, 2))}</pre>
      <p class="footnote">表示は丸めています。照合には丸める前の値を使います。構造の一致だけで、原典や因果関係の妥当性は保証できません。</p>
    </details>`;
}

function processRecord() {
  const r = current(), info = studies[name];
  const [plan, methods, replay] = roleText[r.study.design.kind];
  const terminal = name !== "sensors" || step === 4;
  const verdict = `<div class="verdict">
    <div class="eyebrow">総合判定・${labels[r.evidence.finding]}</div>
    <h3>${info.verdict}</h3>
    <p>両査読とも探索限定（${esc(r.decision)}）です。この例では採用や独立再現の認定は行いません。</p>
    <details class="inside"><summary>照合済みの集計文と総括担当の原文</summary>
    <h4>構造化主張から生成した集計</h4><p lang="en">${esc(r.conclusion)}</p>
    <h4>定型の総括と次の問い（自由記述の意味は未検証）</h4>
    <p lang="en">${esc(r.synthesis.summary)} ${esc(r.synthesis.limitation)} ${esc(r.synthesis.next_question)}</p>
    </details>
    <h4>次の検証課題</h4><p>${info.next}</p>
    ${info.follow ? `<button class="secondary" data-study="${info.follow}" type="button">${name === "next" ? "前の標本に戻る ←" : "派生研究の記録を開く →"}</button>` : ""}
    ${r.parent ? `<p class="footnote">引き継ぎ元　${esc(r.parent.id)}。入力ファイルの違いだけで独立追試とは判断できません。</p>` : ""}
    </div>`;
  $("process").innerHTML = `
    <h2>研究計画と査読</h2>
    <p class="caption">計画はサンプルに固定されています。各担当の説明は、保存した定型文の日本語要約です。</p>
    <div class="workflow">
      <article class="panel">
        <h3>計画に含まれる3つの問い</h3>
        <dl>${[["仮説",info.hypothesis],["対立仮説",info.rival],["反証条件",info.falsifier]].map(
          ([k,v])=>`<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>
        <details class="inside"><summary>固定した計画の原文</summary><pre>${esc(JSON.stringify(r.study,null,2))}</pre></details>
      </article>
      <article class="panel">
        <h3>立案と2つの査読</h3>
        <dl><dt>立案担当</dt><dd>${plan}</dd>
          <dt>方法の査読</dt><dd>${methods}</dd>
          <dt>再現性の査読</dt><dd>${replay}</dd></dl>
        <details class="inside"><summary>各担当の回答原文</summary>
          <pre>${esc(JSON.stringify({planner:r.plan,...r.reviews},null,2))}</pre>
        </details>
      </article>
    </div>
    ${terminal ? verdict : '<button type="button" class="secondary" id="jump">総合判定まで進む →</button>'}
    <details class="provenance"><summary>研究ID・入力と記録の照合情報</summary>
      <dl><dt>研究ID</dt><dd>${esc(r.id)}</dd>
      <dt>入力　${esc(r.input)}</dt><dd>${esc(r.data_sha256)}</dd>
      <dt>記録の照合値（seal）</dt><dd>${esc(r.seal)}</dd></dl>
    </details>`;
}

function moreLink(href) {
  if (typeof href !== "string" || !/^\.\.\/docs\/[a-zA-Z0-9-]+\.md$/.test(href)) return "";
  // Pages serves only the five browser assets. The offline copy includes docs/.
  const local = window.location.protocol === "file:";
  const url = local ? href : `${$("repository").href}/blob/main/${href.slice(3)}`;
  return `<a class="text-link" href="${esc(url)}">詳しい記録（${local ? "Markdown" : "GitHub"}） →</a>`;
}

function modelComparison(models) {
  const {total, rows} = models;
  const score = correct => `<td><b>${(100 * correct / total).toFixed(1)}%</b>
    <small>${esc(correct)} / ${esc(total)}</small></td>`;
  return `<article class="panel model-comparison">
    <div>
      <h3>${esc(models.title)}</h3>
      <p class="caption">${esc(models.description)}</p>
    </div>
    <div class="model-scores">
      <table>
        <caption class="sr">実モデルの最終評価　正答率と正答数</caption>
        <thead><tr><th scope="col">モデル</th><th scope="col">A 単独</th>
          <th scope="col">C 4役</th><th scope="col">差<span>（C−A）</span></th></tr></thead>
        <tbody>${rows.map(row => `<tr>
          <th scope="row">${esc(row.label)}<small>${esc(row.size)}</small></th>
          ${score(row.A)}${score(row.C)}
          <td><b>${(100 * (row.C - row.A) / total).toFixed(1).replace("-", "−")}</b>
            <small>ポイント</small></td>
        </tr>`).join("")}</tbody>
      </table>
      <p class="footnote">${esc(models.sample)}</p>
    </div>
    <div>
      <p><strong>${esc(models.finding)}</strong></p>
      <p class="footnote">${esc(models.note)}</p>${moreLink(models.href)}
    </div>
  </article>`;
}

function experimentResults() {
  const {models, benchmark, improvement} = window.ARI_RESULTS ?? {};
  const empty = '<p class="caption">この再生ファイルには測定結果が収録されていません。</p>';
  $("benchmark").innerHTML = "<h2>比較実験</h2>" + (models ? modelComparison(models) : "") + (benchmark ? `
    <article class="panel">
      <h3>${esc(benchmark.title)}</h3>
      <p class="caption">${esc(benchmark.unit)}　/　件数と分母</p>
      <ul class="score-list">${benchmark.rows.map(row => {
        const valid = Number.isInteger(row.correct) && Number.isInteger(row.total) &&
          row.total > 0 && row.correct >= 0 && row.correct <= row.total;
        const percent = valid ? 100 * row.correct / row.total : 0;
        return `<li><span>${esc(row.label)}</span>
          <span class="meter" aria-hidden="true"><i style="width:${percent}%"></i></span>
          <b>${valid ? percent.toFixed(1)+"%" : "—"}</b>
          <small>${valid ? row.correct+" / "+row.total : "算出不可"}</small></li>`;
      }).join("")}</ul>
      <p class="footnote">${esc(benchmark.note)}</p>${moreLink(benchmark.href)}
    </article>` : empty);
  $("improvement").innerHTML = "<h2>改善履歴</h2>" + (improvement ? `
    <article class="panel"><h3>${esc(improvement.title)}</h3>
      <ol class="history">${improvement.steps.map(item =>
        `<li><b>${esc(item.label)}</b><p>${esc(item.detail)}</p></li>`).join("")}</ol>
      <p class="footnote">${esc(improvement.note)}</p>${moreLink(improvement.href)}
    </article>` : empty);
}

function draw(focus = false) {
  $("title").innerHTML = studies[name].title.map(part => "<span>"+esc(part)+"</span>").join("");
  $("question").textContent = studies[name].question;
  plot();
  guide(focus);
  trace();
  processRecord();
}

function chooseStudy(key, scroll) {
  name = key;
  step = 0;
  selected = "E1";
  $("study").value = key;
  draw();
  $("announce").textContent = studies[key].title.join("");
  if (scroll) {
    $("title").focus({preventScroll:true});
    window.scrollTo(0,0);
  }
}

function move(target) {
  step = target;
  selected = step >= 2 ? "E4" : "E1";
  draw(true);
  $("announce").textContent = `工程 ${step+1} / 5　${$("guide-title").textContent}`;
  const side = $("guide").getBoundingClientRect();
  if (innerWidth < 877 || side.bottom > innerHeight || side.top < 0) {
    $("guide").scrollIntoView({block:"start"});
  }
}

$("study").addEventListener("change", event => chooseStudy(event.target.value, false));
document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.cell) {
    const container = button.closest("section");
    selected = button.dataset.cell;
    plot();
    trace();
    container.querySelector(`[data-cell="${selected}"]`).focus({preventScroll:true});
    $("announce").textContent = `根拠 ${selected} を選択。入力と根拠の欄を更新しました。`;
  } else if (button.dataset.study) {
    chooseStudy(button.dataset.study, true);
  } else if (button.id === "advance") {
    if (step === 4) chooseStudy("next", true);
    else move(step + 1);
  } else if (button.id === "back") {
    move(step - 1);
  } else if (button.id === "jump") {
    move(4);
  }
});

draw();
experimentResults();
