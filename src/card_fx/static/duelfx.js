// ステージ（stage.html）の初期画面・デュエル開始・決着の演出（stage.html から分けた）。
// stage.html の本体の <script> より先に読む（idleOn などを本体の関数が使うため）。中の関数は本体の関数（gridLayout・
// shakeBoard・drawDie3D など）を使うが、呼ばれるのは読み込みが済んでから。
// ---- 初期画面（「デュエル開始」を待つ）とデュエル開始の演出 ----
let idleOn = false, titleHidden = false;
const deckReady = new Set();   // 初期画面でデッキが置いてあるマス（ステージのマス）
function setDeckReady(k, on) {
  on ? deckReady.add(k) : deckReady.delete(k);
  const e = document.querySelector(`#title .deckspot[data-cell="${k}"]`);
  if (e) { e.classList.toggle("ready", on); e.querySelector(".lbl").textContent = on ? "デッキOK" : "デッキをここに"; }
}
// 校正・見本の撮り直しの間は幕を外す（engine._title_hide）
function titleHide(on) {
  titleHidden = !!on;
  document.getElementById("title").classList.toggle("show", idleOn && !titleHidden);
  if (!titleHidden && idleOn) drawTitleDim();
}
// デッキを置いた: 金の粒が集まる → 閃光と衝撃波 → 回る二重の魔法陣・扇に広がるカードの光・火花 →「デッキセット！」
let deckFx = [];
function deckSet(ev) {
  if (!document.body.classList.contains("grid")) return;
  const L = gridLayout(), r = Math.floor(ev.cell / L.cols), c = ev.cell % L.cols;
  const rnd = (i) => { const v = Math.sin(i * 127.1 + ev.cell * 311.7) * 43758.5453; return v - Math.floor(v); };
  deckFx.push({ t0: performance.now(), cx: L.x0 + (c + 0.5) * L.cw, cy: L.y0 + (r + 0.5) * L.ch, w: L.cw, h: L.ch,
                p: ev.player != null ? ev.player : (r < L.rows / 2 ? 1 : 0), rnd,
                sparks: Array.from({ length: 46 }, (_, i) => ({ a: rnd(i) * 6.283, v: 0.6 + rnd(i + 50) * 1.6, s: 1 + rnd(i + 99) * 2.5 })) });
  setDeckReady(ev.cell, true);
  if (deckFx.length === 1) requestAnimationFrame(drawDeckFx);
}
function drawDeckFx(now) {
  const cv = document.getElementById("deckfx"), dpr = devicePixelRatio, W = innerWidth, H = innerHeight;
  if (cv.width !== W * dpr || cv.height !== H * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const DUR = 2.4, gold = "250,204,21", cyan = "103,232,249";
  deckFx = deckFx.filter(f => (now - f.t0) / 1000 < DUR);
  for (const f of deckFx) {
    const t = (now - f.t0) / 1000, { cx, cy, w, h } = f, R = Math.max(w, h);
    g.save(); g.globalCompositeOperation = "lighter";
    // ① 0〜0.5 秒: 周りから金の粒が吸い込まれる
    if (t < 0.55) {
      const k = t / 0.55;
      for (let i = 0; i < 28; i++) {
        const a = f.rnd(i + 300) * 6.283 + k * 1.5, d = R * (1.7 - 1.6 * k * k) * (0.7 + 0.5 * f.rnd(i + 400));
        g.fillStyle = `rgba(${gold},${0.3 + 0.7 * k})`;
        g.beginPath(); g.arc(cx + Math.cos(a) * d, cy + Math.sin(a) * d, 1.5 + 2.5 * k, 0, 6.283); g.fill();
      }
      g.strokeStyle = `rgba(${gold},${0.6 * k})`; g.lineWidth = 3;
      g.beginPath(); g.arc(cx, cy, R * (1.3 - 0.8 * k), 0, 6.283); g.stroke();
    }
    const tb = t - 0.5;   // 弾けてから
    if (tb > 0) {
      // ② 閃光（マスの周り）と衝撃波 2 重
      const fl = Math.max(0, 1 - tb / 0.35);
      if (fl > 0) {
        const gr = g.createRadialGradient(cx, cy, 0, cx, cy, R * 1.4);
        gr.addColorStop(0, `rgba(255,250,220,${0.9 * fl})`); gr.addColorStop(1, "rgba(255,200,80,0)");
        g.fillStyle = gr; g.fillRect(cx - R * 1.5, cy - R * 1.5, R * 3, R * 3);
      }
      for (const [d0, sp, col] of [[0, 1, gold], [0.12, 1.35, cyan]]) {
        const u = (tb - d0) / 0.9;
        if (u > 0 && u < 1) {
          g.strokeStyle = `rgba(${col},${(1 - u) * 0.9})`; g.lineWidth = 2 + 10 * (1 - u);
          g.beginPath(); g.arc(cx, cy, R * (0.5 + 2.2 * sp * (1 - (1 - u) ** 2)), 0, 6.283); g.stroke();
        }
      }
      // ③ 回る二重の魔法陣（目盛り・六芒星）
      const ma = Math.min(1, tb / 0.25) * Math.max(0, Math.min(1, (DUR - 0.5 - tb) / 0.5));
      if (ma > 0) {
        for (const [rr, dir, col, n] of [[0.95, 1, gold, 36], [0.72, -1.6, cyan, 24]]) {
          const rad = R * rr * (0.85 + 0.15 * Math.min(1, tb / 0.4)), rot = dir * tb * 1.4;
          g.save(); g.translate(cx, cy); g.rotate(rot);
          g.strokeStyle = `rgba(${col},${0.85 * ma})`; g.lineWidth = 2.2; g.shadowColor = `rgb(${col})`; g.shadowBlur = 12;
          g.beginPath(); g.arc(0, 0, rad, 0, 6.283); g.stroke();
          g.beginPath(); g.arc(0, 0, rad * 0.9, 0, 6.283); g.stroke();
          for (let i = 0; i < n; i++) {
            const a = i / n * 6.283, l = i % 3 ? 0.05 : 0.1;
            g.beginPath(); g.moveTo(Math.cos(a) * rad * 0.9, Math.sin(a) * rad * 0.9);
            g.lineTo(Math.cos(a) * rad * (0.9 - l), Math.sin(a) * rad * (0.9 - l)); g.stroke();
          }
          if (rr > 0.9) {   // 六芒星
            for (const o of [0, Math.PI / 3]) {
              g.beginPath();
              for (let i = 0; i <= 3; i++) { const a = o + i * 2.094 - 1.571; i ? g.lineTo(Math.cos(a) * rad * 0.88, Math.sin(a) * rad * 0.88) : g.moveTo(Math.cos(a) * rad * 0.88, Math.sin(a) * rad * 0.88); }
              g.stroke();
            }
          }
          g.restore();
        }
      }
      // ④ 扇に広がるカードの光（デッキからカードが立ち上がって、また束に戻る）
      const fan = Math.sin(Math.min(1, tb / 1.3) * Math.PI);
      if (fan > 0.01) {
        let sw = w * 0.6, sh = sw * 86 / 59; if (sh > h * 0.86) { sh = h * 0.86; sw = sh * 59 / 86; }
        g.save(); g.translate(cx, cy); if (f.p === 1) g.rotate(Math.PI);
        for (let i = -3; i <= 3; i++) {
          g.save(); g.translate(0, sh * 0.35); g.rotate(i * 0.22 * fan); g.translate(0, -sh * 0.35 - fan * sh * 0.25);
          g.strokeStyle = `rgba(${i % 2 ? cyan : gold},${0.75 * fan})`; g.lineWidth = 2.5; g.shadowColor = "#fde047"; g.shadowBlur = 14;
          g.fillStyle = `rgba(255,240,200,${0.08 * fan})`;
          g.beginPath(); g.roundRect(-sw / 2, -sh / 2, sw, sh, sw * 0.06); g.fill(); g.stroke();
          g.restore();
        }
        g.restore();
      }
      // ⑤ 火花
      for (const s of f.sparks) {
        const u = tb / 1.4; if (u >= 1) continue;
        const d = R * (0.4 + s.v * (1 - (1 - u) ** 3));
        g.fillStyle = `rgba(255,${200 + 55 * (1 - u) | 0},120,${1 - u})`;
        g.beginPath(); g.arc(cx + Math.cos(s.a) * d, cy + Math.sin(s.a) * d, s.s * (1 - u * 0.6), 0, 6.283); g.fill();
      }
    }
    g.restore();
    // ⑥ 「デッキセット！」（持ち主から読める向き、マスの盤面の側）
    const tt = t - 0.6;
    if (tt > 0) {
      const a = Math.min(1, tt / 0.15) * Math.max(0, Math.min(1, (DUR - 0.6 - tt) / 0.4)), sc = 1 + 0.6 * Math.max(0, 1 - tt / 0.18);
      g.save(); g.translate(cx, cy); if (f.p === 1) g.rotate(Math.PI);
      g.translate(0, -h * 0.72); g.scale(sc, sc); g.globalAlpha = a;
      const fs = Math.min(h * 0.26, w * 0.32);
      g.font = `900 ${fs}px "Hiragino Sans", "Yu Gothic UI", "Meiryo", sans-serif`; g.textAlign = "center"; g.textBaseline = "middle";
      g.lineWidth = fs * 0.16; g.strokeStyle = "#1c1206"; g.strokeText("デッキセット！", 0, 0);
      const gr = g.createLinearGradient(0, -fs / 2, 0, fs / 2); gr.addColorStop(0, "#fffbeb"); gr.addColorStop(0.5, "#fde047"); gr.addColorStop(1, "#f59e0b");
      g.shadowColor = "#f59e0b"; g.shadowBlur = 18; g.fillStyle = gr; g.fillText("デッキセット！", 0, 0);
      g.restore();
    }
  }
  if (deckFx.length) requestAnimationFrame(drawDeckFx); else g.clearRect(0, 0, W, H);
}
// 初期画面の幕: 暗くして、デッキを置くマス（各プレイヤーから見て魔法・罠の列の右端）だけ穴を開け、金の枠で光らせる
function drawTitleDim() {
  const T = document.getElementById("title"), cv = T.querySelector("canvas.dim"), spots = T.querySelector(".spots");
  const W = innerWidth, H = innerHeight, dpr = devicePixelRatio, g = cv.getContext("2d");
  cv.width = W * dpr; cv.height = H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const gr = g.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, Math.max(W, H) * 0.6);
  gr.addColorStop(0, "rgba(30,20,60,.86)"); gr.addColorStop(1, "rgba(2,4,12,.96)");
  g.fillStyle = gr; g.fillRect(0, 0, W, H);
  spots.innerHTML = "";
  if (!document.body.classList.contains("grid")) return;
  const L = gridLayout();
  g.globalCompositeOperation = "destination-out";
  for (let r = 0; r < L.rows; r++) for (let c = 0; c < L.cols; c++) {
    if (zoneAt(r, c, L.rows, L.cols) !== "deck") continue;
    const x = L.x0 + c * L.cw, y = L.y0 + r * L.ch, m = -L.cw * 0.02;   // 枠はマスのすぐ外
    g.fillStyle = "#000"; g.beginPath(); g.roundRect(x + m, y + m, L.cw - 2 * m, L.ch - 2 * m, L.cw * 0.06); g.fill();
    const e = document.createElement("div"), p = r < L.rows / 2 ? 1 : 0, k = r * L.cols + c;
    e.className = "deckspot p" + p + (deckReady.has(k) ? " ready" : "");
    e.dataset.cell = k;
    Object.assign(e.style, { left: x + m + "px", top: y + m + "px", width: L.cw - 2 * m + "px", height: L.ch - 2 * m + "px" });
    e.innerHTML = `<span class="lbl">${deckReady.has(k) ? "デッキOK" : "デッキをここに"}</span>`;
    spots.appendChild(e);
  }
  g.globalCompositeOperation = "source-over";
}
addEventListener("resize", () => idleOn && drawTitleDim());
function setIdle(on) {
  idleOn = !!on;
  if (idleOn) drawTitleDim();
  // 帯のボタンが入れ替わるので、長押しのメーターを空に戻す（押したまま隠れたボタンの丸が残らないように）
  document.querySelectorAll(".gband .meter circle, .gband .meter rect").forEach(c => c.setAttribute("stroke-dashoffset", METER_C));
  if (!idleOn) titleHidden = false;
  document.getElementById("title").classList.toggle("show", idleOn && !titleHidden);
  for (const b of document.querySelectorAll(".gband")) b.classList.toggle("idle", idleOn && touchOn);
  clearTimeout(makeTouchButtons._h);
  makeTouchButtons._h = setTimeout(postTouchLayout, 400);   // 見えるボタンが変わったので位置を送り直す
}
let startAnim = 0;
// 派手め: 白い閃光と盤面の揺れ → 金の魔法陣が回りながら開き、光の筋・稲妻・衝撃波・火の粉 → 「DUEL START!」
// → 真ん中でコインを放り上げ（表 = 手前のプレイヤー、裏 = 奥のプレイヤーの先攻）→ 先攻のプレイヤーの色で「〇〇 の先攻！」
function duelStart(ev) {
  setIdle(false);
  duelClear();
  const id = ++startAnim, cv = document.getElementById("startfx"), g = cv.getContext("2d"), dpr = devicePixelRatio;
  const W = innerWidth, H = innerHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  const L = gridLayout(), cx = W / 2, cy = H / 2, R = Math.min(L.cols * L.cw, L.rows * L.ch) * 0.48;
  const COIN = ev.coin_at ?? 3.4, BANNER = COIN + 3.2, END = (ev.total ?? 10.2) - 0.2;
  const tx = document.getElementById("starttxt");
  const setText = (big, sub, cls) => {
    tx.querySelectorAll(".big").forEach(e => e.textContent = big);
    tx.querySelectorAll(".sub").forEach(e => e.textContent = sub);
    tx.className = ""; void tx.offsetWidth; if (cls !== null) tx.className = "show " + (cls || "");
  };
  const first = ev.first ?? 0, fname = (ev.names || [])[first] || `プレイヤー${first + 1}`;
  const pcol = first ? ["#ef4444", "255,90,90"] : ["#3b82f6", "96,165,250"];
  const rnd = Math.random;
  const parts = Array.from({ length: 240 }, () => ({ a: rnd() * 6.283, v: (0.35 + rnd()) * R * 2.2, s: 1.5 + rnd() * 4.5,
    c: ["255,236,150", "255,255,255", "251,146,60", "253,224,71"][rnd() * 4 | 0], life: 0.7 + rnd() * 1.3 }));
  const parts2 = Array.from({ length: 160 }, () => ({ a: rnd() * 6.283, v: (0.3 + rnd()) * R * 1.8, s: 1.5 + rnd() * 4, life: 0.8 + rnd() * 1.2 }));
  const embers = Array.from({ length: 110 }, () => ({ x: rnd() * W, y: rnd() * H, v: 30 + rnd() * 90, s: 1 + rnd() * 3, ph: rnd() * 6.283 }));
  const edgePt = () => { const k = rnd() * 4 | 0, u = rnd(); return [[u * W, 0], [W, u * H], [u * W, H], [0, u * H]][k]; };
  const bolts = [0.12, 0.3, 0.55, 0.8, 1.1, 1.5, 1.9].map((t, i) => ({ t, p: edgePt(), seed: 1000 + i * 77 }));
  const easeBack = k => { const c = 1.9; return 1 + (c + 1) * Math.pow(k - 1, 3) + c * Math.pow(k - 1, 2); };
  // 文字: 0.45 秒で「DUEL START!」が叩きつけられ、コインの前に消える
  setTimeout(() => id === startAnim && setText("DUEL START!", "デュエル開始！", ""), 450);
  setTimeout(() => id === startAnim && setText("", "", null), (COIN - 0.35) * 1000);
  setTimeout(() => {
    if (id !== startAnim) return;
    setText("先攻を決めます", "", "");
    // コインの面は表・裏ではなく、プレイヤーの色と名前（手前 = 青、奥 = 赤）。結果の「表！」「裏！」も出さない
    const nm = i => (ev.names || [])[i] || `P${i + 1}`;
    tableRoll({ kind: "coin", result: ev.result, player: 2, from: "center", scale: 1.9, noText: true, faces: {
      front: { text: nm(0), pal: { hi: "#dbeafe", mid: "#3b82f6", lo: "#1e3a8a", line: "#1e3a8a", ch: "#0b1f4d" } },
      back:  { text: nm(1), pal: { hi: "#fee2e2", mid: "#ef4444", lo: "#7f1d1d", line: "#7f1d1d", ch: "#450a0a" } } } });
  }, COIN * 1000);
  setTimeout(() => id === startAnim && setText("", "", null), (COIN + 2.4) * 1000);
  setTimeout(() => id === startAnim && setText(`${fname} の先攻！`, "", "p" + first), BANNER * 1000);
  setTimeout(() => id === startAnim && setText("", "", null), (END - 0.4) * 1000);
  const ring = (r, w, a, col) => { g.strokeStyle = `rgba(${col},${a})`; g.lineWidth = w; g.beginPath(); g.arc(0, 0, r, 0, 6.283); g.stroke(); };
  const t0 = performance.now();
  (function frame(now) {
    if (id !== startAnim) return;
    const t = (now - t0) / 1000;
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    if (t > END) { shakeBoard(0); return; }
    // 盤面の揺れ（最初と、文字が叩きつけられた時、先攻が出た時）
    const sk = t < 0.9 ? 28 * (1 - t / 0.9) : (t > 0.45 && t < 0.85 ? 18 : 0) + (t > BANNER && t < BANNER + 0.5 ? 16 * (1 - (t - BANNER) / 0.5) : 0);
    shakeBoard(sk);
    // 暗くする（光が白い盤面でも見えるように）
    const dimA = t < COIN - 0.3 ? Math.min(1, t / 0.15) * 0.82 : t < COIN + 0.2 ? 0.82 * (1 - (t - COIN + 0.3) / 0.5) : 0;
    const dimB = t > BANNER - 0.2 && t < END ? Math.min(1, (t - BANNER + 0.2) / 0.3) * Math.min(1, (END - t) / 0.5) * 0.7 : 0;
    const dA = Math.max(dimA, dimB);
    if (dA > 0) { const gr = g.createRadialGradient(cx, cy, R * 0.2, cx, cy, Math.max(W, H) * 0.7);
      gr.addColorStop(0, `rgba(25,10,40,${dA * 0.8})`); gr.addColorStop(1, `rgba(0,0,0,${dA})`); g.fillStyle = gr; g.fillRect(0, 0, W, H); }
    g.globalCompositeOperation = "lighter";
    if (t < COIN) {
      const env = Math.min(1, t / 0.3) * Math.min(1, (COIN - 0.2 - t) / 0.6);
      // 光の筋（回る）
      g.save(); g.translate(cx, cy); g.rotate(t * 0.5);
      for (let i = 0; i < 28; i++) {
        g.rotate(6.283 / 28);
        const L2 = Math.max(W, H), gr = g.createLinearGradient(0, 0, L2, 0), a = (0.22 + 0.12 * Math.sin(t * 6 + i)) * env;
        gr.addColorStop(0, `rgba(255,230,140,${a})`); gr.addColorStop(1, "rgba(255,200,80,0)");
        g.fillStyle = gr; g.beginPath(); g.moveTo(0, 0); g.lineTo(L2, -L2 * 0.035); g.lineTo(L2, L2 * 0.035); g.fill();
      }
      g.restore();
      // 金の魔法陣（3 重、逆向きに回る、開く時に少し行き過ぎて戻る）
      const sc = easeBack(Math.min(1, Math.max(0, (t - 0.1) / 0.55)));
      g.save(); g.translate(cx, cy); g.scale(sc, sc);
      g.save(); g.rotate(t * 0.6);
      ring(R * 0.98, R * 0.025, 0.85 * env, "255,215,90"); ring(R * 0.9, R * 0.01, 0.7 * env, "255,240,170");
      for (let i = 0; i < 48; i++) { g.rotate(6.283 / 48); g.fillStyle = `rgba(255,225,120,${0.8 * env})`; g.fillRect(R * 0.91, -R * 0.006, R * 0.06 * (i % 4 ? 0.5 : 1), R * 0.012); }
      g.restore();
      g.save(); g.rotate(-t * 0.9);
      ring(R * 0.72, R * 0.018, 0.8 * env, "255,200,80");
      g.strokeStyle = `rgba(255,235,150,${0.75 * env})`; g.lineWidth = R * 0.012;
      for (const off of [0, Math.PI / 3]) { g.beginPath(); for (let i = 0; i <= 3; i++) { const a = off + i * 2.094; const x = Math.cos(a) * R * 0.72, y = Math.sin(a) * R * 0.72; i ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke(); }
      for (let i = 0; i < 6; i++) { const a = i * 1.047 + Math.PI / 6; g.beginPath(); g.arc(Math.cos(a) * R * 0.82, Math.sin(a) * R * 0.82, R * 0.06, 0, 6.283); g.stroke(); }
      g.restore();
      g.save(); g.rotate(t * 1.4); ring(R * 0.42, R * 0.014, 0.7 * env, "255,230,140");
      for (let i = 0; i < 8; i++) { g.rotate(0.785); g.fillStyle = `rgba(255,245,200,${0.7 * env})`; g.beginPath(); g.moveTo(R * 0.42, 0); g.lineTo(R * 0.5, -R * 0.03); g.lineTo(R * 0.5, R * 0.03); g.fill(); }
      g.restore();
      // 真ん中の光の玉（脈打つ）
      const core = g.createRadialGradient(0, 0, 0, 0, 0, R * 0.38);
      core.addColorStop(0, `rgba(255,255,240,${0.9 * env})`); core.addColorStop(0.4, `rgba(255,210,90,${0.45 * env * (0.8 + 0.2 * Math.sin(t * 9))})`); core.addColorStop(1, "rgba(255,150,40,0)");
      g.fillStyle = core; g.beginPath(); g.arc(0, 0, R * 0.38, 0, 6.283); g.fill();
      g.restore();
      // 稲妻（盤面の端から真ん中へ）
      for (const b of bolts) {
        const u = t - b.t; if (u < 0 || u > 0.22) continue;
        const a = (1 - u / 0.22) * (Math.sin(u * 90) > -0.3 ? 1 : 0.3);
        drBolt(g, b.p[0], b.p[1], cx, cy, b.seed, 7, a * 0.5); drBolt(g, b.p[0], b.p[1], cx, cy, b.seed, 2.5, a);
      }
      // 衝撃波（文字が叩きつけられた時など）
      for (const [ts, col] of [[0.05, "255,255,255"], [0.45, "255,215,90"], [0.75, "255,180,60"], [1.25, "255,215,90"]]) {
        const u = t - ts; if (u < 0 || u > 1.1) continue;
        g.save(); g.translate(cx, cy); ring(R * (0.2 + u * 2.4), R * 0.05 * (1 - u / 1.1), 0.9 * (1 - u / 1.1), col); g.restore();
      }
      // 火の粉が弾ける
      const u = t - 0.45;
      if (u > 0) for (const p of parts) {
        if (u > p.life) continue;
        const d = p.v * (1 - Math.exp(-u * 2.6)) / 2.6 * 2.6, a = 1 - u / p.life;
        g.fillStyle = `rgba(${p.c},${a})`; g.beginPath(); g.arc(cx + Math.cos(p.a) * d, cy + Math.sin(p.a) * d, p.s, 0, 6.283); g.fill();
      }
    }
    // 漂う火の粉（ずっと）
    const ea = t < COIN ? Math.min(1, t / 0.5) : (t > BANNER ? Math.min(1, (t - BANNER) / 0.3) * Math.min(1, (END - t) / 0.5) : 0);
    if (ea > 0) for (const e of embers) {
      const y = ((e.y - t * e.v) % H + H) % H, x = e.x + Math.sin(t * 2 + e.ph) * 12;
      g.fillStyle = `rgba(255,${t < COIN ? 200 : 230},${t < COIN ? 90 : 230},${0.6 * ea})`; g.beginPath(); g.arc(x, y, e.s, 0, 6.283); g.fill();
    }
    // 最初の白い閃光
    if (t < 0.4) { g.globalCompositeOperation = "source-over"; g.fillStyle = `rgba(255,255,255,${0.95 * (1 - t / 0.4)})`; g.fillRect(0, 0, W, H); g.globalCompositeOperation = "lighter"; }
    // 先攻: プレイヤーの色の光が弾ける
    const v = t - BANNER;
    if (v > 0 && v < 2.2) {
      g.save(); g.translate(cx, cy);
      for (const [ts, w] of [[0, 0.06], [0.2, 0.035], [0.45, 0.02]]) { const q = v - ts; if (q > 0 && q < 1.2) ring(R * (0.15 + q * 2.2), R * w * (1 - q / 1.2), 0.9 * (1 - q / 1.2), pcol[1]); }
      for (const p of parts2) { if (v > p.life) continue; const d = p.v * (1 - Math.exp(-v * 3)), a = 1 - v / p.life;
        g.fillStyle = `rgba(${pcol[1]},${a})`; g.beginPath(); g.arc(Math.cos(p.a) * d, Math.sin(p.a) * d, p.s, 0, 6.283); g.fill(); }
      g.restore();
      if (v < 0.25) { g.globalCompositeOperation = "source-over"; g.fillStyle = `rgba(${pcol[1]},${0.5 * (1 - v / 0.25)})`; g.fillRect(0, 0, W, H); }
    }
    g.globalCompositeOperation = "source-over";
    requestAnimationFrame(frame);
  })(t0);
}
// ---- 決着（ライフが 0 になった）----
let duelAnim = 0;
// 開始の演出（duelStart）と同じ格: 決着の一撃（白い閃光・盤面の揺れ・四方からの稲妻・衝撃波・暗くなって金の 3 重の魔法陣が
// 開き、真ん中の光の玉が膨らむ）→ song_at 秒で魔法陣が玉に吸い込まれ、勝者の色で弾ける（光の柱・輪・火の粉）→
// その後はずっと: ゆっくり回る光の筋（金と勝者の色）・打ち上がる花火・紙吹雪・昇る光の粒。曲の映像は song_at から後ろで流す
function duelEnd(winner, ev = {}) {
  const d = document.getElementById("duel"), SONG = ev.song_at ?? 1.6, wp = ev.wp;
  const wc = wp === 1 ? ["#ef4444", "255,110,110", "#fecaca"] : wp === 0 ? ["#3b82f6", "110,170,255", "#bfdbfe"] : ["#f59e0b", "255,200,90", "#fef3c7"];
  d.querySelectorAll(".who").forEach(e => { e.textContent = `${winner} の勝利！`; e.style.transitionDelay = `${SONG}s`;
    e.style.textShadow = `0 0 3vh ${wc[0]}, 0 0 7vh ${wc[0]}`; e.style.color = wc[2]; });
  d.classList.remove("show"); void d.offsetWidth; d.classList.add("show");
  const id = ++duelAnim;
  setTimeout(() => id === duelAnim && duelVideo(true), SONG * 1000);
  const cv = document.getElementById("duelfx"), g = cv.getContext("2d"), dpr = devicePixelRatio;
  const W = innerWidth, H = innerHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  const cx = W / 2, cy = H / 2, R = Math.min(W, H) * 0.46, rnd = Math.random;
  const bits = Array.from({ length: 170 }, () => ({ x: rnd() * W, y: rnd() * H, v: 40 + rnd() * 90,
    r: rnd() * 6.28, vr: (rnd() - .5) * 6, s: 6 + rnd() * 10, c: ["#fde047", "#f59e0b", "#fff7ed", wc[0], wc[2]][rnd() * 5 | 0] }));
  const edgePt = () => { const k = rnd() * 4 | 0, u = rnd(); return [[u * W, 0], [W, u * H], [u * W, H], [0, u * H]][k]; };
  const bolts = [0.0, 0.08, 0.2, 0.35, 0.55, 0.8, 1.05, 1.3].map((t, i) => ({ t, p: edgePt(), seed: 3000 + i * 91 }));
  const burst = Array.from({ length: 280 }, () => ({ a: rnd() * 6.283, v: (0.3 + rnd()) * R * 2.4, s: 1.5 + rnd() * 5,
    c: rnd() < 0.6 ? wc[1] : ["255,236,150", "255,255,255"][rnd() * 2 | 0], life: 0.8 + rnd() * 1.6 }));
  const embers = Array.from({ length: 120 }, () => ({ x: rnd() * W, y: rnd() * H, v: 25 + rnd() * 70, s: 1 + rnd() * 3, ph: rnd() * 6.283 }));
  let works = [], nextWork = SONG + 0.6;
  const easeBack = k => { const c = 1.9; return 1 + (c + 1) * Math.pow(k - 1, 3) + c * Math.pow(k - 1, 2); };
  const ring = (r, w, a, col) => { g.strokeStyle = `rgba(${col},${a})`; g.lineWidth = Math.max(0.5, w); g.beginPath(); g.arc(0, 0, r, 0, 6.283); g.stroke(); };
  const t0 = performance.now();
  let last = t0;
  (function frame(now) {
    if (id !== duelAnim) { g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H); shakeBoard(0); return; }
    const t = (now - t0) / 1000, dt = Math.min(0.05, (now - last) / 1000); last = now;
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    const v = t - SONG;   // 勝者の光が弾けてから
    shakeBoard(t < 1.0 ? 30 * (1 - t) : v > 0 && v < 0.6 ? 20 * (1 - v / 0.6) : 0);
    // 暗くする（一撃の間は濃く、曲・映像が始まったら映像が見えるくらいに）
    const dA = t < SONG ? Math.min(1, t / 0.2) * 0.85 : 0.85 - 0.5 * Math.min(1, v / 0.8);
    { const gr = g.createRadialGradient(cx, cy, R * 0.2, cx, cy, Math.max(W, H) * 0.7);
      gr.addColorStop(0, `rgba(30,12,40,${dA * 0.7})`); gr.addColorStop(1, `rgba(0,0,0,${dA})`); g.fillStyle = gr; g.fillRect(0, 0, W, H); }
    g.globalCompositeOperation = "lighter";
    if (t < SONG + 0.1) {
      const env = Math.min(1, t / 0.25);
      const implode = t > SONG - 0.35 ? Math.max(0, 1 - (t - SONG + 0.35) / 0.45) : 1;   // 最後に玉へ吸い込まれる
      // 光の筋（速く回る）
      g.save(); g.translate(cx, cy); g.rotate(t * 0.9);
      for (let i = 0; i < 32; i++) {
        g.rotate(6.283 / 32);
        const L2 = Math.max(W, H), gr = g.createLinearGradient(0, 0, L2, 0), a = (0.2 + 0.12 * Math.sin(t * 8 + i)) * env * implode;
        gr.addColorStop(0, `rgba(255,230,140,${a})`); gr.addColorStop(1, "rgba(255,200,80,0)");
        g.fillStyle = gr; g.beginPath(); g.moveTo(0, 0); g.lineTo(L2, -L2 * 0.03); g.lineTo(L2, L2 * 0.03); g.fill();
      }
      g.restore();
      // 金の 3 重の魔法陣
      const sc = easeBack(Math.min(1, Math.max(0, (t - 0.15) / 0.55))) * implode;
      if (sc > 0.01) {
        g.save(); g.translate(cx, cy); g.scale(sc, sc);
        g.save(); g.rotate(t * 0.8);
        ring(R * 0.98, R * 0.025, 0.85 * env, "255,215,90"); ring(R * 0.9, R * 0.01, 0.7 * env, "255,240,170");
        for (let i = 0; i < 60; i++) { g.rotate(6.283 / 60); g.fillStyle = `rgba(255,225,120,${0.8 * env})`; g.fillRect(R * 0.91, -R * 0.006, R * 0.06 * (i % 5 ? 0.5 : 1), R * 0.012); }
        g.restore();
        g.save(); g.rotate(-t * 1.2);
        ring(R * 0.72, R * 0.018, 0.8 * env, "255,200,80");
        g.strokeStyle = `rgba(255,235,150,${0.75 * env})`; g.lineWidth = R * 0.012;
        for (const off of [0, Math.PI / 4]) { g.beginPath(); for (let i = 0; i <= 4; i++) { const a = off + i * 1.571; const x = Math.cos(a) * R * 0.72, y = Math.sin(a) * R * 0.72; i ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke(); }
        for (let i = 0; i < 8; i++) { const a = i * 0.785 + 0.39; g.beginPath(); g.arc(Math.cos(a) * R * 0.82, Math.sin(a) * R * 0.82, R * 0.05, 0, 6.283); g.stroke(); }
        g.restore();
        g.save(); g.rotate(t * 1.8); ring(R * 0.42, R * 0.014, 0.7 * env, "255,230,140");
        for (let i = 0; i < 12; i++) { g.rotate(0.5236); g.fillStyle = `rgba(255,245,200,${0.7 * env})`; g.beginPath(); g.moveTo(R * 0.42, 0); g.lineTo(R * 0.5, -R * 0.025); g.lineTo(R * 0.5, R * 0.025); g.fill(); }
        g.restore();
        g.restore();
      }
      // 真ん中の光の玉（だんだん膨らみ、吸い込む時に一番明るい）
      const cr = R * (0.2 + 0.25 * Math.min(1, t / SONG)) * (1 + 0.08 * Math.sin(t * 14));
      const core = g.createRadialGradient(cx, cy, 0, cx, cy, cr);
      core.addColorStop(0, `rgba(255,255,245,${0.95 * env})`); core.addColorStop(0.45, `rgba(255,210,90,${0.5 * env})`); core.addColorStop(1, "rgba(255,150,40,0)");
      g.fillStyle = core; g.beginPath(); g.arc(cx, cy, cr, 0, 6.283); g.fill();
      // 稲妻（四方の端から真ん中へ）
      for (const b of bolts) {
        const u = t - b.t; if (u < 0 || u > 0.24) continue;
        const a = (1 - u / 0.24) * (Math.sin(u * 90) > -0.3 ? 1 : 0.3);
        drBolt(g, b.p[0], b.p[1], cx, cy, b.seed, 8, a * 0.5); drBolt(g, b.p[0], b.p[1], cx, cy, b.seed, 3, a);
      }
      // 衝撃波
      for (const [ts, col] of [[0.0, "255,255,255"], [0.35, "255,215,90"], [0.8, "255,180,60"]]) {
        const u = t - ts; if (u < 0 || u > 1.1) continue;
        g.save(); g.translate(cx, cy); ring(R * (0.2 + u * 2.6), R * 0.06 * (1 - u / 1.1), 0.9 * (1 - u / 1.1), col); g.restore();
      }
    }
    // 勝者の色で弾ける: 閃光・輪・光の十字・火の粉
    if (v > 0 && v < 2.6) {
      g.save(); g.translate(cx, cy);
      for (const [ts, w] of [[0, 0.07], [0.15, 0.04], [0.35, 0.025], [0.6, 0.015]]) { const q = v - ts; if (q > 0 && q < 1.4) ring(R * (0.1 + q * 2.4), R * w * (1 - q / 1.4), 0.95 * (1 - q / 1.4), q < 0.2 ? "255,255,255" : wc[1]); }
      const fl = Math.max(0, 1 - v / 1.2);
      for (const a of [0, 1.571, 0.785, 2.356]) {   // 光の十字（長い光の筋）
        g.save(); g.rotate(a); const gr = g.createLinearGradient(-Math.max(W, H), 0, Math.max(W, H), 0);
        gr.addColorStop(0, `rgba(${wc[1]},0)`); gr.addColorStop(0.5, `rgba(255,255,255,${(a % 1.571 ? 0.45 : 0.85) * fl})`); gr.addColorStop(1, `rgba(${wc[1]},0)`);
        g.fillStyle = gr; g.fillRect(-Math.max(W, H), -R * 0.02 * (1 + 2 * fl), Math.max(W, H) * 2, R * 0.04 * (1 + 2 * fl)); g.restore();
      }
      for (const p of burst) { if (v > p.life) continue; const dd = p.v * (1 - Math.exp(-v * 2.8)), a = 1 - v / p.life;
        g.fillStyle = `rgba(${p.c},${a})`; g.beginPath(); g.arc(Math.cos(p.a) * dd, Math.sin(p.a) * dd + v * v * 20, p.s, 0, 6.283); g.fill(); }
      g.restore();
      if (v < 0.3) { g.globalCompositeOperation = "source-over"; g.fillStyle = `rgba(255,255,255,${0.85 * (1 - v / 0.3)})`; g.fillRect(0, 0, W, H); g.globalCompositeOperation = "lighter"; }
    }
    if (v > 0) {
      const ea = Math.min(1, v / 1.0);
      // ゆっくり回る光の筋（金と勝者の色を交互に）
      g.save(); g.translate(cx, cy); g.rotate(t * 0.18);
      for (let i = 0; i < 16; i++) {
        g.rotate(Math.PI / 8);
        const L2 = Math.max(W, H), gr = g.createLinearGradient(0, 0, L2, 0);
        gr.addColorStop(0, `rgba(${i % 2 ? wc[1] : "253,224,71"},${0.22 * ea})`); gr.addColorStop(1, "rgba(253,224,71,0)");
        g.fillStyle = gr; g.beginPath(); g.moveTo(0, 0); g.lineTo(L2, -H * 0.05); g.lineTo(L2, H * 0.05); g.fill();
      }
      g.restore();
      // 花火（盤面のあちこちで、勝者の色と金）
      if (t > nextWork) {
        nextWork = t + 0.55 + rnd() * 0.6;
        const col = rnd() < 0.55 ? wc[1] : ["255,220,120", "255,255,255", "255,170,90"][rnd() * 3 | 0];
        works.push({ t: t, x: W * (0.15 + rnd() * 0.7), y: H * (0.15 + rnd() * 0.7), r: R * (0.25 + rnd() * 0.25), col,
                     n: Array.from({ length: 48 }, (_, k) => ({ a: k / 48 * 6.283 + rnd() * 0.1, v: 0.75 + rnd() * 0.35 })) });
      }
      works = works.filter(w => t - w.t < 1.6);
      for (const w of works) {
        const u = t - w.t, a = Math.max(0, 1 - u / 1.6), k = 1 - Math.exp(-u * 4);
        if (u < 0.12) { const gr = g.createRadialGradient(w.x, w.y, 0, w.x, w.y, w.r * 0.5);
          gr.addColorStop(0, `rgba(255,255,255,${0.9 * (1 - u / 0.12)})`); gr.addColorStop(1, `rgba(${w.col},0)`); g.fillStyle = gr; g.beginPath(); g.arc(w.x, w.y, w.r * 0.5, 0, 6.283); g.fill(); }
        for (const p of w.n) {
          const dd = w.r * p.v * k, x = w.x + Math.cos(p.a) * dd, y = w.y + Math.sin(p.a) * dd + u * u * w.r * 0.25;
          g.strokeStyle = `rgba(${w.col},${a * 0.7})`; g.lineWidth = 2;
          g.beginPath(); g.moveTo(x, y); g.lineTo(x - Math.cos(p.a) * w.r * 0.12 * (1 - u / 1.6), y - Math.sin(p.a) * w.r * 0.12 * (1 - u / 1.6)); g.stroke();
          g.fillStyle = `rgba(255,250,230,${a})`; g.beginPath(); g.arc(x, y, 2.2 * (0.5 + a), 0, 6.283); g.fill();
        }
      }
      // 昇る光の粒
      for (const e of embers) {
        const y = ((e.y - t * e.v) % H + H) % H, x = e.x + Math.sin(t * 2 + e.ph) * 12;
        g.fillStyle = `rgba(${e.ph > 3 ? wc[1] : "255,225,150"},${0.55 * ea})`; g.beginPath(); g.arc(x, y, e.s, 0, 6.283); g.fill();
      }
      // 紙吹雪
      g.globalCompositeOperation = "source-over";
      for (const b of bits) {
        b.y += b.v * dt; b.r += b.vr * dt;
        if (b.y > H + 20) { b.y = -20; b.x = rnd() * W; }
        g.save(); g.globalAlpha = ea; g.translate(b.x, b.y); g.rotate(b.r); g.fillStyle = b.c; g.fillRect(-b.s / 2, -b.s / 4, b.s, b.s / 2); g.restore();
      }
    }
    // 最初の白い閃光
    if (t < 0.35) { g.globalCompositeOperation = "source-over"; g.fillStyle = `rgba(255,255,255,${0.95 * (1 - t / 0.35)})`; g.fillRect(0, 0, W, H); }
    g.globalCompositeOperation = "source-over";
    requestAnimationFrame(frame);
  })(t0);
}
// 決着の曲の映像: assets/videos/duel_end.* があれば、決着の演出の背景で流す（音は Python 側で鳴らす）
function duelVideo(on) {
  const v = clips["duel_end"], d = document.getElementById("duel");
  if (!v) return;
  if (on) {
    if (v.parentNode !== d) d.prepend(v);
    v.onended = () => v.classList.remove("show");
    v.currentTime = 0; v.play().catch(() => {}); v.classList.add("show");
  } else { v.pause(); v.classList.remove("show"); }
}
function duelClear() {
  duelVideo(false);
  duelAnim++;
  document.getElementById("duel").classList.remove("show");
}

