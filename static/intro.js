/* MAT-EYE 접속 인트로 (2026-12-14)
 * 순서: ① 접속 로그가 타이핑됨 → ② HUD 고리가 그려지고 감긴 눈이 떠짐
 *       → ③ MAT-EYE 로고가 글자 해독되듯 나타남 → ④ 눈동자 구멍이 넓어지며 대시보드가 드러남
 * - 약 4.5초. 아무 곳이나 누르거나 아무 키나 누르면 바로 건너뜀.
 * - 같은 탭에서는 한 번만 나옴(sessionStorage). 주소 끝에 ?intro=1 을 붙이면 다시 봄.
 * - 운영체제의 「애니메이션 줄이기」가 켜져 있으면 나오지 않음.
 * - 외부 파일 · 글꼴 · 인터넷 없이 이 파일 하나로 돈다.
 */
(function () {
  "use strict";
  var KEY = "mateye_intro_seen";
  var force = /[?&]intro=1/.test(location.search);
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  try { if (!force && (reduce || sessionStorage.getItem(KEY))) return; } catch (e) { /* 저장소 막힘 → 그냥 보여 줌 */ }

  var css = [
    "#mxIntro{position:fixed;inset:0;z-index:99999;background:#01060c;color:#bff4ff;overflow:hidden;cursor:pointer;",
    " font-family:'Bahnschrift','Malgun Gothic','Segoe UI',sans-serif;-webkit-mask-image:radial-gradient(circle at 50% 46%,transparent var(--hole,0px),#000 calc(var(--hole,0px) + 2px));",
    " mask-image:radial-gradient(circle at 50% 46%,transparent var(--hole,0px),#000 calc(var(--hole,0px) + 2px))}",
    "#mxIntro .grid{position:absolute;inset:-50%;background:",
    " linear-gradient(rgba(79,227,255,.07) 1px,transparent 1px) 0 0/44px 44px,",
    " linear-gradient(90deg,rgba(79,227,255,.07) 1px,transparent 1px) 0 0/44px 44px;",
    " transform:perspective(600px) rotateX(62deg) translateY(10%);animation:mxGrid 6s linear infinite;opacity:0;transition:opacity 1s}",
    "#mxIntro.on .grid{opacity:.9}",
    "@keyframes mxGrid{to{background-position:0 44px,0 0}}",
    "#mxIntro .vig{position:absolute;inset:0;background:radial-gradient(circle at 50% 46%,transparent 20%,#01060c 72%)}",
    "#mxIntro .scan{position:absolute;inset:0;background:repeating-linear-gradient(0deg,rgba(0,0,0,.28) 0 1px,transparent 1px 3px);pointer-events:none}",
    "#mxIntro .log{position:absolute;left:4vw;bottom:6vh;font:13px/1.75 Consolas,'D2Coding',monospace;color:#6fe9ff;text-shadow:0 0 6px rgba(79,227,255,.7);white-space:pre}",
    "#mxIntro .log .ok{color:#7dffb0}#mxIntro .log .cur{display:inline-block;width:8px;height:14px;background:#6fe9ff;vertical-align:-2px;animation:mxBlink .6s steps(1) infinite}",
    "@keyframes mxBlink{50%{opacity:0}}",
    "#mxIntro .core{position:absolute;left:50%;top:46%;transform:translate(-50%,-50%);width:min(56vmin,520px);height:min(56vmin,520px)}",
    "#mxIntro .core svg{width:100%;height:100%;overflow:visible}",
    "#mxIntro .ring{fill:none;stroke:#4fe3ff;stroke-linecap:round;filter:drop-shadow(0 0 6px rgba(79,227,255,.9))}",
    "#mxIntro .r1{stroke-width:3;stroke-dasharray:1260;stroke-dashoffset:1260;transition:stroke-dashoffset 1.1s cubic-bezier(.6,0,.2,1)}",
    "#mxIntro .r2{stroke-width:2;stroke-dasharray:3 11;opacity:0;transition:opacity .5s .4s;transform-origin:200px 200px;animation:mxSpin 14s linear infinite}",
    "#mxIntro .r3{stroke-width:1.2;stroke-dasharray:60 30 8 30;opacity:0;transition:opacity .5s .6s;transform-origin:200px 200px;animation:mxSpin 9s linear infinite reverse}",
    "#mxIntro.on .r1{stroke-dashoffset:0}#mxIntro.on .r2{opacity:.8}#mxIntro.on .r3{opacity:.55}",
    "@keyframes mxSpin{to{transform:rotate(360deg)}}",
    "#mxIntro .tick{stroke:#4fe3ff;stroke-width:2;opacity:0;transition:opacity .4s .8s}#mxIntro.on .tick{opacity:.9}",
    "#mxIntro .lidline{fill:none;stroke:#eafcff;stroke-width:7;stroke-linejoin:round;filter:drop-shadow(0 0 10px rgba(120,235,255,1))}",
    "#mxIntro .beam{opacity:0}#mxIntro.awake .beam{animation:mxBeam 1.1s ease-in-out .1s 1}",
    "@keyframes mxBeam{0%{opacity:0;transform:translateY(-70px)}20%{opacity:.9}100%{opacity:0;transform:translateY(70px)}}",
    "#mxIntro .logo{position:absolute;left:50%;top:calc(46% + min(31vmin,290px));transform:translateX(-50%);text-align:center;opacity:0;transition:opacity .3s}",
    "#mxIntro.logo-on .logo{opacity:1}",
    "#mxIntro .logo b{display:block;font-size:min(9vmin,64px);font-weight:800;letter-spacing:.32em;margin-right:-.32em;color:#eafcff;",
    " text-shadow:0 0 12px rgba(79,227,255,.95),0 0 34px rgba(79,227,255,.55)}",
    "#mxIntro .logo b.gl{animation:mxGlitch .32s steps(2) 3}",
    "@keyframes mxGlitch{0%{text-shadow:-3px 0 #ff3fd2,3px 0 #4fe3ff;transform:translateX(2px)}50%{text-shadow:3px 0 #ff3fd2,-3px 0 #4fe3ff;transform:translateX(-2px)}100%{transform:none}}",
    "#mxIntro .logo span{display:block;margin-top:10px;font-size:14px;letter-spacing:.28em;color:#8fdcf0}",
    "#mxIntro .logo i{font-style:normal;color:#7dffb0}",
    "#mxIntro .skip{position:absolute;right:3vw;bottom:5vh;font-size:12px;letter-spacing:.2em;color:#5fb8cc;border:1px solid rgba(79,227,255,.35);padding:6px 12px}",
    "#mxIntro .flash{position:absolute;inset:0;background:radial-gradient(circle at 50% 46%,rgba(190,245,255,.55),transparent 60%);opacity:0}",
    "#mxIntro.awake .flash{animation:mxFlash .7s ease-out 1}",
    "@keyframes mxFlash{0%{opacity:0}25%{opacity:1}100%{opacity:0}}"
  ].join("\n");

  // 눈 모양: 위 · 아래 눈꺼풀 곡선의 높이(open 0=감김 → 1=뜸)
  function eyePath(open) {
    var up = 200 - 118 * open, dn = 200 + 118 * open;
    return "M62 200 Q200 " + up + " 338 200 Q200 " + dn + " 62 200 Z";
  }

  var ticks = "";
  for (var i = 0; i < 36; i++) {
    var a = i * Math.PI / 18, r1 = 196, r2 = i % 9 === 0 ? 178 : 188;
    ticks += '<line class="tick" x1="' + (200 + r1 * Math.cos(a)).toFixed(1) + '" y1="' + (200 + r1 * Math.sin(a)).toFixed(1) +
      '" x2="' + (200 + r2 * Math.cos(a)).toFixed(1) + '" y2="' + (200 + r2 * Math.sin(a)).toFixed(1) + '"/>';
  }

  var html =
    '<div class="grid"></div><div class="vig"></div><div class="flash"></div>' +
    '<div class="core"><svg viewBox="0 0 400 400" aria-label="MAT-EYE">' +
    ' <defs><clipPath id="mxLid"><path id="mxClip" d="' + eyePath(0) + '"/></clipPath>' +
    '  <radialGradient id="mxIris"><stop offset="0" stop-color="#d9fbff"/><stop offset=".3" stop-color="#4fe3ff"/>' +
    '   <stop offset=".75" stop-color="#0a5fa8"/><stop offset="1" stop-color="#4fe3ff" stop-opacity=".7"/></radialGradient>' +
    '  <linearGradient id="mxBeamG" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#4fe3ff" stop-opacity="0"/>' +
    '   <stop offset=".5" stop-color="#bff4ff" stop-opacity=".9"/><stop offset="1" stop-color="#4fe3ff" stop-opacity="0"/></linearGradient></defs>' +
    ' <circle class="ring r1" cx="200" cy="200" r="198" transform="rotate(-90 200 200)"/>' +
    ' <circle class="ring r2" cx="200" cy="200" r="170"/><circle class="ring r3" cx="200" cy="200" r="152"/>' + ticks +
    ' <g clip-path="url(#mxLid)">' +
    '  <rect x="40" y="60" width="320" height="280" fill="#04182a"/>' +
    '  <g id="mxIrisG" style="transform-origin:200px 200px;transform:scale(.6)">' +
    '   <circle cx="200" cy="200" r="78" fill="url(#mxIris)"/>' +
    '   <circle cx="200" cy="200" r="78" fill="none" stroke="#d9fbff" stroke-width="2" stroke-dasharray="30 10 6 14" style="transform-origin:200px 200px;animation:mxSpin 6s linear infinite"/>' +
    '   <circle cx="200" cy="200" r="54" fill="none" stroke="#eafcff" stroke-opacity=".6" stroke-dasharray="12 6" style="transform-origin:200px 200px;animation:mxSpin 4s linear infinite reverse"/>' +
    '   <circle id="mxPupil" cx="200" cy="200" r="40" fill="#01060c"/>' +
    '   <circle cx="176" cy="176" r="11" fill="#fff" opacity=".9"/></g>' +
    '  <rect class="beam" x="40" y="194" width="320" height="12" fill="url(#mxBeamG)"/>' +
    ' </g>' +
    ' <path id="mxLidLine" class="lidline" d="' + eyePath(0) + '"/>' +
    '</svg></div>' +
    '<div class="logo"><b id="mxWord">MAT-EYE</b><span>원소재 상시 탐색 에이전트 · <i>ONLINE</i></span></div>' +
    '<div class="log" id="mxLog"></div><div class="scan"></div><div class="skip">SKIP ▸</div>';

  var st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  var box = document.createElement("div"); box.id = "mxIntro"; box.innerHTML = html;
  document.body.appendChild(box);

  var timers = [], raf = 0, done = false;
  function later(ms, fn) { timers.push(setTimeout(fn, ms)); }
  function $(id) { return document.getElementById(id); }

  // ① 접속 로그 타이핑
  var lines = [
    ["> HUROM PROCUREMENT NET ............ ", "LINK"],
    ["> AUTH  SCM-NODE / KIMHAE-HQ ....... ", "OK"],
    ["> SENSOR ARRAY  23 FEEDS ........... ", "SYNC"],
    ["> MARKET STREAM  LME·SHFE·ZCE ...... ", "OK"],
    ["> OPTIC CORE ▸ WAKE", ""]
  ];
  var logEl = $("mxLog"), shown = "";
  function typeLine(n) {
    if (done || n >= lines.length) return;
    var txt = lines[n][0], ok = lines[n][1], k = 0;
    (function step() {
      if (done) return;
      k += 3;
      logEl.innerHTML = shown + txt.slice(0, k) + '<span class="cur"></span>';
      if (k < txt.length) return later(16, step);
      shown += txt + (ok ? '<span class="ok">' + ok + "</span>" : "") + "\n";
      logEl.innerHTML = shown + '<span class="cur"></span>';
      later(70, function () { typeLine(n + 1); });
    })();
  }

  // ② 눈 뜨기 (한 번 살짝 떴다가 감고, 크게 뜬다 = 깨어나는 느낌)
  function animate(dur, fn, cb) {
    var t0 = performance.now();
    (function f(now) {
      if (done) return;
      var p = Math.min(1, (now - t0) / dur);
      fn(p);
      if (p < 1) raf = requestAnimationFrame(f); else if (cb) cb();
    })(t0);
  }
  function ease(p) { return p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; }
  function setOpen(o) { var d = eyePath(o); $("mxClip").setAttribute("d", d); $("mxLidLine").setAttribute("d", d); }
  function openEye() {
    animate(260, function (p) { setOpen(.22 * ease(p)); }, function () {
      animate(180, function (p) { setOpen(.22 * (1 - ease(p))); }, function () {
        later(120, function () {
          box.classList.add("awake");
          animate(720, function (p) {
            var e = ease(p);
            setOpen(e);
            $("mxIrisG").style.transform = "scale(" + (.6 + .4 * e) + ")";
            $("mxPupil").setAttribute("r", (40 - 18 * e).toFixed(1)); // 빛을 받으면 동공이 좁아짐
          });
        });
      });
    });
  }

  // ③ 로고 글자 해독
  function decodeLogo() {
    box.classList.add("logo-on");
    var word = "MAT-EYE", el = $("mxWord"), chars = "01<>/#%&$@ABCDEFXYZ", t = 0;
    (function f() {
      if (done) return;
      t++;
      var out = "";
      for (var j = 0; j < word.length; j++) {
        out += (t > j * 2 + 3 || word[j] === "-") ? word[j] : chars[(Math.random() * chars.length) | 0];
      }
      el.textContent = out;
      if (out !== word) later(45, f); else { el.className = "gl"; }
    })();
  }

  // ④ 눈동자 구멍이 넓어지며 대시보드 등장
  function reveal() {
    if (done) return;
    var max = Math.hypot(innerWidth, innerHeight);
    animate(650, function (p) { box.style.setProperty("--hole", (max * p * p).toFixed(0) + "px"); }, finish);
  }

  function finish() {
    if (done) return;
    done = true;
    timers.forEach(clearTimeout); cancelAnimationFrame(raf);
    try { sessionStorage.setItem(KEY, "1"); } catch (e) { }
    box.style.transition = "opacity .25s"; box.style.opacity = "0";
    setTimeout(function () { box.remove(); st.remove(); }, 280);
    document.removeEventListener("keydown", finish, true);
  }

  box.addEventListener("click", finish);
  document.addEventListener("keydown", finish, true);

  later(60, function () { box.classList.add("on"); typeLine(0); });
  later(1150, openEye);
  later(2500, decodeLogo);
  later(3900, reveal);
  later(7000, finish); // 안전장치: 무슨 일이 있어도 7초 뒤에는 닫힘
})();
