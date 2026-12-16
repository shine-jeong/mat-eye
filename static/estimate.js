/* MAT-EYE · [추정] 사유 팝업 (2026-12-15)
   화면의 「[추정]」 글자나 「추정」 꼬리표를 누르면 왜 추정인지 · 어떻게 계산했는지 · 확정하려면 무엇이 필요한지 보여 준다.
   - 모든 화면(index · detail · market · resin)에서 이 파일 하나만 불러 쓴다. 지우면 원래대로 돌아간다.
   - 사유는 아래 REASONS 에 적는다. 문구를 고칠 때는 여기만 고치면 된다.
   - 원소재 시세 탐색(market.html)은 window.MATEYE_FC 에 지금 보는 지표의 전망 숫자를 넣어 두면 팝업에 같이 보여 준다. */
(function () {
  "use strict";

  // ---------------------------------------------------------------- 사유 문구
  // match: 「[추정]」이 들어 있는 문장(가장 가까운 칸의 글)에서 찾는 낱말. 위에서부터 먼저 맞는 것을 쓴다.
  const REASONS = [
    {
      key: "action", match: /인상 대비|인하 협상|관찰|데이터 보강|유지 \[추정\]|구매 액션/,
      title: "구매 액션이 왜 [추정]인가요?",
      how: [
        "부품 판정(원화 기준 월 변동)에 정해진 규칙을 붙여 문장을 만듭니다.",
        "경계(+3% 이상) → 인상 대비 · 주의(+1% 이상) → 관찰 · 하락(−3% 이하) 지표가 있으면 → 인하 협상",
        "연결 지표 중 절반 넘게 변동을 모르면 → 데이터 보강",
        "원화 기준(%) = (1 + 현지 변동) × (1 + 환율 변동) − 1"
      ],
      why: [
        "휴롬 부품 단가 · 재료비 비중 · 물량 · 계약 조건(원소재 연동 여부)을 쓰지 않은 일반 규칙입니다.",
        "같은 부품에 오른 지표와 내린 지표가 같이 있으면, 실제 원가가 오를지 내릴지는 비중을 알아야 정할 수 있습니다."
      ],
      use: "「이 부품을 지금 들여다볼 이유」로 쓰세요. 협력사에 보낼 숫자는 실제 견적 · 계약서와 맞춰 본 뒤 쓰세요.",
      fix: "부품별 재료비 비중 · 연간 구매금액을 연결하면 영향 금액과 함께 [확정]에 가까운 액션이 됩니다(보안 검토 후 PC판에만)."
    },
    {
      key: "forecast", match: /전망|추세/,
      title: "6개월 전망이 왜 [추정]인가요?",
      how: [
        "최근 최대 24개월의 월말 값에 로그 직선(최소제곱)을 맞춰 월 기울기를 구했습니다.",
        "6개월 뒤 값 = 마지막 실제 값 × e^(월 기울기 × 6)",
        "80% 범위 = 전망값 × e^(±1.28 × 월 변동 표준편차 × √개월)",
        "연 환산 추세가 +3% 이상이면 상승, −3% 이하면 하락, 그 사이는 보합입니다.",
        "최근 3개월 변화가 장기 추세와 반대로 5% 넘게 움직였으면 「방향 엇갈림」으로 표시합니다."
      ],
      why: [
        "지난 흐름이 앞으로도 이어진다고 가정한 계산입니다. 미래 값은 아무도 확정할 수 없습니다.",
        "전쟁 · 관세 · 공급 차질 · 정책 같은 사건과 계절 수요를 반영하지 않습니다.",
        "수기 지표는 기록이 12개월 쌓여야 계산되고, 기록이 짧을수록 덜 믿을 만합니다."
      ],
      use: "단가 협상 근거로는 실제 값(1년 전 대비 · 연도 평균)을 쓰세요. 전망은 방향만 참고하세요.",
      fix: "협력사 견적 · 업계 보고서 전망과 비교하면 확인할 수 있습니다."
    },
    {
      key: "parts", match: /부품|BOM/,
      title: "부품 · 원재료 연결이 왜 [추정]인가요?",
      how: [
        "착즙기 일반 구조를 기준으로 부품마다 주재료를 정했습니다.",
        "예) 스크류 · 드럼 → PEI · PC · 트라이탄 등 수지, 모터 → 구리 · 전기강판 · 자석, 스트레이너 → 스테인리스(니켈 · 크롬)",
        "그 재료의 시세 변동으로 부품 판정(경계 · 주의 · 인하 근거)을 붙였습니다."
      ],
      why: [
        "휴롬 실제 BOM(Bill of Materials, 부품 구성표)과 아직 연결하지 않았습니다.",
        "모델마다 재질 · 무게 · 원가 중 재료비 비중이 달라, 시세 변동이 단가에 미치는 크기는 알 수 없습니다."
      ],
      use: "「이 부품이 시세 영향을 받을 수 있다」는 신호로만 보세요. 영향 금액은 아닙니다.",
      fix: "모델별 BOM과 부품 단가(재료비 비중)를 연결하면 [확정]으로 바뀌고 영향 금액도 계산할 수 있습니다."
    },
    {
      key: "apply", match: /후보|점수/,
      title: "적용 후보가 왜 [추정]인가요?",
      how: [
        "소식: 제목에 휴롬 재질 낱말(PC · 트라이탄 · 스테인리스 등)이 있고 영향 점수가 4점 이상이면 후보로 올립니다.",
        "전시회: 영향 점수 5점 이상이고 100일 안에 열리면 후보로 올립니다.",
        "점수 = 위험 낱말(빨강 3 · 노랑 2 · 하락 1.5 · 일반 0.5) + 휴롬 재질 낱말 수(최대 3) + 연결 부품 판정(경계 2 · 주의 1) + 최근 2일 1"
      ],
      why: [
        "기사 본문이 아니라 제목 낱말만 보고 기계 규칙으로 골랐습니다.",
        "우리 회사에 실제로 해당하는지, 할 일이 맞는지는 판단하지 않았습니다."
      ],
      use: "검토할 후보 목록으로만 보세요. 적용 여부는 담당자가 정합니다.",
      fix: "기사를 열어 내용을 확인하고, 해당 협력사 · 담당자에게 확인하면 확정됩니다."
    },
    {
      key: "news", match: /뉴스|소식|색/,
      title: "소식 색이 왜 [추정]인가요?",
      how: [
        "Google 뉴스 RSS의 제목만 받아, 제목 낱말로 색을 붙였습니다.",
        "빨강 = 위험 신호(급등 · 공급 차질 등), 노랑 = 오름 신호, 초록 = 내림 신호(인하 근거)"
      ],
      why: [
        "기사 본문을 읽지 않았습니다. 제목과 내용이 다르거나 반어 · 전망 기사일 수 있습니다.",
        "국내 기사만 봅니다. 해외 원문 기사는 아직 넣지 않았습니다."
      ],
      use: "눈여겨볼 기사를 고르는 용도로만 쓰세요.",
      fix: "제목을 눌러 기사 원문을 확인하세요."
    },
    {
      key: "cnspot", match: /중국 현물|부가세|내수/,
      title: "중국 현물 비교가 왜 [추정]인가요?",
      how: [
        "SunSirs(중국 상품 시세 사이트)의 중국 내수 현물 거래가(CNY/t)를 매주 받아 씁니다.",
        "수입 단가(CIF, 세금 없음)와 같은 줄에 놓고 비교합니다."
      ],
      why: [
        "중국 내수가는 부가세 13%가 포함된 값으로 알려져 있지만, 출처 화면에 명시돼 있지 않습니다.",
        "등급 · 지역 · 거래 조건이 우리 구매 품목과 다를 수 있습니다."
      ],
      use: "값의 크기보다 오르내림 방향을 비교하는 데 쓰세요.",
      fix: "중국 협력사 견적서의 세금 포함 여부와 등급을 맞춰 보면 확정할 수 있습니다."
    }
  ];
  const DEFAULT = {
    title: "[추정] 표시란?",
    how: ["데이터로 바로 확인한 값이 아니라, 규칙이나 계산으로 만든 결과입니다."],
    why: ["근거 데이터가 부족하거나, 사람이 판단해야 할 부분이 남아 있습니다."],
    use: "참고용으로만 쓰세요.",
    fix: "원자료나 담당자 확인으로 확정할 수 있습니다."
  };

  // ---------------------------------------------------------------- 모양
  const css = `
.estMark{cursor:pointer;text-decoration:underline dotted;text-underline-offset:3px;color:#ffd27a}
.estMark:hover,.estMark:focus{outline:1px solid #f2c14a;outline-offset:1px;background:rgba(242,193,74,.12)}
.tag.estMark{text-decoration:none}
.estBack{position:fixed;inset:0;z-index:9000;background:rgba(2,10,20,.72);display:flex;align-items:center;justify-content:center;padding:16px}
.estPop{width:min(560px,100%);max-height:86vh;overflow:auto;background:linear-gradient(180deg,#0d2c46,#071a2b);border:1px solid #f2c14a;box-shadow:0 0 24px rgba(242,193,74,.25);color:#e4f7ff;font:14px/1.6 "Malgun Gothic",sans-serif;padding:18px 20px 16px;position:relative}
.estPop h3{margin:0 28px 10px 0;font-size:17px;color:#ffd27a}
.estPop h4{margin:12px 0 4px;font-size:13px;color:#4fe3ff;letter-spacing:.5px}
.estPop ul{margin:0;padding-left:18px}.estPop li{margin:2px 0}
.estPop .now{border:1px solid #2a7aa3;background:rgba(79,227,255,.06);padding:8px 10px;margin-top:6px}
.estPop .use{border-left:3px solid #f2c14a;padding:6px 10px;margin-top:12px;background:rgba(242,193,74,.08)}
.estPop .x{position:absolute;top:10px;right:12px;background:none;border:0;color:#8fb8cc;font-size:20px;cursor:pointer}
.estPop .ok{display:block;margin:14px 0 0 auto;background:#123a5a;border:1px solid #4fe3ff;color:#e4f7ff;padding:5px 18px;cursor:pointer}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const fmt = v => (v == null || isNaN(v)) ? "–" : Number(v).toLocaleString("ko-KR", { maximumFractionDigits: v >= 100 ? 0 : 2 });
  const sg = v => (v >= 0 ? "+" : "") + v.toFixed(1) + "%";

  // ---------------------------------------------------------------- 어떤 [추정]인지 고르기
  function pick(el) {
    if (el.dataset.est) return REASONS.find(r => r.key === el.dataset.est) || DEFAULT;
    // 1) 「[추정]」 바로 뒤 글(같은 줄, 줄바꿈 전까지)을 먼저 본다 — 한 칸에 [계산] · [추정] 이 같이 있어도 헷갈리지 않게
    let after = "";
    for (let n = el.nextSibling; n && after.length < 120; n = n.nextSibling) {
      if (n.nodeName === "BR" || (n.classList && n.classList.contains("estMark"))) break;
      after += n.textContent || "";
    }
    let r = REASONS.find(x => x.match.test(after));
    if (r) return r;
    // 2) 없으면 꼬리표가 들어 있는 칸(카드 · 문단)의 글을 보고 고른다
    const box = el.closest(".k,.note,.ft,li,td,p,div") || el.parentElement;
    const text = (box ? box.textContent : "") || "";
    return REASONS.find(x => x.match.test(text)) || DEFAULT;
  }

  // 지금 보는 지표의 전망 숫자(market.html 이 window.MATEYE_FC 에 넣어 둠)
  function nowForecast() {
    const c = window.MATEYE_FC; if (!c) return "";
    if (!c.F) return `<div class="now"><b>${esc(c.name)}</b>: 기록이 12개월 미만이라 아직 전망을 계산하지 않았습니다.</div>`;
    const F = c.F, f6 = F.pts[F.pts.length - 1];
    const dir = F.dir === "엇갈림" ? "방향 엇갈림" : F.dir;
    return `<div class="now"><b>지금 보는 지표 · ${esc(c.name)}</b><br>
      사용한 기록 최근 ${F.n}개월 · 장기 추세 연 ${sg(F.yr)} · 최근 3개월 ${sg(F.r3)} → <b>${dir}</b><br>
      6개월 뒤(${esc(f6.m)}) ${fmt(f6.v)} ${esc(c.unit || "")} · 80% 범위 ${fmt(f6.lo)} ~ ${fmt(f6.hi)}<br>
      월 기울기 ${(F.b * 100).toFixed(2)}% · 월 변동 표준편차 ${(F.sd * 100).toFixed(1)}%</div>`;
  }

  // ---------------------------------------------------------------- 팝업
  function open(r) {
    close();
    const li = a => "<ul>" + a.map(x => `<li>${esc(x)}</li>`).join("") + "</ul>";
    const back = document.createElement("div");
    back.className = "estBack";
    back.innerHTML = `<div class="estPop" role="dialog" aria-modal="true" aria-label="${esc(r.title)}">
      <button class="x" aria-label="닫기">×</button>
      <h3>${esc(r.title)}</h3>
      <h4>어떻게 만든 값인가</h4>${li(r.how)}
      ${r.key === "forecast" ? nowForecast() : ""}
      <h4>왜 확정이 아닌가</h4>${li(r.why)}
      <div class="use"><b>이렇게 쓰세요</b> · ${esc(r.use)}</div>
      <h4>확정하려면</h4><div>${esc(r.fix)}</div>
      <button class="ok">확인</button></div>`;
    back.addEventListener("click", e => { if (e.target === back || e.target.closest(".x,.ok")) close(); });
    document.body.appendChild(back);
    back.querySelector(".ok").focus({ preventScroll: true });  // 맨 위(제목)부터 보이게
  }
  function close() { document.querySelectorAll(".estBack").forEach(n => n.remove()); }
  document.addEventListener("keydown", e => { if (e.key === "Escape") close(); });

  // 누르기 · 키보드(Enter · Space)
  document.addEventListener("click", e => {
    const m = e.target.closest(".estMark"); if (!m) return;
    e.preventDefault(); e.stopPropagation(); open(pick(m));
  }, true);
  document.addEventListener("keydown", e => {
    if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("estMark")) { e.preventDefault(); open(pick(e.target)); }
  });

  // ---------------------------------------------------------------- 화면의 [추정] 찾아 누를 수 있게 만들기
  const SKIP = /^(SCRIPT|STYLE|TEXTAREA|INPUT|SVG|TITLE)$/i;
  function mark(el) { el.classList.add("estMark"); el.tabIndex = 0; el.title = "눌러서 추정 사유 보기"; el.setAttribute("role", "button"); }
  function scan(root) {
    // 1) 「추정」 꼬리표
    root.querySelectorAll(".tag").forEach(t => { if (!t.classList.contains("estMark") && t.textContent.trim() === "추정") mark(t); });
    // 2) 글 속 「[추정]」
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        if (!n.nodeValue.includes("[추정]")) return NodeFilter.FILTER_REJECT;
        for (let p = n.parentElement; p; p = p.parentElement) {
          if (SKIP.test(p.tagName) || p.classList.contains("estMark") || p.classList.contains("estPop") || p.classList.contains("tip")) return NodeFilter.FILTER_REJECT;
        }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    const list = []; while (w.nextNode()) list.push(w.currentNode);
    list.forEach(n => {
      const parts = n.nodeValue.split("[추정]"), f = document.createDocumentFragment();
      parts.forEach((s, i) => {
        if (s) f.appendChild(document.createTextNode(s));
        if (i < parts.length - 1) { const sp = document.createElement("span"); sp.textContent = "[추정]"; mark(sp); f.appendChild(sp); }
      });
      n.parentNode.replaceChild(f, n);
    });
  }

  // 화면은 15분마다 · 지표를 고를 때마다 다시 그려지므로 바뀔 때마다 다시 찾는다
  let timer = 0;
  function later() { clearTimeout(timer); timer = setTimeout(() => scan(document.body), 120); }
  function start() { scan(document.body); new MutationObserver(later).observe(document.body, { childList: true, subtree: true }); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
