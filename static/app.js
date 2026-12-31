/* MAT-EYE 화면 — /api/snapshot 을 30초마다 읽어 지도 · 패널 · 소식을 다시 그린다 */
"use strict";
const POLL_MS = 30000;
const HUB = { x: 1560, y: 255 };
const NS = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);
let SNAP = null, prevVals = {}, nextAt = 0, firstDraw = true;

/* ---------- 화면 맞춤: 1880×900 화면을 창 크기에 맞게 ---------- */
function fit() {
  const s = Math.min(innerWidth / 1880, innerHeight / 900);
  const st = $("stage");
  st.style.transform = `scale(${s})`;
  st.style.left = (innerWidth - 1880 * s) / 2 + "px";
  st.style.top = (innerHeight - 900 * s) / 2 + "px";
  // 답 카드(찾기 결과)는 축소된 만큼 글자를 되돌려 키운다 — 실제 글자 크기를 약 15px 이상으로(최대 1.4배)
  const ans = $("answer"); if (ans) ans.style.setProperty("--ui", Math.min(1.4, Math.max(1, 0.9 / s)).toFixed(3));
}
addEventListener("resize", fit); fit();

/* ---------- 숫자 모양 ---------- */
const fmt = (v) => v == null ? "–" : Math.abs(v) >= 1000 ? v.toLocaleString("ko-KR", { maximumFractionDigits: 0 })
  : Math.abs(v) >= 100 ? v.toLocaleString("ko-KR", { maximumFractionDigits: 1 }) : v.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
const arrow = (c) => c == null ? "" : (c >= 0 ? "▲" : "▼") + Math.abs(c).toFixed(1) + "%";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[m]));
const STL = { alert: "경계", watch: "주의", normal: "정상", down: "하락", verify: "확인 필요", none: "값 없음", nodata: "판정 불가", partial: "일부 미확인", info: "수급 참고" };
const hhmm = (s) => (s || "").slice(11, 16);

function svg(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
function clear(id) { const e = $(id); while (e.firstChild) e.removeChild(e.firstChild); return e; }
function toast(msg) { const t = $("toast"); t.textContent = msg; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = "none", 3500); }

/* ---------- 지도 ---------- */
function curve(x, y) { // 산지 → 김해 곡선
  const mx = (x + HUB.x) / 2, my = Math.min(y, HUB.y) - Math.min(160, Math.abs(HUB.x - x) / 4);
  return `M${x} ${y} Q${mx} ${my} ${HUB.x} ${HUB.y}`;
}
function indLine(ind) {
  if (!ind) return { t: "값 없음", c: "st-none" };
  if (ind.value == null) return { t: `${ind.short} 값 없음`, c: "st-none" };
  const verify = ind.status === "verify" ? " · 확인 필요" : "";
  return { t: `${ind.short} ${fmt(ind.value)} ${ind.unit} ${arrow(ind.change)} 월${verify}`, c: "st-" + ind.status, sample: ind.sample };
}
/* ---------- 출처 표시: 지표마다 「어디서 · 언제 값인지」 + 원본 바로가기 ---------- */
function srcLabel(i) { return i ? `${i.source || "출처 미등록"}${i.asof ? " · 기준 " + i.asof : ""}` : ""; }
function srcTip(i) { return i ? [`출처: ${i.source || "미등록"}`, i.src_how || "", i.asof ? "값 기준: " + i.asof : "", i.src_url ? "클릭하면 원본 사이트가 열립니다" : ""].filter(Boolean).join(String.fromCharCode(10)) : ""; }
function srcHTML(i, by) {
  if (!i) return "";
  const link = (x) => x.src_url ? `<a class="srcl" href="${esc(x.src_url)}" target="_blank" rel="noopener">${esc(x.source || "원본")} ↗</a>` : `<span>${esc(x.source || "출처 미등록")}</span>`;
  // 계산값(CNY/KRW 등)은 재료 지표의 원본을 같이 건다
  const parts = (i.src_parts || []).map((id) => by && by[id]).filter(Boolean);
  const main = parts.length ? `${esc(i.src_how)} — ${parts.map(link).join(" · ")}` : `${link(i)} <span class="mut">${esc(i.src_how || "")}</span>`;
  return `<span class="srcb">출처</span> ${main}${i.asof ? ` <span class="mut">· 값 기준 ${esc(i.asof)}</span>` : ""}`;
}
function openSrc(i) { if (i && i.src_url) window.open(i.src_url, "_blank", "noopener"); }
function drawMap(s) {
  const by = Object.fromEntries(s.indicators.map((i) => [i.id, i]));
  const flows = clear("flows"), nodes = clear("nodes"), labels = clear("labels"), box = clear("box"), ex = clear("expoLayer");
  const all = [...s.map.nodes, { ...s.map.box.node, inds: s.map.box.inds, id: "box" }];

  all.forEach((n, k) => {
    const worst = n.inds.map((i) => by[i]?.status).includes("alert") ? "#ff6b5b" : "#f2a04a";
    const d = curve(n.x, n.y);
    svg("path", { d, class: "flow", stroke: worst, "stroke-opacity": ".75", style: `animation-duration:${1 + (k % 4) * .3}s` }, flows);
    // 김해로 흘러가는 빛 알갱이
    const p = svg("circle", { r: 3.2, fill: "#fff", style: "filter:drop-shadow(0 0 5px #4fe3ff)" }, flows);
    svg("animateMotion", { dur: `${3 + (k % 5) * .7}s`, repeatCount: "indefinite", path: d, begin: `${(k * .37) % 3}s` }, p);
    // 노드 + 맥박
    const ring = svg("circle", { cx: n.x, cy: n.y, r: 6, fill: "none", stroke: worst, "stroke-width": 2 }, nodes);
    svg("animate", { attributeName: "r", values: "6;20", dur: "2.4s", begin: `${(k * .29) % 2.4}s`, repeatCount: "indefinite" }, ring);
    svg("animate", { attributeName: "opacity", values: "1;0", dur: "2.4s", begin: `${(k * .29) % 2.4}s`, repeatCount: "indefinite" }, ring);
    svg("circle", { cx: n.x, cy: n.y, r: 6, fill: "#ffb25e", stroke: "#04121f", "stroke-width": 2 }, nodes);
  });

  s.map.nodes.forEach((n) => {
    svg("text", { x: n.lx, y: n.ly, class: "lab t" }, labels, n.title);
    const lines = n.inds.length ? n.inds.map((i) => indLine(by[i])) : [{ t: n.text || "", c: "st-normal" }];
    lines.forEach((ln, j) => {
      const t = svg("text", { x: n.lx, y: n.ly + 18 * (j + 1), class: "lab v src-hover " + ln.c }, labels, ln.t);
      const ind = by[n.inds[j]];
      if (ind) { svg("title", {}, t, srcTip(ind)); t.addEventListener("click", () => openSrc(ind)); }
      if (ln.sample) svg("tspan", { class: "smp", dx: 4 }, t, "예");
      flashIfChanged(t, n.inds[j]);
    });
  });

  // 중국 거래소 상자 — 아래 패널 · 본사 카드와 같은 모양(깎인 모서리 · 옅은 테두리 빛 · 모서리 표식 · 작은 영문 머리)
  // (2026-12-31 정혁 msg_ba5592e8: 「뜬금없이 튀는 디자인, 전체 화면에 맞게」) 옛 코드 docs/before_box/app.js
  const b = s.map.box, W = 262, RH = 17.5, top = 48, h = top + RH * b.inds.length + 8, C = 14;
  const gb = svg("g", { transform: `translate(${b.x},${b.y})` }, box);
  const defs = svg("defs", {}, gb);
  const gf = svg("filter", { id: "boxGlow", x: "-20%", y: "-20%", width: "140%", height: "140%" }, defs);
  svg("feDropShadow", { dx: 0, dy: 0, stdDeviation: 8, "flood-color": "#4fe3ff", "flood-opacity": ".18" }, gf);
  const shape = `M${C} 0H${W}V${h - C}L${W - C} ${h}H0V${C}Z`;
  svg("path", { d: shape, fill: "rgba(6,28,48,.84)", stroke: "#4fe3ff", "stroke-opacity": ".45", filter: "url(#boxGlow)" }, gb);
  // 모서리 표식(본사 카드와 같은 것)
  svg("path", { d: `M${W - 12} 0h12v12 M0 ${h - 12}v12h12`, fill: "none", stroke: "#4fe3ff", "stroke-width": 2 }, gb);
  // 위쪽을 오가는 빛줄(아래 패널과 같은 것)
  const bar = svg("rect", { x: C, width: 50, height: 2.5, fill: "#4fe3ff", style: "filter:drop-shadow(0 0 5px #4fe3ff)" }, gb);
  svg("animate", { attributeName: "x", values: `${C};${W - 50};${C}`, dur: "4s", repeatCount: "indefinite" }, bar);
  // 머리: 작은 영문 표식 + 제목
  svg("text", { x: 14, y: 20, "font-family": "Bahnschrift,Malgun Gothic", "font-size": 10.5, "font-weight": 800, fill: "#4fe3ff", "letter-spacing": 2 }, gb, "CN EXCHANGE");
  svg("text", { x: W - 12, y: 20, "font-family": "Consolas,monospace", "font-size": 10, fill: "#7fd9f5", "text-anchor": "end", "letter-spacing": 1 }, gb, "CNY/t · 월 · 수기");
  svg("text", { x: 14, y: 39, "font-size": 15, "font-weight": 900, fill: "#e9fbff", style: "text-shadow:0 0 10px rgba(79,227,255,.35)" }, gb, b.title);
  svg("path", { d: `M14 ${top - 4}H${W - 12}`, stroke: "#14405c" }, gb);
  b.inds.forEach((id, j) => {
    const i = by[id] || {}, y = top + 14 + RH * j;
    if (j) svg("path", { d: `M14 ${y - 13}H${W - 12}`, stroke: "#0f3049", "stroke-dasharray": "2 3" }, gb);
    const row = svg("g", { class: "src-hover" }, gb);
    svg("text", { x: 14, y, "font-size": 12.5, "font-weight": 700, fill: "#b9dcec" }, row, i.short || id);
    svg("text", { x: 168, y, "font-family": "Bahnschrift,Consolas,monospace", "font-size": 13, "font-weight": 700, fill: "#e4f7ff", "text-anchor": "end" }, row, fmt(i.value));
    const t = svg("text", { x: W - 12, y, "font-family": "Bahnschrift,Consolas,monospace", "font-size": 12.5, "font-weight": 700, "text-anchor": "end", class: "st-" + (i.status || "none") }, row, arrow(i.change) + (i.sample ? " 예" : ""));
    if (by[id]) { svg("title", {}, row, srcTip(i)); row.addEventListener("click", () => openSrc(i)); }
    flashIfChanged(t, id);
  });

  // 전시회 개최지
  s.map.expo.forEach((e) => {
    const r = svg("rect", { x: e.x - 4.5, y: e.y - 4.5, width: 9, height: 9, fill: "none", stroke: "#9fd8ff", "stroke-width": 1.5, transform: `rotate(45 ${e.x} ${e.y})` }, ex);
    svg("animate", { attributeName: "stroke-opacity", values: "1;.2;1", dur: "2s", repeatCount: "indefinite" }, r);
    // 이름이 점에서 멀면 가는 안내선으로 잇는다
    if (Math.hypot(e.lx - e.x, e.ly - e.y) > 40) svg("path", { d: `M${e.x - 5} ${e.y - 5} L${e.lx + 60} ${e.ly + 5}`, stroke: "#9fd8ff", "stroke-opacity": ".5", "stroke-width": 1, fill: "none" }, ex);
    svg("text", { x: e.lx, y: e.ly, "font-size": 14, "font-weight": 700, fill: "#bfe6ff", class: "lab" }, ex, e.name);
  });

  // 환율 · 추적 상태
  const u = by.usdkrw, c = by.cnykrw;
  $("fx1").textContent = `환율 USD/KRW ${fmt(u?.value)} ${arrow(u?.change)}`;
  $("fx2").textContent = `CNY/KRW ${fmt(c?.value)} · ${u?.stale ? "지연" : "실시간"}`;
  $("fx3").textContent = `출처 ${u?.source || "–"} ↗${u?.asof ? " · 기준 " + u.asof.slice(5) : ""}`;
  [["fx1", u], ["fx2", c], ["fx3", u]].forEach(([id, x]) => { const e = $(id); e.querySelectorAll("title").forEach((t) => t.remove()); svg("title", {}, e, srcTip(x)); });
  $("fx3").onclick = () => openSrc(u); $("fx1").onclick = () => ask("환율"); $("fx2").onclick = () => ask("환율");
  const vis = s.indicators.filter((i) => !i.hidden);
  $("trk1").textContent = `TRACK ${vis.length} · ALERT ${vis.filter((i) => i.status === "alert").length}`;
  $("trk2").textContent = `SCAN ${s.stats.sources_ok} / ${s.stats.sources_total} OK`;
}
function flashIfChanged(el, id) {
  if (!id || !SNAP) return;
  const v = SNAP.indicators.find((i) => i.id === id)?.value;
  if (!firstDraw && prevVals[id] !== undefined && prevVals[id] !== v) { el.classList.add("flash"); }
}

/* ---------- 패널 ---------- */
function drawPanels(s) {
  const vis = s.indicators.filter((i) => !i.hidden);
  const alerts = vis.filter((i) => i.status === "alert");
  countTo("kTrack", vis.length);
  $("kTrackE").textContent = `자동 ${vis.filter((i) => i.auto).length} · 수기 ${vis.filter((i) => !i.auto).length}`;
  countTo("kAlert", alerts.length);
  $("kAlertE").textContent = alerts.map((i) => i.short).join("·") || "없음";
  countTo("kToday", s.stats.today);
  $("kTodayE").textContent = "마지막 " + hhmm(s.updated);

  const ranked = vis.filter((i) => i.change != null).sort((a, b) => b.change - a.change);
  bars("mBars", ranked.map((i) => ({ h: Math.min(100, 8 + Math.abs(i.change) * 9), c: colorOf(i.status), t: `${i.short} ${arrow(i.change)}` })));
  $("mRow").innerHTML = `<span><span class="g">■</span> 자동(15분 지연) ${vis.filter((i) => i.auto).length}</span><span><span class="o">■</span> 수기 ${vis.filter((i) => !i.auto).length}</span><span class="mut">판정 불가 ${vis.filter((i) => ["verify", "none", "nodata"].includes(i.status)).length}</span>`;
  const movers = vis.filter((i) => ["alert", "watch", "down"].includes(i.status)).sort((a, b) => Math.abs(b.change) - Math.abs(a.change)).slice(0, 6);
  $("mTags").innerHTML = movers.map((i) => `<span class="${i.status}">${esc(i.short)} ${arrow(i.change)}</span>`).join("");

  const P = s.parts, big = P.filter((p) => p.status === "alert"), nego = P.filter((p) => p.nego);
  countTo("kParts", P.length);
  countTo("kBig", big.length); $("kBigE").textContent = big.map((p) => p.name.split("·")[0]).join(" · ") || "없음";
  countTo("kNego", nego.length); $("kNegoE").textContent = nego.length ? "시세↓ 인하 요청 가능" : "없음";
  $("iPill").textContent = `◐ 검토 대기 ${P.filter((p) => ["alert", "watch"].includes(p.status) || p.nego).length}`;
  const maxScore = Math.max(1, ...P.map((p) => p.score));
  bars("iBars", [...P].sort((a, b) => b.score - a.score).map((p) => ({ h: 8 + (p.score / maxScore) * 92, c: colorOf(p.status), t: `${p.name} ${p.reason}` })));
  $("iTags").innerHTML = P.map((p) => `<span class="${p.status}" title="${esc(p.reason + (p.action ? " → " + p.action.title + ": " + p.action.text : ""))}">${esc(p.chip)}</span>`).join("");

  // 전시회 · 소식
  // 전시회: 휴롬 영향 1위는 하늘색 카드, 나머지는 영향 큰 순
  const te = s.expo[0], tx = $("topExpo");
  if (te) {
    if (te.url) tx.href = te.url; else tx.removeAttribute("href");
    tx.title = `${te.name} · ${te.start} · ${te.city} · 영향 점수 ${te.score}`;
    tx.innerHTML = `<div class="lb">◆ 전시회 영향 1위 · D-${te.dday} · ${esc(te.city)}</div><div class="tt">${esc(te.name)} <span style="font-weight:400;font-size:12px">${esc(te.start)}</span></div><div class="wy">왜: ${esc((te.why || []).join(" · "))}</div>`;
    tx.style.display = "block";
  } else tx.style.display = "none";
  $("expoList").innerHTML = s.expo.slice(1, 4).map((e) => `<div class="nw"><span class="imp imp-${e.impact}">${e.impact === "high" ? "영향 큼" : "주의"}</span><b style="color:#9fd8ff">D-${e.dday}</b> ${e.url ? `<a href="${esc(e.url)}" target="_blank" title="왜: ${esc((e.why || []).join(" · "))}">${esc(e.name)}</a>` : esc(e.name)}${e.check ? " ⚠" : ""}</div>`).join("") || `<div class="mut">다른 전시회 없음</div>`;
  // 휴롬 영향 1위 소식은 주황 카드로, 나머지는 영향 큰 순으로
  const top = s.news[0], tn = $("topNews");
  if (top) {
    tn.href = top.link; tn.title = `${top.title} — ${top.press} ${top.at} · 영향 점수 ${top.score}`;
    tn.innerHTML = `<div class="lb">★ 휴롬 영향 1위 · ${esc(top.cat)} · ${esc(top.press)} ${esc(top.at)}</div><div class="tt">${esc(top.title)}</div><div class="wy">왜: ${esc((top.why || []).join(" · "))}</div>`;
    tn.style.display = "block";
  } else tn.style.display = "none";
  $("newsList").innerHTML = s.news.slice(1, 4).map((n) => `<div class="nw"><span class="imp imp-${n.impact}">${n.impact === "high" ? "영향 큼" : "주의"}</span><a href="${esc(n.link)}" target="_blank" title="${esc(n.title)} — ${esc(n.press)} ${esc(n.at)} · 왜: ${esc((n.why || []).join(" · "))}">${esc(n.title)}</a></div>`).join("") || `<div class="mut">소식 없음(연결 확인)</div>`;
  $("newsPill").textContent = `● 최근 7일 소식 ${s.news.length}`;
  const cats = {}; s.news.forEach((n) => cats[n.cat] = (cats[n.cat] || 0) + 1);
  $("newsTags").innerHTML = Object.entries(cats).map(([k, v]) => `<span style="border-color:#285a73;color:#9fd8ff">${esc(k)} ${v}</span>`).join("");
  $("ticker").innerHTML = s.news.map((n) => `<span><span class="dot lv-${n.level}"></span>[${esc(n.cat)}] ${esc(n.title)} <span class="mut">${esc(n.press)} ${esc(n.at)}</span></span>`).join("") || "소식 없음";

  const st = s.stats;
  $("collectState").textContent = `수집 상태 · 성공 ${st.sources_ok} / 실패 ${st.sources_total - st.sources_ok}`;
  $("badgeText").textContent = `15분 지연 시세 · 최종 갱신 ${s.updated.slice(5, 16)}${vis.some((i) => i.sample) ? " · 「예」 표시는 예시값" : ""}`;
}
const colorOf = (st) => ({ alert: "#ff6b5b", watch: "#f2a04a", down: "#4fe3ff", normal: "#4fe3ff", verify: "#5d7f92", none: "#5d7f92", nodata: "#5d7f92", partial: "#5d7f92", info: "#8fb8cc" }[st] || "#4fe3ff");
function bars(id, arr) {
  const el = $(id);
  if (el.children.length !== arr.length) { el.innerHTML = arr.map(() => "<i></i>").join(""); }
  requestAnimationFrame(() => arr.forEach((b, k) => {
    const i = el.children[k]; i.style.background = b.c; i.style.color = b.c; i.style.height = b.h + "%"; i.dataset.t = b.t;
  }));
}
function countTo(id, to) { // 숫자가 올라가며 바뀌는 효과
  const el = $(id), from = parseInt(el.textContent) || 0;
  if (from === to) { el.textContent = to; return; }
  const t0 = performance.now();
  const step = (t) => { const p = Math.max(0, Math.min(1, (t - t0) / 900)); el.textContent = Math.round(from + (to - from) * p); if (p < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}

/* ---------- 시계 · 단계 표시 ---------- */
setInterval(() => {
  if (!SNAP) return;
  const now = new Date(), left = Math.max(0, Math.round((nextAt - now) / 1000));
  $("sys").innerHTML = `SYS ▸ MAT-EYE CORE ONLINE<br>SOURCES ${SNAP.stats.sources_ok} / ${SNAP.stats.sources_total} · LINK ${SNAP.stats.sources_ok === SNAP.stats.sources_total ? "STABLE" : "DEGRADED"}<br>LAST SYNC ${SNAP.updated.slice(11)} KST · NOW ${now.toTimeString().slice(0, 8)}<br>NEXT SCAN ${String(Math.floor(left / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")} <button id="refreshBtn">⟳ 지금 갱신</button>`;
  $("refreshBtn").onclick = manualRefresh;
}, 1000);
let stepIdx = 0;
setInterval(() => { const s = $("steps").children; [...s].forEach((d, k) => d.classList.toggle("on", k === stepIdx)); stepIdx = (stepIdx + 1) % s.length; }, 1600);

/* ---------- 데이터 읽기 ---------- */
async function load() {
  try {
    const r = await fetch("/api/snapshot", { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    render(await r.json());
  } catch (e) { toast("서버에 연결하지 못했어요 — 서버 창(run.bat)이 켜져 있는지 확인하세요"); }
}
/* ---------- 수지 국가별 단가 패널 ----------
   /api/resin 의 수지마다 「대표 값」 = 아시아 국제가(ASIA) → 없으면 중국 현물(CN_SPOT) → 없으면 첫 값.
   변동은 그 칸의 change(직전 대비 %). 오름 = +1% 이상. 수입 단가(국가별)는 관세청 키가 들어오면 채워진다. */
async function loadResin() {
  try { const r = await fetch("/api/resin", { cache: "no-store" }); if (r.ok) drawResin(await r.json()); } catch (e) { /* 패널만 비워 둔다 */ }
}
function drawResin(R) {
  const pick = (row) => { const c = row.cells || {}; for (const k of ["ASIA", "CN_SPOT", ...Object.keys(c)]) if (c[k] && c[k].value != null) return { k, ...c[k] }; return null; };
  const colName = Object.fromEntries((R.columns || []).map((c) => [c.code, c.name]));
  const rows = (R.rows || []).map((r) => ({ r, v: pick(r) }));
  const has = rows.filter((x) => x.v), cells = rows.reduce((n, x) => n + Object.values(x.r.cells || {}).filter((c) => c.value != null).length, 0);
  const total = rows.length * (R.columns || []).length, up = has.filter((x) => (x.v.trust || "A") === "A" && (x.v.change || 0) >= 1);   // 신뢰도 A 만 판정
  countTo("kResin", rows.length); $("kResinE").textContent = `값 있음 ${has.length}종`;
  countTo("kCells", cells); $("kCellsE").textContent = `전체 ${total}칸 · ${R.has_import ? "수입가 있음" : "수입가 대기"}`;
  countTo("kRUp", up.length); $("kRUpE").textContent = up.map((x) => x.r.name.split(" ")[0]).join("·") || "없음";
  const sorted = [...has].sort((a, b) => (b.v.change || 0) - (a.v.change || 0));
  bars("rBars", sorted.map((x) => ({ h: Math.min(100, 10 + Math.abs(x.v.change || 0) * 8), c: (x.v.change || 0) >= 1 ? "#ff6b5b" : "#4fe3ff", t: `${x.r.name} ${x.v.value.toFixed(2)} USD/kg ${arrow(x.v.change)} · ${colName[x.v.k] || x.v.k}` })));
  $("rTags").innerHTML = sorted.slice(0, 8).map((x) => `<span class="${(x.v.change || 0) >= 1 ? "alert" : (x.v.change || 0) <= -1 ? "down" : ""}" title="${esc(colName[x.v.k] || x.v.k)} · 기준 ${esc(x.v.period || "")}">${esc(x.r.name.split(" ")[0])} ${x.v.value.toFixed(2)} ${arrow(x.v.change)}</span>`).join("");
}
function render(s) {
  const old = SNAP; SNAP = s;
  nextAt = new Date(s.updated.replace(" ", "T")).getTime() + s.next_sec * 1000;
  drawMap(s); drawPanels(s); applyCheck(s); loadResin();
  prevVals = Object.fromEntries(s.indicators.map((i) => [i.id, i.value]));
  if (old && old.updated !== s.updated) toast(`새 시세를 받았어요 · ${hhmm(s.updated)}`);
  firstDraw = false;
}
async function manualRefresh() {
  const b = $("refreshBtn"); if (b) b.classList.add("busy");
  toast("공개 시세 · 소식을 다시 받는 중…");
  try { const r = await fetch("/api/refresh", { method: "POST" }); render(await r.json()); }
  catch (e) { toast("갱신 실패 — logs/mat-eye.log 를 확인하세요"); }
}
load(); setInterval(load, POLL_MS);

/* ---------- 도우미 (규칙 기반 찾기 · 외부 AI 사용 안 함) ---------- */
const ALIAS = { "환율": ["usdkrw", "cnykrw"], "달러": ["usdkrw"], "위안": ["cnykrw"], "유가": ["brent"], "희토류": ["ndpr"], "운임": ["scfi"], "물류": ["scfi"], "스테인리스": ["nickel", "chrome", "ironore"], "sus": ["nickel", "chrome", "ironore"], "abs": ["styrene"], "pc": ["bpa", "benzene"], "pom": ["methanol"], "실리콘": ["silicon"], "철": ["steel", "ironore"] };
function ask(q) {
  if (!SNAP) return;
  const ql = q.toLowerCase().trim(); if (!ql) return;
  if (ql.includes("출처") || ql === "source") return showSources();
  const inds = SNAP.indicators.filter((i) => !i.hidden), hitI = new Set(), hitP = new Set();
  inds.forEach((i) => { if (ql.includes(i.short.toLowerCase()) || i.name.toLowerCase().includes(ql)) hitI.add(i.id); });
  Object.entries(ALIAS).forEach(([k, v]) => { if (ql.includes(k)) v.forEach((x) => hitI.add(x)); });
  SNAP.parts.forEach((p) => { if (p.name.split("·").some((w) => ql.includes(w.toLowerCase())) || ql.includes(p.id)) hitP.add(p.id); });
  // 지표를 물으면 그 지표가 들어가는 부품도 함께
  SNAP.parts.forEach((p) => { if (p.indicators.some((x) => hitI.has(x))) hitP.add(p.id); });
  const by = Object.fromEntries(SNAP.indicators.map((i) => [i.id, i]));
  let h = `<span class="x" onclick="this.parentNode.classList.remove('show')">✕</span><h3>「${esc(q)}」 찾은 결과</h3>`;
  if (!hitI.size && !hitP.size) h += `<div>찾지 못했어요. 예: 구리 · 모터 · 환율 · 하우징 · NdPr</div>`;
  if (hitI.size) {
    h += `<table>${[...hitI].map((id) => { const i = by[id]; return i ? `<tr class="hasrc"><td>${esc(i.name)}</td><td>${fmt(i.value)} ${esc(i.unit)}${i.sample ? " (예시)" : ""}</td><td class="st-${i.status}">${arrow(i.change)} · ${STL[i.status]}</td></tr><tr class="srcrow"><td colspan="3">${srcHTML(i, by)}</td></tr>` : ""; }).join("")}</table>`;
  }
  if (hitP.size) {
    h += `<div style="margin-top:6px"><b>영향 받는 부품</b></div><table>${SNAP.parts.filter((p) => hitP.has(p.id)).map((p) => `<tr><td>${esc(p.name)}</td><td class="st-${p.status}">${STL[p.status]}</td><td>${esc(p.reason)}${p.action ? `<br><b>${esc(p.action.title)} [추정]</b> ${esc(p.action.text)}` : ""}</td></tr>`).join("")}</table>`;
  }
  h += `<div class="note">[계산] 월 변동 = (현재 ÷ 1개월 전 − 1) × 100 · 경계 +${SNAP.rules.alert}%↑ · 주의 +${SNAP.rules.watch}%↑ · 인하 근거 ${SNAP.rules.down}%↓<br>[추정] 부품 연결은 일반 착즙기 구조 기준 — 휴롬 BOM 연결 전입니다. 판단은 담당자가 합니다.</div>`;
  const a = $("answer"); a.innerHTML = h; a.classList.add("show");
}
function showSources() {
  const by = Object.fromEntries(SNAP.indicators.map((i) => [i.id, i]));
  const vis = SNAP.indicators.filter((i) => !i.hidden), auto = vis.filter((i) => i.auto), man = vis.filter((i) => !i.auto);
  const rows = (L) => L.map((i) => `<tr><td>${esc(i.name)}${i.sample ? ' <span class="mut">(예시값)</span>' : ""}</td><td>${fmt(i.value)} ${esc(i.unit)}</td></tr><tr class="srcrow"><td colspan="2">${srcHTML(i, by)}</td></tr>`).join("");
  $("answer").innerHTML = `<span class="x" onclick="this.parentNode.classList.remove('show')">✕</span><h3>지표 출처 전체 ${vis.length}개</h3>
    <div><b>자동 수집 ${auto.length}개</b> <span class="mut">— 15분마다 공개 시세를 받음</span></div><table>${rows(auto)}</table>
    <div style="margin-top:8px"><b>수기 · 예약 입력 ${man.length}개</b> <span class="mut">— 공개 사이트 값을 주 1회 data/manual.csv 에 입력</span></div><table>${rows(man)}</table>
    <div class="note">「↗」를 누르면 원본 사이트가 새 창으로 열립니다. 원본 값과 다르면 시차(15분 지연 · 입력 날짜) 때문인지 먼저 「값 기준」 시각을 확인하세요.</div>`;
  $("answer").classList.add("show");
}
$("askForm").addEventListener("submit", (e) => { e.preventDefault(); ask($("askInput").value); });
document.querySelectorAll(".chips span").forEach((c) => c.onclick = () => { $("askInput").value = c.textContent; ask(c.textContent); });
$("newsMore").onclick = (e) => {
  e.preventDefault(); if (!SNAP) return;
  const a = $("answer");
  a.innerHTML = `<span class="x" onclick="this.parentNode.classList.remove('show')">✕</span><h3>최근 7일 원소재 소식 ${SNAP.news.length}건</h3>` +
    SNAP.news.map((n) => `<div><span class="imp imp-${n.impact}">${n.impact === "high" ? "영향 큼" : "주의"}</span><span class="dot lv-${n.level}"></span>[${esc(n.cat)}] <a style="color:#e4f7ff" href="${esc(n.link)}" target="_blank">${esc(n.title)}</a> <span class="mut">${esc(n.press)} ${esc(n.at)} · 점수 ${n.score} · ${esc((n.why || []).join(" · "))}</span></div>`).join("") +
    `<div class="note" style="margin-top:8px">공개 뉴스(Google 뉴스 RSS) 제목·링크만 보여 줍니다. 색은 제목 낱말로 붙인 [추정]입니다.</div>`;
  a.classList.add("show");
};

/* ---------- 우리 회사 적용 후보 팝업 ----------
   서버가 apply:true 로 표시한 소식·전시회만 모은다. 새 후보(이 PC 에서 아직 안 본 것)가 있으면 팝업을 자동으로 띄우고,
   [확인]을 누르면 본 것으로 기억한다(브라우저 localStorage, 서버로 보내지 않음). 오른쪽 위 「💡 적용 후보」로 언제든 다시 본다. */
const SEEN_KEY = "mateye_apply_seen";
function seenSet() { try { return new Set(JSON.parse(localStorage.getItem(SEEN_KEY) || "[]")); } catch (e) { return new Set(); } }
function applyItems(s) {
  const n = (s.news || []).filter((x) => x.apply).map((x) => ({ key: "n:" + x.link, type: "소식", title: x.title, link: x.link, sub: `${x.cat} · ${x.press} ${x.at}`, act: x.action, why: x.why, score: x.score }));
  const e = (s.expo || []).filter((x) => x.apply).map((x) => ({ key: "e:" + x.name + x.start, type: "전시회", title: x.name, link: x.url, sub: `D-${x.dday} · ${x.start} · ${x.city}`, act: x.action, why: x.why, score: x.score }));
  return e.concat(n).sort((a, b) => b.score - a.score);
}
function applyCheck(s) {
  const items = applyItems(s), seen = seenSet(), fresh = items.filter((i) => !seen.has(i.key));
  $("applyCnt").textContent = items.length;
  $("applyBtn").style.display = items.length ? "flex" : "none";
  $("applyBtn").classList.toggle("new", fresh.length > 0);
  // 팝업은 자동으로 띄우지 않는다 — 왼쪽 CHECK 표시가 깜빡이고, 누르면 목록이 열린다
}
function showApply(items, seen) {
  items = items || applyItems(SNAP || {}); seen = seen || seenSet();
  const nNew = items.filter((i) => !seen.has(i.key)).length;
  const p = $("applyPop");
  const nEx = items.filter((i) => i.type === "전시회").length, nNews = items.length - nEx;
  const tagOf = (act) => (act || "").split(" — ")[0] || "검토";
  p.innerHTML = `<span class="x" id="applyX">✕</span>` +
    `<div class="hd"><span class="chk">CHECK</span><span class="rv">검토 요청 ${items.length}건${nNew ? ` · 새 것 ${nNew}` : ""}</span>` +
    `<div class="why0"><b>왜 떴나요?</b> 새로 받은 원소재 소식${nNews ? ` ${nNews}건` : ""}${nEx ? `·전시회 ${nEx}건` : ""}이 <b>휴롬 부품 재질</b>(구리·PC·ABS·스테인리스·희토류·펄프 등)과 관련 있고 영향 점수가 높아, 구매 담당 <b>검토가 필요</b>합니다.</div></div><div class="bd">` +
    (items.map((i, k) => `<div class="it ${seen.has(i.key) ? "" : "nw0"}"><span class="no">CHECK ${String(k + 1).padStart(2, "0")}</span><span class="ty ${i.type === "전시회" ? "ex" : ""}">${i.type}</span>` +
      (i.link ? `<a href="${esc(i.link)}" target="_blank">${esc(i.title)}</a>` : esc(i.title)) +
      `<span class="tag">☐ ${esc(tagOf(i.act))}</span> <span class="mut">${esc(i.sub)} · 점수 ${i.score}</span><div class="act">▶ 할 일: ${esc(i.act)}</div><div class="wy"><b>🔎 근거</b> ${esc((i.why || []).join(" · "))}</div></div>`).join("") || `<div class="mut">지금은 검토할 후보가 없어요.</div>`) +
    `</div><div class="ft"><span class="mut">[추정] 제목 낱말·점수 규칙으로 고른 후보입니다. 적용 여부는 담당자가 판단합니다.</span><button id="applyOk">검토 확인</button></div>`;
  p.classList.add("show");
  const close = () => { localStorage.setItem(SEEN_KEY, JSON.stringify(items.map((i) => i.key).concat([...seen]).slice(-300))); p.classList.remove("show"); $("applyBtn").classList.remove("new"); };
  $("applyOk").onclick = close; $("applyX").onclick = close;
}
$("applyBtn").onclick = () => showApply();
