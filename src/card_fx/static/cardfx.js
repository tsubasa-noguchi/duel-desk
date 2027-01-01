// カード別の演出（ステージ）。effects/<種類>/<名前>/effect.json の "fx": [[開始秒, 部品, {引数}], ...] を重ねて描く。
// 座標: 部品は「置き場所」（at: src = そのカード、tgt = 対象のマス（エンジンが決める）、board = 盤面の真ん中、
// own / opp = 自分・相手の陣地の真ん中、ownband / oppband = 自分・相手側の盤面の端）を原点に、持ち主から見た向き
// （上 = -y = 相手側）で描く。S = マスの長辺。暗くする・光るのは盤面の中だけ（ボタンにかけない）。
"use strict";
const CFX_BASE = window.CFX_BASE || "/fx/";   // 図鑑（web/）では "fx/"
const CFX = { table: {}, rev: 0, parts: {}, loading: null };   // parts: 演出の名前 → その演出だけの部品（effect.js）
// 表と effect.js を読む。エンジンから来た rev が新しければ（effects/ を書き直したら）読み直す
function cfxLoad(rev) {
  if (rev && rev <= CFX.rev) return Promise.resolve();
  return CFX.loading ||= fetch(CFX_BASE + "table").then(r => r.json()).then(async j => {
    const parts = CFX.parts; CFX.parts = {};
    await Promise.all(Object.keys(j.cards).filter(k => j.cards[k].js).map(k => new Promise(done => {
      const s = document.createElement("script");
      s.src = `${CFX_BASE}effect/${k}.js?rev=${j.rev}`; s.onload = s.onerror = () => { s.remove(); done(); };
      document.head.append(s);
    })));
    for (const k in parts) if (!CFX.parts[k] && j.cards[k]?.js) CFX.parts[k] = parts[k];   // 書き間違いで読めない間は、前のまま
    CFX.table = j.cards; CFX.rev = j.rev;
  }).catch(() => {}).finally(() => { CFX.loading = null; });
}
// effect.js の中の part("名前", (g, o) => { … })。原点 = 置き場所（at）、上 = 相手側（持ち主から見た向き）
//   o.t 始まってからの秒 / o.u 0→1 の進み具合 / o.S マスの大きさ / o.W・o.H 盤面の幅・高さ / o.p effect.json の引数
//   o.keep 次のコマまで取っておける入れ物 / o.rnd() 0〜1（毎コマ同じ順に同じ数。位置を散らす時に使う）
function cfxPartFor(fx) {
  return (name, draw) => {
    (CFX.parts[fx] ||= {})[name] = (g, f, lt, p, [x, y], c) => {
      const B = f.bounds;
      g.translate(x, y); if (f.flip) g.rotate(Math.PI);
      draw(g, { t: lt, u: clamp(lt / p.d), S: f.S, W: B.x1 - B.x0, H: B.y1 - B.y0, p, keep: c, rnd: rng(p.seed || 7), color: col });
    };
  };
}
cfxLoad();

const CFX_COL = {
  red: "255,60,50", darkred: "150,10,20", blood: "190,0,30", fire: "255,120,20", orange: "255,150,40", gold: "255,210,90",
  yellow: "255,240,120", white: "255,255,255", ice: "200,235,255", blue: "90,150,255", cyan: "80,230,255",
  teal: "40,200,170", green: "70,220,110", lime: "180,255,80", purple: "160,70,255", violet: "200,120,255",
  pink: "255,120,200", magenta: "255,60,200", black: "10,0,20", brown: "150,100,60", gray: "160,160,170",
  silver: "215,225,235", crimson: "220,20,60", sand: "220,190,120", dark: "60,20,90", sky: "150,210,255", toxic: "140,255,60",
};
const col = c => CFX_COL[c] || c || "255,255,255";
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const easeOut = x => 1 - Math.pow(1 - clamp(x), 3);
const easeIn = x => Math.pow(clamp(x), 2.2);
// 出て消える: 最初 fi 秒で現れ、最後 fo 秒で消える
const fadeA = (t, d, fi = 0.12, fo = 0.4) => clamp(Math.min(t / fi, (d - t) / fo));
function rng(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

// ---- 置き場所 -------------------------------------------------------------------------------
function cfxAnchors(f, at) {
  const B = f.bounds, midY = (B.y0 + B.y1) / 2, midX = (B.x0 + B.x1) / 2;
  const own = f.flip ? (B.y0 + midY) / 2 : (midY + B.y1) / 2, opp = f.flip ? (midY + B.y1) / 2 : (B.y0 + midY) / 2;
  switch (at) {
    case "tgt": return f.tg.length ? f.tg : [[midX, f.ownTgt ? own : opp]];   // 対象がない時は、自分の対象なら自分の陣地
    case "tgt1": return f.tg.length ? [f.tg[0]] : [[midX, f.ownTgt ? own : opp]];
    case "board": return [[midX, midY]];
    case "zst": return f.zones.st || [];        // 両方のプレイヤーの魔法・罠ゾーンのマス全部（カードが無くても）
    case "zmon": return f.zones.monster || [];  // 両方のプレイヤーのモンスターゾーンのマス全部
    case "ownext": {   // 持ち主の融合デッキのマス（持ち主の陣地の側の extra）
      const ex = f.zones.extra || []; if (!ex.length) return [[midX, own]];
      return [ex.slice().sort((a, b) => Math.abs(a[1] - own) - Math.abs(b[1] - own))[0]];
    }
    case "own": return [[midX, own]];
    case "opp": return [[midX, opp]];
    case "ownband": return [[midX, f.flip ? B.y0 : B.y1]];
    case "oppband": return [[midX, f.flip ? B.y1 : B.y0]];
    default: return [[f.cx, f.cy]];
  }
}
// 画面の座標 → 持ち主から見た向きの相対座標（原点 ox, oy）
const toLocal = (f, x, y, ox, oy) => (f.flip ? [ox - x, oy - y] : [x - ox, y - oy]);


// ---- ドラゴンの全身（真上から見た、盤面の上を飛ぶ姿。オリジナルの意匠）--------------------------------------------
// kind: white（白い体・青い目）/ black（黒い体・赤い目・棘）/ ultimate（白・首が 3 本）。持ち主から見て前（相手側）へ頭。
// 胸を原点に、首と頭は前へ、胴と尾は後ろへ。翼は肩から。羽ばたき・尾の揺れ・首を引いて突き出す・口元の光
const DRAGON_PAL = {
  white: { body: "232,238,248", shade: "120,140,175", hi: "255,255,255", edge: "70,90,130", mem: "150,190,255", mem2: "220,235,255",
           bone: "235,242,255", eye: "70,200,255", spike: "200,212,232", glow: "150,210,255", claw: "60,80,120", rim: "160,210,255" },
  black: { body: "52,42,50", shade: "10,6,10", hi: "135,110,125", edge: "5,0,5", mem: "30,4,10", mem2: "105,16,26",
           bone: "85,65,72", eye: "255,40,30", spike: "110,85,95", glow: "255,60,40", claw: "200,190,190", rim: "255,70,50" },
};
function dragonBody(g, L, pts, w, P, a) {
  // 輪郭の左右
  const left = [], right = [];
  for (let i = 0; i < pts.length; i++) {
    const [x, y, an] = pts[i], nx = Math.cos(an), ny = Math.sin(an), ww = w[i] * L;
    left.push([x - nx * ww, y - ny * ww]); right.push([x + nx * ww, y + ny * ww]);
  }
  g.beginPath(); g.moveTo(...left[0]);
  for (const q of left) g.lineTo(...q);
  for (let i = right.length - 1; i >= 0; i--) g.lineTo(...right[i]);
  g.closePath();
  g.save(); g.shadowColor = `rgba(${P.rim},${a * 0.9})`; g.shadowBlur = L * 0.05;   // 縁の光（暗い盤面でも形が見える）
  g.fillStyle = `rgba(${P.body},${a})`; g.fill(); g.restore();
  g.lineWidth = Math.max(1, L * 0.008); g.strokeStyle = `rgba(${P.edge},${a * 0.9})`; g.stroke();
  // 影（片側）と背骨のつや
  g.save(); g.clip();
  g.lineCap = "round"; g.lineJoin = "round";
  g.beginPath(); right.forEach((q, i) => (i ? g.lineTo(...q) : g.moveTo(...q)));
  g.strokeStyle = `rgba(${P.shade},${a * 0.55})`; g.lineWidth = L * 0.06; g.stroke();
  g.beginPath(); pts.forEach(([x, y, an], i) => { const nx = Math.cos(an) * L * 0.012, ny = Math.sin(an) * L * 0.012; i ? g.lineTo(x - nx, y - ny) : g.moveTo(x - nx, y - ny); });
  g.strokeStyle = `rgba(${P.hi},${a * 0.5})`; g.lineWidth = L * 0.035; g.stroke();
  // うろこ（背中の横じま）
  g.strokeStyle = `rgba(${P.shade},${a * 0.35})`; g.lineWidth = Math.max(1, L * 0.005);
  for (let i = 2; i < pts.length - 2; i += 1) {
    const [x, y, an] = pts[i], ww = w[i] * L * 0.85, nx = Math.cos(an), ny = Math.sin(an);
    g.beginPath(); g.moveTo(x - nx * ww, y - ny * ww); g.quadraticCurveTo(x - ny * ww * 0.5, y + nx * ww * 0.5, x + nx * ww, y + ny * ww); g.stroke();
  }
  g.restore();
}
function dragonSpikes(g, L, pts, w, P, a, big) {
  g.fillStyle = `rgba(${P.spike},${a})`; g.strokeStyle = `rgba(${P.edge},${a * 0.8})`; g.lineWidth = Math.max(1, L * 0.004);
  for (let i = 1; i < pts.length - 1; i += 2) {
    const [x, y, an] = pts[i], h = L * (big ? 0.05 : 0.025) * Math.min(1, w[i] / 0.05 + 0.3), b = L * 0.012;
    const dx = -Math.sin(an), dy = Math.cos(an);   // 後ろ向き（尾の方）
    g.beginPath(); g.moveTo(x - Math.cos(an) * b, y - Math.sin(an) * b); g.lineTo(x + dx * h, y + dy * h);
    g.lineTo(x + Math.cos(an) * b, y + Math.sin(an) * b); g.closePath(); g.fill(); g.stroke();
  }
}
// 線（[x, y] の並び）に沿って、頭→尾の向きの角度を付ける
function withAngles(arr) {
  return arr.map(([x, y], i) => {
    const [x0, y0] = arr[Math.max(0, i - 1)], [x1, y1] = arr[Math.min(arr.length - 1, i + 1)];
    return [x, y, Math.atan2(y1 - y0, x1 - x0) - Math.PI / 2 + Math.PI];
  });
}
function dragonWing(g, L, side, flap, P, a, kind, lt) {
  // 肩（胸の横）→ 肘 → 手首 → 指先（4 本、後ろへ広がる）。羽ばたきで開き方と前後が変わる
  const sp = L * (1.05 + 0.1 * (kind === "black")) * (0.55 + 0.45 * flap), fw = (1 - flap) * 0.18;
  const S0 = [side * L * 0.07, L * 0.02];
  const elbow = [side * sp * 0.36, -L * (0.2 - fw * 0.4)], wrist = [side * sp * 0.62, -L * (0.3 - fw)];
  const tips = [[1.0, -0.22 + fw * 0.6], [1.02, 0.1 + fw * 0.4], [0.86, 0.38 + fw * 0.2], [0.56, 0.55]].map(([u, v]) => [side * sp * u, L * v]);
  const back = [side * L * 0.06, L * 0.42];
  // 膜（指の間はたるむ）
  const gr = g.createRadialGradient(wrist[0], wrist[1], 0, wrist[0], wrist[1], sp * 0.9);
  gr.addColorStop(0, `rgba(${P.mem2},${a * (kind === "black" ? 0.85 : 0.6)})`); gr.addColorStop(1, `rgba(${P.mem},${a * (kind === "black" ? 0.9 : 0.45)})`);
  g.beginPath(); g.moveTo(...S0); g.lineTo(...elbow); g.lineTo(...wrist); g.lineTo(...tips[0]);
  for (let i = 1; i < tips.length; i++) {
    const [ax, ay] = tips[i - 1], [bx, by] = tips[i], mx = (ax + bx) / 2, my = (ay + by) / 2;
    g.quadraticCurveTo(mx + (wrist[0] - mx) * 0.28, my + (wrist[1] - my) * 0.28, bx, by);
  }
  { const [ax, ay] = tips[tips.length - 1], mx = (ax + back[0]) / 2, my = (ay + back[1]) / 2; g.quadraticCurveTo(mx + (wrist[0] - mx) * 0.2, my + (wrist[1] - my) * 0.2, ...back); }
  g.closePath(); g.save(); g.shadowColor = `rgba(${P.rim},${a * 0.7})`; g.shadowBlur = L * 0.04; g.fillStyle = gr; g.fill(); g.restore();
  g.strokeStyle = `rgba(${kind === "black" ? P.rim : P.edge},${a * (kind === "black" ? 0.5 : 0.8)})`; g.lineWidth = Math.max(1, L * 0.006); g.stroke();
  // 骨（腕と指）
  g.lineCap = "round"; g.strokeStyle = `rgba(${P.bone},${a})`;
  g.lineWidth = L * 0.03; g.beginPath(); g.moveTo(...S0); g.lineTo(...elbow); g.lineTo(...wrist); g.stroke();
  g.lineWidth = L * 0.014;
  for (const t of tips) { g.beginPath(); g.moveTo(...wrist); g.quadraticCurveTo((wrist[0] + t[0]) / 2 + side * L * 0.02, (wrist[1] + t[1]) / 2 - L * 0.02, ...t); g.stroke(); }
  // 手首の爪
  g.fillStyle = `rgba(${P.claw},${a})`;
  g.beginPath(); g.moveTo(wrist[0], wrist[1]); g.lineTo(wrist[0] + side * L * 0.02, wrist[1] - L * 0.07); g.lineTo(wrist[0] + side * L * 0.04, wrist[1] - L * 0.005); g.fill();
  if (kind === "black") {   // 黒竜: 骨の縁に赤い筋
    g.strokeStyle = `rgba(255,50,40,${a * 0.45})`; g.lineWidth = L * 0.004;
    for (const t of tips) { g.beginPath(); g.moveTo(...wrist); g.lineTo(...t); g.stroke(); }
  }
}
function dragonHead(g, L, x, y, an, P, a, kind, mouth, eyeGlow) {
  // an: 頭の向き（0 = 前 −y）。mouth: 0〜1 口元の光
  g.save(); g.translate(x, y); g.rotate(an);
  const H = L * (kind === "black" ? 0.3 : 0.32), W = L * 0.1;
  // 角（後ろへ反る）
  g.fillStyle = `rgba(${P.spike},${a})`; g.strokeStyle = `rgba(${P.edge},${a * 0.8})`; g.lineWidth = Math.max(1, L * 0.004);
  for (const sd of [1, -1]) {
    g.beginPath(); g.moveTo(sd * W * 0.55, H * 0.05); g.quadraticCurveTo(sd * W * 1.6, H * 0.35, sd * W * 1.3, H * (kind === "black" ? 0.95 : 1.05));
    g.quadraticCurveTo(sd * W * 1.1, H * 0.4, sd * W * 0.25, H * 0.2); g.closePath(); g.fill(); g.stroke();
    if (kind === "black") {   // 黒竜: 頬の棘
      g.beginPath(); g.moveTo(sd * W * 0.8, -H * 0.15); g.lineTo(sd * W * 1.7, -H * 0.05); g.lineTo(sd * W * 0.85, H * 0.0); g.closePath(); g.fill(); g.stroke();
    }
  }
  // 頭（鼻先へ細く、頬が張る）
  g.beginPath(); g.moveTo(0, -H);
  g.bezierCurveTo(W * 0.45, -H * 0.95, W * 0.55, -H * 0.55, W * 0.75, -H * 0.25);
  g.bezierCurveTo(W * 1.0, -H * 0.05, W * 0.9, H * 0.25, W * 0.4, H * 0.35);
  g.lineTo(-W * 0.4, H * 0.35);
  g.bezierCurveTo(-W * 0.9, H * 0.25, -W * 1.0, -H * 0.05, -W * 0.75, -H * 0.25);
  g.bezierCurveTo(-W * 0.55, -H * 0.55, -W * 0.45, -H * 0.95, 0, -H);
  const gr = g.createLinearGradient(-W, 0, W, 0);
  gr.addColorStop(0, `rgba(${P.hi},${a})`); gr.addColorStop(0.45, `rgba(${P.body},${a})`); gr.addColorStop(1, `rgba(${P.shade},${a})`);
  g.fillStyle = gr; g.fill(); g.lineWidth = Math.max(1, L * 0.007); g.strokeStyle = `rgba(${P.edge},${a})`; g.stroke();
  // 鼻すじ・鼻の穴
  g.strokeStyle = `rgba(${P.shade},${a * 0.6})`; g.lineWidth = Math.max(1, L * 0.006);
  g.beginPath(); g.moveTo(0, -H * 0.9); g.lineTo(0, H * 0.1); g.stroke();
  g.fillStyle = `rgba(${P.edge},${a})`;
  for (const sd of [1, -1]) { g.beginPath(); g.ellipse(sd * W * 0.2, -H * 0.82, W * 0.07, W * 0.12, sd * 0.4, 0, 7); g.fill(); }
  // 目（光る切れ長）
  for (const sd of [1, -1]) {
    glow(g, sd * W * 0.62, -H * 0.18, W * (0.35 + eyeGlow * 0.3), P.eye, a * (0.35 + 0.3 * eyeGlow));
    g.fillStyle = `rgba(${P.eye},${a})`;
    g.beginPath(); g.ellipse(sd * W * 0.62, -H * 0.18, W * 0.22, W * 0.09, sd * -0.5, 0, 7); g.fill();
    g.fillStyle = `rgba(255,255,255,${a * 0.9})`; g.beginPath(); g.ellipse(sd * W * 0.6, -H * 0.19, W * 0.08, W * 0.035, sd * -0.5, 0, 7); g.fill();
  }
  // 口元の光（ブレスを溜める・吐く）
  if (mouth > 0) {
    glow(g, 0, -H * 1.02, L * (0.06 + 0.12 * mouth), P.glow, a * mouth);
    glow(g, 0, -H * 1.02, L * (0.025 + 0.05 * mouth), "white", a * mouth);
  }
  g.restore();
}
function dragonNeck(g, L, base, ang, len, ext, P, a, kind, lt, seed) {
  // 胸（base）から前へ。ext: 首の伸び（引く 0.75 〜 突き出す 1.1）。S 字に少しうねる
  const n = 12, pts = [];
  for (let i = 0; i <= n; i++) {
    const u = i / n, sw = Math.sin(u * 3.2 + lt * 2.4 + seed) * L * 0.035 * u * (1.2 - ext * 0.4);
    const d = len * ext * u;
    pts.push([base[0] + Math.sin(ang) * d + Math.cos(ang) * sw, base[1] - Math.cos(ang) * d + Math.sin(ang) * sw]);
  }
  const P2 = withAngles([...pts].reverse());   // 頭 → 胸
  const w = P2.map((_, i) => 0.055 + 0.055 * (i / n) ** 1.5);
  dragonBody(g, L, P2, w, P, a);
  dragonSpikes(g, L, P2.slice(2), w.slice(2), P, a, kind === "black");
  const [hx, hy] = pts[n], [px, py] = pts[n - 1];
  return [hx, hy, Math.atan2(hx - px, -(hy - py))];
}
function dragonLeg(g, L, x, y, side, fwd, P, a) {
  g.save(); g.translate(x, y); g.scale(side, 1);
  g.strokeStyle = `rgba(${P.body},${a})`; g.lineCap = "round"; g.lineWidth = L * 0.035;
  g.beginPath(); g.moveTo(0, 0); g.quadraticCurveTo(L * 0.08, fwd * L * 0.02, L * 0.1, fwd * L * 0.07); g.stroke();
  g.strokeStyle = `rgba(${P.edge},${a * 0.6})`; g.lineWidth = Math.max(1, L * 0.004); g.stroke();
  g.strokeStyle = `rgba(${P.claw},${a})`; g.lineWidth = L * 0.008;
  for (const k of [-1, 0, 1]) { g.beginPath(); g.moveTo(L * 0.1, fwd * L * 0.07); g.lineTo(L * (0.1 + 0.03 * k), fwd * L * 0.07 + fwd * L * 0.04); g.stroke(); }
  g.restore();
}
// ---- 形（原点が真ん中、大きさ s） ---------------------------------------------------------------
function shStar(g, s, k = 5, inner = 0.45) {
  g.beginPath();
  for (let i = 0; i < 2 * k; i++) { const a = -Math.PI / 2 + i * Math.PI / k, r = i % 2 ? s * inner : s; i ? g.lineTo(r * Math.cos(a), r * Math.sin(a)) : g.moveTo(r * Math.cos(a), r * Math.sin(a)); }
  g.closePath(); g.fill();
}
function shHeart(g, s) {
  g.beginPath(); g.moveTo(0, s * 0.35);
  g.bezierCurveTo(-s * 1.1, -s * 0.35, -s * 0.45, -s * 1.05, 0, -s * 0.45);
  g.bezierCurveTo(s * 0.45, -s * 1.05, s * 1.1, -s * 0.35, 0, s * 0.35); g.fill();
}
function shTwinkle(g, s) {
  g.beginPath(); g.moveTo(0, -s); g.quadraticCurveTo(0, 0, s, 0); g.quadraticCurveTo(0, 0, 0, s);
  g.quadraticCurveTo(0, 0, -s, 0); g.quadraticCurveTo(0, 0, 0, -s); g.fill();
}
function shLeaf(g, s) { g.beginPath(); g.moveTo(0, -s); g.quadraticCurveTo(s * 0.7, 0, 0, s); g.quadraticCurveTo(-s * 0.7, 0, 0, -s); g.fill(); }
function shFeather(g, s) {
  shLeaf(g, s);
  g.save(); g.globalAlpha *= 0.6; g.lineWidth = Math.max(1, s * 0.08); g.strokeStyle = "rgba(255,255,255,0.8)";
  g.beginPath(); g.moveTo(0, -s); g.lineTo(0, s * 1.2); g.stroke(); g.restore();
}
function shNote(g, s) {
  g.beginPath(); g.ellipse(0, s * 0.5, s * 0.35, s * 0.25, -0.4, 0, 7); g.fill();
  g.fillRect(s * 0.25, -s * 0.8, s * 0.1, s * 1.3);
  g.beginPath(); g.moveTo(s * 0.35, -s * 0.8); g.quadraticCurveTo(s * 0.8, -s * 0.5, s * 0.6, -s * 0.1); g.lineTo(s * 0.35, -s * 0.45); g.fill();
}
function shFlame(g, s) {
  g.beginPath(); g.moveTo(0, -s * 1.3);
  g.bezierCurveTo(s * 0.5, -s * 0.5, s * 0.75, s * 0.1, 0, s * 0.6);
  g.bezierCurveTo(-s * 0.75, s * 0.1, -s * 0.5, -s * 0.5, 0, -s * 1.3); g.fill();
}
function shBat(g, s) {
  g.beginPath(); g.moveTo(0, -s * 0.2);
  g.quadraticCurveTo(s * 0.4, -s * 0.7, s * 1.1, -s * 0.4); g.quadraticCurveTo(s * 0.8, -s * 0.1, s * 0.9, s * 0.25);
  g.quadraticCurveTo(s * 0.5, 0, s * 0.3, s * 0.3); g.quadraticCurveTo(s * 0.1, s * 0.05, 0, s * 0.35);
  g.quadraticCurveTo(-s * 0.1, s * 0.05, -s * 0.3, s * 0.3); g.quadraticCurveTo(-s * 0.5, 0, -s * 0.9, s * 0.25);
  g.quadraticCurveTo(-s * 0.8, -s * 0.1, -s * 1.1, -s * 0.4); g.quadraticCurveTo(-s * 0.4, -s * 0.7, 0, -s * 0.2); g.fill();
}
function shSkull(g, s) {
  g.beginPath(); g.arc(0, -s * 0.15, s * 0.7, Math.PI * 0.85, Math.PI * 2.15); g.lineTo(s * 0.4, s * 0.7); g.lineTo(-s * 0.4, s * 0.7); g.closePath(); g.fill();
  g.save(); g.globalCompositeOperation = "destination-out";
  g.beginPath(); g.arc(-s * 0.28, -s * 0.1, s * 0.18, 0, 7); g.arc(s * 0.28, -s * 0.1, s * 0.18, 0, 7); g.fill(); g.restore();
}
function shDrop(g, s) { g.beginPath(); g.moveTo(0, -s); g.quadraticCurveTo(s * 0.8, s * 0.2, 0, s * 0.6); g.quadraticCurveTo(-s * 0.8, s * 0.2, 0, -s); g.fill(); }
function shRock(g, s, r) { g.beginPath(); for (let i = 0; i < 7; i++) { const a = i / 7 * 6.28, rr = s * (0.6 + 0.4 * ((i * 37 + r) % 10) / 10); i ? g.lineTo(rr * Math.cos(a), rr * Math.sin(a)) : g.moveTo(rr * Math.cos(a), rr * Math.sin(a)); } g.closePath(); g.fill(); }
function shCard(g, s) { g.fillRect(-s * 0.34, -s * 0.5, s * 0.68, s); g.save(); g.globalAlpha *= 0.5; g.fillStyle = "rgba(255,255,255,.7)"; g.fillRect(-s * 0.25, -s * 0.4, s * 0.5, s * 0.4); g.restore(); }
function shVirus(g, s, ph) {
  g.beginPath(); g.arc(0, 0, s * 0.55, 0, 7); g.fill();
  g.lineWidth = Math.max(1, s * 0.1);
  for (let i = 0; i < 8; i++) { const a = i / 8 * 6.28 + ph; g.beginPath(); g.moveTo(Math.cos(a) * s * 0.5, Math.sin(a) * s * 0.5); g.lineTo(Math.cos(a) * s, Math.sin(a) * s); g.stroke(); g.beginPath(); g.arc(Math.cos(a) * s, Math.sin(a) * s, s * 0.12, 0, 7); g.fill(); }
}
function shGear(g, s, teeth = 10) {
  g.beginPath();
  for (let i = 0; i < teeth * 2; i++) {
    const a0 = i / (teeth * 2) * 6.28, a1 = (i + 1) / (teeth * 2) * 6.28, r = i % 2 ? s * 0.78 : s;
    g.lineTo(r * Math.cos(a0), r * Math.sin(a0)); g.lineTo(r * Math.cos(a1), r * Math.sin(a1));
  }
  g.closePath(); g.moveTo(s * 0.3, 0); g.arc(0, 0, s * 0.3, 0, 7, true); g.fill("evenodd");
}
function shFluff(g, s) {   // ふわふわの毛玉（クリボー・増殖・スケープゴート）
  for (let i = 0; i < 12; i++) { const a = i / 12 * 6.28; g.beginPath(); g.arc(Math.cos(a) * s * 0.65, Math.sin(a) * s * 0.65, s * 0.38, 0, 7); g.fill(); }
  g.beginPath(); g.arc(0, 0, s * 0.75, 0, 7); g.fill();
}
const SHAPES = {
  spark: (g, s) => { g.beginPath(); g.arc(0, 0, s * 0.35, 0, 7); g.fill(); },
  star: (g, s) => shStar(g, s), heart: shHeart, twinkle: shTwinkle, leaf: shLeaf, feather: shFeather, note: shNote,
  flame: shFlame, ember: (g, s) => { g.beginPath(); g.arc(0, 0, s * 0.25, 0, 7); g.fill(); }, bat: shBat, skull: shSkull,
  shard: (g, s) => { g.beginPath(); g.moveTo(0, -s); g.lineTo(s * 0.45, s * 0.2); g.lineTo(-s * 0.1, s * 0.7); g.lineTo(-s * 0.4, -s * 0.1); g.closePath(); g.fill(); },
  drop: shDrop, rock: (g, s, r) => shRock(g, s, r), card: shCard, virus: (g, s, r, ph) => shVirus(g, s, ph),
  gear: (g, s) => shGear(g, s, 8), fluff: shFluff, petal: (g, s) => { g.beginPath(); g.ellipse(0, 0, s * 0.35, s * 0.7, 0.5, 0, 7); g.fill(); },
  snow: (g, s) => { g.lineWidth = Math.max(1, s * 0.15); g.strokeStyle = g.fillStyle; for (let i = 0; i < 3; i++) { g.rotate(Math.PI / 3); g.beginPath(); g.moveTo(-s, 0); g.lineTo(s, 0); g.stroke(); } },
  bubble: (g, s) => { g.lineWidth = Math.max(1, s * 0.15); g.strokeStyle = g.fillStyle; g.beginPath(); g.arc(0, 0, s, 0, 7); g.stroke(); g.beginPath(); g.arc(-s * 0.35, -s * 0.35, s * 0.2, 0, 7); g.fill(); },
  smoke: (g, s) => { const gr = g.createRadialGradient(0, 0, 0, 0, 0, s); gr.addColorStop(0, g.fillStyle); gr.addColorStop(1, "rgba(0,0,0,0)"); g.fillStyle = gr; g.beginPath(); g.arc(0, 0, s, 0, 7); g.fill(); },
  moon: (g, s) => { g.beginPath(); g.arc(0, 0, s, 0, 7); g.arc(s * 0.4, -s * 0.2, s * 0.85, 0, 7, true); g.fill("evenodd"); },
  coin: (g, s) => { g.beginPath(); g.ellipse(0, 0, s * 0.7, s * 0.7 * Math.abs(Math.sin(performance.now() / 150)) + s * 0.08, 0, 0, 7); g.fill(); },
  bolt: (g, s) => { g.beginPath(); g.moveTo(s * 0.2, -s); g.lineTo(-s * 0.4, s * 0.1); g.lineTo(0, s * 0.1); g.lineTo(-s * 0.2, s); g.lineTo(s * 0.4, -s * 0.1); g.lineTo(0, -s * 0.1); g.closePath(); g.fill(); },
  bug: (g, s) => { g.beginPath(); g.ellipse(0, 0, s * 0.4, s * 0.6, 0, 0, 7); g.fill(); g.lineWidth = Math.max(1, s * 0.1); g.strokeStyle = g.fillStyle; for (const y of [-0.2, 0.1, 0.4]) { g.beginPath(); g.moveTo(-s * 0.8, y * s - 0.1 * s); g.lineTo(s * 0.8, y * s + 0.1 * s); g.stroke(); } },
  rat: (g, s) => { g.beginPath(); g.ellipse(0, 0, s * 0.7, s * 0.4, 0, 0, 7); g.fill(); g.beginPath(); g.arc(s * 0.6, -s * 0.15, s * 0.3, 0, 7); g.fill(); g.lineWidth = Math.max(1, s * 0.08); g.strokeStyle = g.fillStyle; g.beginPath(); g.moveTo(-s * 0.7, 0); g.quadraticCurveTo(-s * 1.2, -s * 0.5, -s * 1.5, 0); g.stroke(); },
  hex: (g, s) => { g.beginPath(); for (let i = 0; i < 6; i++) { const a = i / 6 * 6.28; i ? g.lineTo(s * Math.cos(a), s * Math.sin(a)) : g.moveTo(s, 0); } g.closePath(); g.fill(); },
  goat: (g, s) => { shFluff(g, s * 0.8); g.fillStyle = "rgba(60,40,30,0.9)"; g.beginPath(); g.ellipse(s * 0.7, -s * 0.2, s * 0.3, s * 0.22, 0.3, 0, 7); g.fill(); },
  zzz: (g, s) => { g.lineWidth = Math.max(1, s * 0.15); g.strokeStyle = g.fillStyle; g.beginPath(); g.moveTo(-s * 0.5, -s * 0.5); g.lineTo(s * 0.5, -s * 0.5); g.lineTo(-s * 0.5, s * 0.5); g.lineTo(s * 0.5, s * 0.5); g.stroke(); },
};
function drawShape(g, name, s, seed, ph) { (SHAPES[name] || SHAPES.spark)(g, s, seed, ph); }

// ---- 絵（道具の形。原点が真ん中、大きさ s ≒ 半径） ----------------------------------------------------
function iconPath(g, name, s, c, t) {
  const C = col(c), W = `rgba(255,255,255,0.9)`;
  g.lineJoin = "round"; g.lineCap = "round";
  const fillS = a => { g.fillStyle = `rgba(${C},${a})`; };
  const strokeS = (w, a = 1) => { g.strokeStyle = `rgba(${C},${a})`; g.lineWidth = w; };
  switch (name) {
    case "pot": {   // 欲の壺（にやけた顔の壺）
      fillS(0.9); g.beginPath(); g.moveTo(-s * 0.35, -s * 0.85); g.lineTo(s * 0.35, -s * 0.85); g.quadraticCurveTo(s * 0.3, -s * 0.6, s * 0.75, -s * 0.2);
      g.quadraticCurveTo(s * 0.95, s * 0.5, s * 0.4, s * 0.85); g.lineTo(-s * 0.4, s * 0.85); g.quadraticCurveTo(-s * 0.95, s * 0.5, -s * 0.75, -s * 0.2);
      g.quadraticCurveTo(-s * 0.3, -s * 0.6, -s * 0.35, -s * 0.85); g.fill();
      g.strokeStyle = W; g.lineWidth = s * 0.07; g.beginPath(); g.arc(0, s * 0.15, s * 0.4, 0.2, Math.PI - 0.2); g.stroke();
      g.beginPath(); g.arc(-s * 0.25, -s * 0.12, s * 0.09, 0, 7); g.arc(s * 0.25, -s * 0.12, s * 0.09, 0, 7); g.fillStyle = W; g.fill(); break;
    }
    case "lamp": {
      fillS(0.95); g.beginPath(); g.ellipse(0, s * 0.2, s * 0.6, s * 0.3, 0, 0, 7); g.fill();
      g.beginPath(); g.moveTo(s * 0.5, s * 0.15); g.quadraticCurveTo(s * 0.9, 0, s * 1.05, -s * 0.2); g.lineTo(s * 0.95, -s * 0.05); g.quadraticCurveTo(s * 0.8, s * 0.2, s * 0.5, s * 0.35); g.fill();
      strokeS(s * 0.1); g.beginPath(); g.arc(-s * 0.7, s * 0.2, s * 0.22, Math.PI * 0.5, Math.PI * 1.5); g.stroke();
      g.fillRect(-s * 0.35, s * 0.45, s * 0.7, s * 0.12); g.beginPath(); g.arc(0, -s * 0.15, s * 0.12, 0, 7); g.fill(); break;
    }
    case "hat": {   // シルクハット
      fillS(0.95); g.fillRect(-s * 0.45, -s * 0.8, s * 0.9, s * 1.0); g.beginPath(); g.ellipse(0, s * 0.2, s * 0.85, s * 0.2, 0, 0, 7); g.fill();
      g.fillStyle = "rgba(220,30,60,0.95)"; g.fillRect(-s * 0.45, -s * 0.05, s * 0.9, s * 0.18); break;
    }
    case "mirror": {
      strokeS(s * 0.12); g.beginPath(); g.ellipse(0, -s * 0.2, s * 0.5, s * 0.65, 0, 0, 7); g.stroke();
      g.fillStyle = `rgba(220,240,255,0.55)`; g.fill(); g.fillStyle = `rgba(${C},0.95)`; g.fillRect(-s * 0.08, s * 0.45, s * 0.16, s * 0.5);
      g.strokeStyle = W; g.lineWidth = s * 0.05; g.beginPath(); g.moveTo(-s * 0.2, -s * 0.5); g.lineTo(s * 0.05, -s * 0.7); g.stroke(); break;
    }
    case "eye": {   // 目（open: 0〜1 は t で）
      const op = clamp(t === undefined ? 1 : t);
      fillS(0.9); g.beginPath(); g.moveTo(-s, 0); g.quadraticCurveTo(0, -s * 0.9 * op, s, 0); g.quadraticCurveTo(0, s * 0.9 * op, -s, 0); g.fill();
      g.fillStyle = "rgba(20,0,30,0.95)"; g.beginPath(); g.arc(0, 0, s * 0.35 * op, 0, 7); g.fill();
      g.fillStyle = W; g.beginPath(); g.arc(s * 0.1, -s * 0.1, s * 0.1 * op, 0, 7); g.fill(); break;
    }
    case "coffin": {
      fillS(0.95); g.beginPath(); g.moveTo(-s * 0.3, -s); g.lineTo(s * 0.3, -s); g.lineTo(s * 0.5, -s * 0.5); g.lineTo(s * 0.3, s); g.lineTo(-s * 0.3, s); g.lineTo(-s * 0.5, -s * 0.5); g.closePath(); g.fill();
      g.strokeStyle = W; g.lineWidth = s * 0.08; g.beginPath(); g.moveTo(0, -s * 0.6); g.lineTo(0, s * 0.2); g.moveTo(-s * 0.2, -s * 0.35); g.lineTo(s * 0.2, -s * 0.35); g.stroke(); break;
    }
    case "ankh": {
      strokeS(s * 0.18); g.beginPath(); g.ellipse(0, -s * 0.55, s * 0.28, s * 0.38, 0, 0, 7); g.moveTo(0, -s * 0.17); g.lineTo(0, s); g.moveTo(-s * 0.55, -s * 0.05); g.lineTo(s * 0.55, -s * 0.05); g.stroke(); break;
    }
    case "axe": {
      strokeS(s * 0.12); g.beginPath(); g.moveTo(-s * 0.1, s); g.lineTo(s * 0.1, -s); g.stroke();
      fillS(0.95); g.beginPath(); g.moveTo(s * 0.05, -s * 0.75); g.quadraticCurveTo(s * 0.9, -s * 0.9, s * 0.85, -s * 0.1); g.quadraticCurveTo(s * 0.5, -s * 0.35, s * 0.0, -s * 0.2); g.closePath(); g.fill();
      g.beginPath(); g.moveTo(0, -s * 0.75); g.quadraticCurveTo(-s * 0.7, -s * 0.8, -s * 0.65, -s * 0.15); g.quadraticCurveTo(-s * 0.35, -s * 0.35, s * 0.0, -s * 0.2); g.closePath(); g.fill(); break;
    }
    case "shield": {
      fillS(0.9); g.beginPath(); g.moveTo(0, -s); g.quadraticCurveTo(s * 0.8, -s * 0.85, s * 0.8, -s * 0.6); g.quadraticCurveTo(s * 0.8, s * 0.4, 0, s);
      g.quadraticCurveTo(-s * 0.8, s * 0.4, -s * 0.8, -s * 0.6); g.quadraticCurveTo(-s * 0.8, -s * 0.85, 0, -s); g.fill();
      g.strokeStyle = W; g.lineWidth = s * 0.07; g.stroke(); break;
    }
    case "sword": {
      fillS(0.95); g.beginPath(); g.moveTo(0, -s); g.lineTo(s * 0.12, -s * 0.75); g.lineTo(s * 0.12, s * 0.45); g.lineTo(-s * 0.12, s * 0.45); g.lineTo(-s * 0.12, -s * 0.75); g.closePath(); g.fill();
      g.fillRect(-s * 0.4, s * 0.45, s * 0.8, s * 0.1); g.fillRect(-s * 0.07, s * 0.55, s * 0.14, s * 0.35);
      g.strokeStyle = W; g.lineWidth = s * 0.03; g.beginPath(); g.moveTo(0, -s * 0.85); g.lineTo(0, s * 0.4); g.stroke(); break;
    }
    case "box": {   // 死のマジックボックス
      fillS(0.92); g.fillRect(-s * 0.6, -s * 0.9, s * 1.2, s * 1.8);
      g.strokeStyle = "rgba(255,220,120,0.95)"; g.lineWidth = s * 0.06; g.strokeRect(-s * 0.6, -s * 0.9, s * 1.2, s * 1.8);
      g.fillStyle = "rgba(255,220,120,0.95)"; shStar(g, s * 0.25); break;
    }
    case "wreath": {
      for (let i = 0; i < 14; i++) { const a = i / 14 * 6.28; g.save(); g.translate(Math.cos(a) * s * 0.7, Math.sin(a) * s * 0.7); g.rotate(a); fillS(0.9); shLeaf(g, s * 0.22); g.restore(); }
      g.fillStyle = "rgba(255,160,200,0.95)"; for (let i = 0; i < 5; i++) { const a = i / 5 * 6.28 + 0.3; g.beginPath(); g.arc(Math.cos(a) * s * 0.7, Math.sin(a) * s * 0.7, s * 0.12, 0, 7); g.fill(); } break;
    }
    case "clock": {
      strokeS(s * 0.08); g.beginPath(); g.arc(0, 0, s * 0.85, 0, 7); g.stroke();
      for (let i = 0; i < 12; i++) { const a = i / 12 * 6.28; g.beginPath(); g.moveTo(Math.cos(a) * s * 0.7, Math.sin(a) * s * 0.7); g.lineTo(Math.cos(a) * s * 0.8, Math.sin(a) * s * 0.8); g.stroke(); }
      const a1 = -(t || 0) * 9, a2 = -(t || 0) * 1.4;
      g.lineWidth = s * 0.06; g.beginPath(); g.moveTo(0, 0); g.lineTo(Math.sin(a1) * s * 0.65, -Math.cos(a1) * s * 0.65); g.stroke();
      g.lineWidth = s * 0.1; g.beginPath(); g.moveTo(0, 0); g.lineTo(Math.sin(a2) * s * 0.4, -Math.cos(a2) * s * 0.4); g.stroke(); break;
    }
    case "book": {
      fillS(0.92); g.beginPath(); g.moveTo(0, -s * 0.5); g.quadraticCurveTo(-s * 0.5, -s * 0.75, -s, -s * 0.55); g.lineTo(-s, s * 0.55); g.quadraticCurveTo(-s * 0.5, s * 0.35, 0, s * 0.6);
      g.quadraticCurveTo(s * 0.5, s * 0.35, s, s * 0.55); g.lineTo(s, -s * 0.55); g.quadraticCurveTo(s * 0.5, -s * 0.75, 0, -s * 0.5); g.fill();
      g.strokeStyle = W; g.lineWidth = s * 0.04; for (const y of [-0.25, 0, 0.25]) { g.beginPath(); g.moveTo(-s * 0.8, y * s); g.lineTo(-s * 0.2, y * s); g.moveTo(s * 0.2, y * s); g.lineTo(s * 0.8, y * s); g.stroke(); } break;
    }
    case "hand": {   // 開いた手（つかむ）
      fillS(0.92); g.beginPath(); g.ellipse(0, s * 0.25, s * 0.5, s * 0.5, 0, 0, 7); g.fill();
      for (let i = 0; i < 4; i++) { const x = -s * 0.36 + i * s * 0.24; g.beginPath(); g.ellipse(x, -s * 0.35, s * 0.1, s * 0.4, 0, 0, 7); g.fill(); }
      g.beginPath(); g.ellipse(-s * 0.55, s * 0.1, s * 0.12, s * 0.35, -0.8, 0, 7); g.fill(); break;
    }
    case "cylinder": {
      fillS(0.92); g.fillRect(-s * 0.4, -s * 0.8, s * 0.8, s * 1.6);
      g.fillStyle = "rgba(30,20,60,0.9)"; g.beginPath(); g.ellipse(0, -s * 0.8, s * 0.4, s * 0.15, 0, 0, 7); g.fill();
      g.strokeStyle = W; g.lineWidth = s * 0.05; g.beginPath(); g.moveTo(-s * 0.4, s * 0.2); g.lineTo(s * 0.4, s * 0.2); g.stroke(); break;
    }
    case "wheel": {   // 破壊輪（爆弾の輪）
      strokeS(s * 0.14); g.beginPath(); g.arc(0, 0, s * 0.75, 0, 7); g.stroke();
      for (let i = 0; i < 8; i++) { const a = i / 8 * 6.28 + (t || 0) * 2; g.fillStyle = "rgba(40,40,50,0.95)"; g.beginPath(); g.arc(Math.cos(a) * s * 0.75, Math.sin(a) * s * 0.75, s * 0.17, 0, 7); g.fill(); g.fillStyle = "rgba(255,90,40,0.95)"; g.beginPath(); g.arc(Math.cos(a) * s * 0.75, Math.sin(a) * s * 0.75, s * 0.06, 0, 7); g.fill(); } break;
    }
    case "mask": {   // 道化の仮面
      fillS(0.92); g.beginPath(); g.moveTo(-s * 0.8, -s * 0.3); g.quadraticCurveTo(0, -s * 0.8, s * 0.8, -s * 0.3); g.quadraticCurveTo(s * 0.6, s * 0.8, 0, s * 0.9); g.quadraticCurveTo(-s * 0.6, s * 0.8, -s * 0.8, -s * 0.3); g.fill();
      g.fillStyle = "rgba(20,0,30,0.95)"; g.beginPath(); g.ellipse(-s * 0.3, -s * 0.1, s * 0.16, s * 0.1, -0.3, 0, 7); g.ellipse(s * 0.3, -s * 0.1, s * 0.16, s * 0.1, 0.3, 0, 7); g.fill();
      g.strokeStyle = "rgba(20,0,30,0.95)"; g.lineWidth = s * 0.06; g.beginPath(); g.arc(0, s * 0.25, s * 0.3, 0.3, Math.PI - 0.3); g.stroke(); break;
    }
    case "boomerang": {
      fillS(0.95); g.beginPath(); g.moveTo(-s, -s * 0.1); g.quadraticCurveTo(0, -s * 0.9, s, -s * 0.1); g.lineTo(s * 0.8, s * 0.15); g.quadraticCurveTo(0, -s * 0.45, -s * 0.8, s * 0.15); g.closePath(); g.fill(); break;
    }
    case "die": {
      fillS(0.95); g.beginPath(); g.roundRect(-s * 0.7, -s * 0.7, s * 1.4, s * 1.4, s * 0.2); g.fill();
      g.fillStyle = "rgba(20,10,30,0.95)"; const pts = { 1: [[0, 0]], 2: [[-1, -1], [1, 1]], 3: [[-1, -1], [0, 0], [1, 1]], 4: [[-1, -1], [1, -1], [-1, 1], [1, 1]], 5: [[-1, -1], [1, -1], [0, 0], [-1, 1], [1, 1]], 6: [[-1, -1], [1, -1], [-1, 0], [1, 0], [-1, 1], [1, 1]] }[t || 6];
      for (const [x, y] of pts) { g.beginPath(); g.arc(x * s * 0.38, y * s * 0.38, s * 0.13, 0, 7); g.fill(); } break;
    }
    case "flute": {
      g.save(); g.rotate(-0.6); fillS(0.95); g.fillRect(-s, -s * 0.09, s * 2, s * 0.18);
      g.fillStyle = "rgba(40,20,10,0.9)"; for (let i = 0; i < 5; i++) { g.beginPath(); g.arc(-s * 0.4 + i * s * 0.25, 0, s * 0.05, 0, 7); g.fill(); } g.restore(); break;
    }
    case "scale": {   // 天秤（血の代償・取引）
      strokeS(s * 0.08); g.beginPath(); g.moveTo(0, -s * 0.8); g.lineTo(0, s * 0.8); g.moveTo(-s * 0.8, -s * 0.5); g.lineTo(s * 0.8, -s * 0.5); g.moveTo(-s * 0.4, s * 0.8); g.lineTo(s * 0.4, s * 0.8); g.stroke();
      for (const x of [-0.8, 0.8]) { g.beginPath(); g.moveTo(x * s, -s * 0.5); g.lineTo(x * s - s * 0.25, 0); g.lineTo(x * s + s * 0.25, 0); g.closePath(); g.stroke(); } break;
    }
    case "sun": {
      fillS(0.95); g.beginPath(); g.arc(0, 0, s * 0.45, 0, 7); g.fill();
      for (let i = 0; i < 12; i++) { const a = i / 12 * 6.28 + (t || 0); g.beginPath(); g.moveTo(Math.cos(a - 0.12) * s * 0.55, Math.sin(a - 0.12) * s * 0.55); g.lineTo(Math.cos(a) * s, Math.sin(a) * s); g.lineTo(Math.cos(a + 0.12) * s * 0.55, Math.sin(a + 0.12) * s * 0.55); g.fill(); } break;
    }
    case "gem": {
      fillS(0.9); g.beginPath(); g.moveTo(0, -s); g.lineTo(s * 0.7, -s * 0.3); g.lineTo(0, s); g.lineTo(-s * 0.7, -s * 0.3); g.closePath(); g.fill();
      g.strokeStyle = W; g.lineWidth = s * 0.04; g.beginPath(); g.moveTo(-s * 0.7, -s * 0.3); g.lineTo(s * 0.7, -s * 0.3); g.moveTo(0, -s); g.lineTo(0, s); g.stroke(); break;
    }
    case "tombstone": {
      fillS(0.92); g.beginPath(); g.moveTo(-s * 0.55, s); g.lineTo(-s * 0.55, -s * 0.3); g.arc(0, -s * 0.3, s * 0.55, Math.PI, 0); g.lineTo(s * 0.55, s); g.closePath(); g.fill();
      g.strokeStyle = "rgba(30,20,40,0.8)"; g.lineWidth = s * 0.08; g.beginPath(); g.moveTo(0, -s * 0.55); g.lineTo(0, s * 0.2); g.moveTo(-s * 0.25, -s * 0.3); g.lineTo(s * 0.25, -s * 0.3); g.stroke(); break;
    }
    case "magnet": {
      strokeS(s * 0.32); g.lineCap = "butt"; g.beginPath(); g.arc(0, -s * 0.1, s * 0.5, Math.PI, 0); g.lineTo(s * 0.5, s * 0.7); g.moveTo(-s * 0.5, -s * 0.1); g.lineTo(-s * 0.5, s * 0.7); g.stroke();
      g.fillStyle = "rgba(230,230,240,0.95)"; g.fillRect(-s * 0.66, s * 0.45, s * 0.32, s * 0.3); g.fillRect(s * 0.34, s * 0.45, s * 0.32, s * 0.3); break;
    }
    case "rocket": {
      fillS(0.95); g.beginPath(); g.moveTo(0, -s); g.quadraticCurveTo(s * 0.4, -s * 0.5, s * 0.3, s * 0.5); g.lineTo(-s * 0.3, s * 0.5); g.quadraticCurveTo(-s * 0.4, -s * 0.5, 0, -s); g.fill();
      g.beginPath(); g.moveTo(s * 0.3, s * 0.2); g.lineTo(s * 0.55, s * 0.7); g.lineTo(s * 0.3, s * 0.5); g.moveTo(-s * 0.3, s * 0.2); g.lineTo(-s * 0.55, s * 0.7); g.lineTo(-s * 0.3, s * 0.5); g.fill();
      g.fillStyle = "rgba(120,220,255,0.95)"; g.beginPath(); g.arc(0, -s * 0.35, s * 0.13, 0, 7); g.fill(); break;
    }
    default: { fillS(0.9); shStar(g, s); }
  }
}

// ---- 部品（layer）。lt = その部品の中の時間、p = 引数、a = 置き場所の [x, y]（画面）、f = 演出全体 -----------------
function glow(g, x, y, r, c, a) {
  const gr = g.createRadialGradient(x, y, 0, x, y, r);
  gr.addColorStop(0, `rgba(${col(c)},${a})`); gr.addColorStop(1, `rgba(${col(c)},0)`);
  g.fillStyle = gr; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
}
function bolt(g, x0, y0, x1, y1, seed, w, c, a) {
  const R = rng(seed), N = 10, pts = [[x0, y0]];
  for (let i = 1; i < N; i++) { const u = i / N, nx = -(y1 - y0), ny = x1 - x0, k = (R() - 0.5) * 0.25; pts.push([x0 + (x1 - x0) * u + nx * k, y0 + (y1 - y0) * u + ny * k]); }
  pts.push([x1, y1]);
  for (const [lw, la, cc] of [[w * 4, 0.3, c], [w, 1, "white"]]) {
    g.strokeStyle = `rgba(${col(cc)},${la * a})`; g.lineWidth = lw; g.lineJoin = "round";
    g.beginPath(); pts.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.stroke();
  }
}
const LAYERS = {
  // 盤面全体: 暗くする・光る・揺れる（スクリーン座標、盤面の中だけ）
  dim(g, f, lt, p) { const B = f.bounds, a = (p.a ?? 0.5) * fadeA(lt, p.d, 0.3, 0.6); g.fillStyle = `rgba(${col(p.c || "4,8,24")},${a})`; g.fillRect(B.x0, B.y0, B.x1 - B.x0, B.y1 - B.y0); },
  flash(g, f, lt, p) { const B = f.bounds, a = (p.a ?? 0.6) * (1 - lt / p.d); g.fillStyle = `rgba(${col(p.c || "white")},${a})`; g.fillRect(B.x0, B.y0, B.x1 - B.x0, B.y1 - B.y0); },
  shake(g, f, lt, p) { f.shake = Math.max(f.shake || 0, (p.px || 10) * (1 - lt / p.d * 0.5)); },
  // 光・輪
  aura(g, f, lt, p, [x, y]) { const S = f.S, a = (p.a ?? 0.6) * fadeA(lt, p.d, 0.2, 0.5) * (1 + 0.15 * Math.sin(lt * (p.pulse || 8))); glow(g, x, y, S * (p.r || 1.0), p.c, a); },
  rings(g, f, lt, p, [x, y]) {
    const S = f.S, n = p.n || 3, gap = p.gap || 0.25, life = p.life || 0.8;
    for (let i = 0; i < n; i++) { const u = (lt - i * gap) / life; if (u < 0 || u > 1) continue; g.strokeStyle = `rgba(${col(p.c)},${(1 - u) * (p.a ?? 0.85)})`; g.lineWidth = S * (p.w || 0.05) * (1 - u) + 1; g.beginPath(); g.arc(x, y, S * ((p.r0 || 0.5) + u * (p.r || 2.5)), 0, 7); g.stroke(); }
  },
  rays(g, f, lt, p, [x, y]) {
    const S = f.S, n = p.n || 14, a = (p.a ?? 0.5) * fadeA(lt, p.d, 0.25, 0.5), R = S * (p.r || 2.2) * easeOut(lt / 0.5);
    for (let i = 0; i < n; i++) {
      const ang = i / n * 6.28 + lt * (p.spin ?? 0.4), w = 0.08 + 0.05 * Math.sin(i * 3.1);
      const gr = g.createRadialGradient(x, y, 0, x, y, R); gr.addColorStop(0, `rgba(${col(p.c)},${a})`); gr.addColorStop(1, `rgba(${col(p.c)},0)`);
      g.fillStyle = gr; g.beginPath(); g.moveTo(x, y); g.arc(x, y, R, ang - w, ang + w); g.closePath(); g.fill();
    }
  },
  // 粒: 持ち主から見て上へ昇る（rise < 0 で落ちる）。from: center（真ん中から散る）/ edge（カードの縁）/ area（広く）/ sky（上から降る）
  parts(g, f, lt, p, [x, y], c) {
    if (!c.ps) {
      const R = rng(p.seed || 7), n = p.n || 24, S = f.S;
      c.ps = Array.from({ length: n }, (_, i) => {
        let px = 0, py = 0;
        if (p.from === "edge") { const u = R() * 4, w = f.w / 2, h = f.h / 2; [px, py] = u < 1 ? [-w + 2 * w * u, -h] : u < 2 ? [w, -h + 2 * h * (u - 1)] : u < 3 ? [w - 2 * w * (u - 2), h] : [-w, h - 2 * h * (u - 3)]; }
        else if (p.from === "area") { px = (R() - 0.5) * S * (p.area || 3); py = (R() - 0.5) * S * (p.area || 3) * 0.7; }
        else if (p.from === "sky") { px = (R() - 0.5) * S * (p.area || 3); py = -S * (1.5 + R() * 1.5); }
        const sp = (p.spread ?? 1) * S * (0.3 + R() * 0.9), ang = R() * 6.28;
        return { x: px, y: py, vx: p.from === "center" || !p.from ? Math.cos(ang) * sp : (R() - 0.5) * S * 0.4 * (p.spread ?? 1),
                 vy: p.from === "center" || !p.from ? Math.sin(ang) * sp * 0.6 : 0, d: R() * (p.stagger ?? 0.4), s: S * (p.size || 0.06) * (0.6 + R() * 0.8),
                 ph: R() * 6.28, rot: (R() - 0.5) * 3, cc: Array.isArray(p.c) ? p.c[i % p.c.length] : p.c, seed: Math.floor(R() * 1000) };
      });
    }
    const rise = (p.rise ?? 1) * f.S, life = p.life || 1.4;
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (const q of c.ps) {
      const u = lt - q.d; if (u < 0 || u > life) continue;
      const k = u / life, e = easeOut(Math.min(1, u * 2.5));
      const px = q.x + q.vx * e + Math.sin(u * (p.wob || 4) + q.ph) * f.S * (p.wobA ?? 0.05);
      const py = q.y + q.vy * e - rise * k * (p.from === "sky" ? -1 : 1);
      const a = (p.a ?? 1) * Math.min(1, u / 0.1) * (1 - Math.pow(k, 2));
      g.save(); g.translate(px, py); g.rotate(q.rot * u * (p.spin ?? 1)); g.fillStyle = `rgba(${col(q.cc)},${a})`;
      drawShape(g, p.shape || "spark", q.s * (p.grow ? 1 + k * p.grow : 1), q.seed, u * 3); g.restore();
    }
    g.restore();
  },
  // 炎: カードの縁から上へ揺らめく舌
  flames(g, f, lt, p, [x, y], c) {
    const S = f.S, a = (p.a ?? 0.9) * fadeA(lt, p.d, 0.2, 0.5), n = p.n || 26, h = S * (p.h || 0.6);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    const W = f.w * (p.wmul || 1.1), H = f.h * (p.hmul || 1.0);
    for (let i = 0; i < n; i++) {
      const u = i / n, per = 2 * (W + H), d = u * per;
      let px, py, ang;
      if (d < W) { px = -W / 2 + d; py = -H / 2; ang = 0; } else if (d < W + H) { px = W / 2; py = -H / 2 + (d - W); ang = Math.PI / 2; }
      else if (d < 2 * W + H) { px = W / 2 - (d - W - H); py = H / 2; ang = Math.PI; } else { px = -W / 2; py = H / 2 - (d - 2 * W - H); ang = -Math.PI / 2; }
      const fl = 0.6 + 0.4 * Math.sin(lt * 11 + i * 2.3), hh = h * fl * easeOut(lt / 0.3);
      g.save(); g.translate(px, py);
      for (const [k, cc, al] of [[1, p.c || "fire", 0.5], [0.6, p.c2 || "yellow", 0.8]]) { g.fillStyle = `rgba(${col(cc)},${a * al})`; g.save(); g.scale(k, k); shFlame(g, hh * 0.55); g.restore(); }
      g.restore();
    }
    g.restore();
  },
  bolts(g, f, lt, p, [x, y]) {
    const S = f.S, n = p.n || 6, R = rng(p.seed || 3);
    for (let i = 0; i < n; i++) {
      const st = R() * (p.d - 0.2), ang = R() * 6.28, len = S * (p.len || 1.2) * (0.6 + R() * 0.6), tt = lt - st;
      if (tt < 0 || tt > 0.18) continue;
      const r0 = S * (p.r0 ?? 0.5);
      bolt(g, x + Math.cos(ang) * r0, y + Math.sin(ang) * r0, x + Math.cos(ang) * (r0 + len), y + Math.sin(ang) * (r0 + len), i * 97 + Math.floor(tt * 30), Math.max(1.5, S * 0.012), p.c || "sky", 1 - tt / 0.18);
    }
  },
  // 斬撃: 弧を描く刃の光（n 本、少しずつ遅れて）
  slash(g, f, lt, p, [x, y]) {
    const S = f.S, n = p.n || 2, gap = p.gap || 0.12, life = 0.45, R = rng(p.seed || 5);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (let i = 0; i < n; i++) {
      const u = (lt - i * gap) / life, ang = (p.ang ?? 0.7) * (i % 2 ? -1 : 1) + (R() - 0.5) * 0.4;
      if (u < 0 || u > 1) continue;
      const len = S * (p.len || 1.6), sweep = easeOut(u * 1.8), a = 1 - Math.max(0, u - 0.4) / 0.6;
      g.save(); g.rotate(ang);
      for (const [w, cc, al] of [[S * (p.w || 0.12), p.c || "white", 0.35], [S * (p.w || 0.12) * 0.3, "white", 1]]) {
        g.strokeStyle = `rgba(${col(cc)},${al * a})`; g.lineWidth = w; g.lineCap = "round";
        g.beginPath(); g.moveTo(-len / 2, 0); g.quadraticCurveTo(0, -S * 0.25, -len / 2 + len * sweep, 0); g.stroke();
      }
      g.restore();
    }
    g.restore();
  },
  claw(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.05, 0.5), u = easeOut(lt / 0.25);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.rotate(p.ang ?? -0.5);
    for (let i = -1; i <= 1; i++) {
      const ox = i * S * 0.22, L = S * (p.len || 1.1);
      for (const [w, cc, al] of [[S * 0.09, p.c || "red", 0.45], [S * 0.03, "white", 1]]) {
        g.strokeStyle = `rgba(${col(cc)},${al * a})`; g.lineWidth = w; g.lineCap = "round";
        g.beginPath(); g.moveTo(ox - S * 0.05, -L / 2); g.quadraticCurveTo(ox + S * 0.12, 0, ox - S * 0.05, -L / 2 + L * u); g.stroke();
      }
    }
    g.restore();
  },
  // 光線: そのカードから相手側の端（to: edge）か対象（to: tgt）へ
  beam(g, f, lt, p) {
    const S = f.S, ends = p.to && p.to !== "edge" ? cfxAnchors(f, p.to) : [null];
    for (const e of ends) {
      g.save(); g.translate(f.cx, f.cy);
      let len, ang = 0;
      if (e) { const [dx, dy] = toLocal(f, e[0], e[1], f.cx, f.cy); len = Math.hypot(dx, dy); ang = Math.atan2(dx, -dy); }
      else len = (f.flip ? f.bounds.y1 - f.cy : f.cy - f.bounds.y0) + S * 0.3;
      if (f.flip) g.rotate(Math.PI); g.translate(S * (p.ox || 0), 0); g.rotate(ang + (p.ang || 0));
      const grow = Math.min(1, lt / 0.15), a = fadeA(lt, p.d, 0.02, 0.5) * (0.85 + 0.15 * Math.sin(lt * 60));
      const L = len * grow, bw = S * (p.w || 0.4) * (1 + 0.3 * Math.exp(-lt * 6)), y0 = -S * (p.from ?? 0.6);
      for (const [w, cc, al] of [[bw * 2.2, p.c || "blue", 0.25], [bw, p.c2 || "ice", 0.6], [bw * 0.4, "white", 1]]) {
        const gr = g.createLinearGradient(-w / 2, 0, w / 2, 0);
        gr.addColorStop(0, `rgba(${col(cc)},0)`); gr.addColorStop(0.5, `rgba(${col(cc)},${al * a})`); gr.addColorStop(1, `rgba(${col(cc)},0)`);
        g.fillStyle = gr; g.fillRect(-w / 2, y0 - (L + y0), w, L + y0);
      }
      if (grow >= 1) glow(g, 0, -L, S * 0.7 * (1 + 0.15 * Math.sin(lt * 30)), p.c2 || "ice", a);
      g.restore();
    }
  },
  // ドラゴンの全身（真上から見た飛ぶ姿）。aim: tgt / oppband / opp でそちらへ向く。breath: 首を引いて突き出す時刻（秒）
  dragon(g, f, lt, p, [x, y]) {
    const kind = p.kind || "white", P = DRAGON_PAL[kind === "ultimate" ? "white" : kind];
    const L = f.S * (p.size || 1.6), d = p.d, appear = easeOut(lt / 0.6);
    const a = Math.min(appear, clamp((d - lt) / 0.6));
    if (a <= 0) return;
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    if (p.aim) { const e = cfxAnchors(f, p.aim)[0]; if (e) { const [dx, dy] = toLocal(f, e[0], e[1], x, y); g.rotate(Math.atan2(dx, -dy) * (p.aimK ?? 1)); } }
    g.translate(0, f.S * (p.dy ?? 0.35));
    const sc = 0.7 + 0.3 * appear + 0.03 * Math.sin(lt * 2.2);   // 近づいて来る・ゆっくり上下
    g.scale(sc, sc);
    // 現れる時の光
    if (lt < 0.7) glow(g, 0, 0, L * 1.2, P.glow, (1 - lt / 0.7) * 0.6);
    // 影（盤面に落ちる）
    g.save(); g.translate(L * 0.08, L * 0.12); g.scale(1, 0.9);
    const sg = g.createRadialGradient(0, 0, 0, 0, 0, L * 0.9); sg.addColorStop(0, `rgba(0,0,0,${a * 0.35})`); sg.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = sg; g.beginPath(); g.arc(0, 0, L * 0.9, 0, 7); g.fill(); g.restore();
    // 羽ばたき（息を吐く時は大きく開いたまま）
    const br = p.breath ?? 99, pull = clamp((lt - (br - 0.7)) / 0.7), thrust = clamp((lt - br) / 0.15), hold = lt >= br && lt < br + (p.breathDur || 1.2);
    const flap = hold ? 1 : 0.5 + 0.5 * Math.cos(lt * (p.flapHz || 5.5));
    const ext = 1 - 0.25 * pull * (1 - thrust) + 0.12 * thrust;
    // 胴と尾（胸 → 尾の先、尾は揺れる）
    const n = 22, body = [];
    for (let i = 0; i <= n; i++) {
      const u = i / n, yy = L * (0.0 + 1.05 * u);
      body.push([Math.sin(u * 4.2 - lt * 3.0) * L * 0.09 * u * u + Math.sin(u * 2 - lt * 1.3) * L * 0.02, yy]);
    }
    const BA = withAngles(body);
    const bw = BA.map((_, i) => {
      const u = i / n, sh = 0.16 * Math.exp(-(((u - 0.06) / 0.09) ** 2)), hip = 0.135 * Math.exp(-(((u - 0.36) / 0.1) ** 2));
      return Math.max(sh, hip, u < 0.36 ? 0.115 : 0.12 * Math.pow(1 - (u - 0.36) / 0.64, 1.3) + 0.006);
    });
    // 後ろ足・翼・胴の順に重ねる
    dragonLeg(g, L, BA[8][0] + L * 0.06, BA[8][1], 1, 1, P, a); dragonLeg(g, L, BA[8][0] - L * 0.06, BA[8][1], -1, 1, P, a);
    for (const sd of [1, -1]) { g.save(); dragonWing(g, L, sd, flap, P, a, kind, lt); g.restore(); }
    dragonBody(g, L, BA, bw, P, a);
    dragonSpikes(g, L, BA.slice(1), bw.slice(1), P, a, kind === "black");
    if (kind === "black") {   // 尾の先の棘
      const [tx, ty, ta] = BA[n - 1];
      g.fillStyle = `rgba(${P.spike},${a})`;
      for (const sd of [1, -1]) { g.beginPath(); g.moveTo(tx, ty); g.lineTo(tx + Math.cos(ta) * sd * L * 0.06, ty + Math.sin(ta) * sd * L * 0.06 + L * 0.03); g.lineTo(tx, ty + L * 0.05); g.fill(); }
    }
    dragonLeg(g, L, L * 0.08, L * 0.05, 1, -1, P, a); dragonLeg(g, L, -L * 0.08, L * 0.05, -1, -1, P, a);
    // 首と頭（究極竜は 3 本）
    const necks = kind === "ultimate" ? [[-0.62, 0.44, 1.3], [0.62, 0.44, 2.1], [0, 0.52, 0]] : [[0, 0.5, 0]];
    const mouth = hold ? 1 : clamp((lt - (br - 0.9)) / 0.9) * 0.8;
    const eyes = clamp(lt / 0.5) * (0.6 + 0.4 * Math.sin(lt * 8) ** 2);
    for (const [ang, len, seed] of necks) {
      const base = [Math.sin(ang) * L * 0.1, -L * 0.03];
      const [hx, hy, ha] = dragonNeck(g, L, base, ang * (1 - 0.3 * thrust), L * len, ext, P, a, kind, lt, seed);
      dragonHead(g, L, hx, hy, ha, P, a, kind, mouth, eyes);
    }
    g.restore();
  },
  // 文字（engine が送る f.label、無ければ p.text）。持ち主から読める向きで、少し昇りながら消える
  label(g, f, lt, p, [x, y]) {
    const text = f.label || p.text; if (!text) return;
    const S = f.S, a = fadeA(lt, p.d, 0.12, 0.5), rise = S * (p.rise ?? 0.25) * easeOut(lt / p.d), sz = S * (p.size || 0.2);
    // here: その場所のプレイヤーから読める向き（盤面の上半分なら逆さ）。既定は演出の持ち主の向き
    const fl = p.here ? y < (f.bounds.y0 + f.bounds.y1) / 2 : f.flip;
    g.save(); g.translate(x, y); if (fl) g.rotate(Math.PI); g.translate(0, -S * (p.fwd ?? 0.62) - rise);
    g.scale(1 + 0.25 * Math.exp(-lt * 9), 1 + 0.25 * Math.exp(-lt * 9));
    g.font = `900 ${sz}px -apple-system, "Hiragino Sans", "Yu Gothic UI", "Meiryo", sans-serif`; g.textAlign = "center"; g.textBaseline = "middle";
    g.lineJoin = "round"; g.lineWidth = sz * 0.22; g.strokeStyle = `rgba(${col(p.c2 || "20,20,30")},${a})`; g.strokeText(text, 0, 0);
    g.fillStyle = `rgba(${col(p.c || "white")},${a})`; g.fillText(text, 0, 0);
    g.restore();
  },
  // 光の玉を溜める（前に fwd マス）
  orb(g, f, lt, p, [x, y], c) {
    const S = f.S, k = Math.min(1, lt / (p.grow || 0.8)), a = fadeA(lt, p.d, 0.05, 0.3);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    const oy = -S * (p.fwd ?? 0.9), ox = S * (p.side || 0), rr = S * ((p.r0 || 0.08) + (p.r || 0.3) * k) * (0.92 + 0.08 * Math.sin(lt * 40));
    if (!c.m) { const R = rng(9); c.m = Array.from({ length: 50 }, () => ({ a: R() * 6.28, r: 1.2 + R() * 1.8, d: R() * 0.5, s: 1 + R() * 2.5 })); }
    if (k < 1) for (const m of c.m) { const u = ((lt + m.d) % 0.5) / 0.5, rad = S * m.r * (1 - u); g.fillStyle = `rgba(${col(p.c2 || p.c)},${0.9 * u * a})`; g.beginPath(); g.arc(ox + Math.cos(m.a) * rad, oy + Math.sin(m.a) * rad, m.s * (0.5 + u), 0, 7); g.fill(); }
    const gr = g.createRadialGradient(ox, oy, 0, ox, oy, rr * 2.6);
    gr.addColorStop(0, `rgba(255,255,255,${a})`); gr.addColorStop(0.35, `rgba(${col(p.c2 || p.c)},${0.85 * a})`); gr.addColorStop(1, `rgba(${col(p.c)},0)`);
    g.fillStyle = gr; g.beginPath(); g.arc(ox, oy, rr * 2.6, 0, 7); g.fill();
    g.restore();
  },
  // 飛んでいく物（shape: fire / orb / icon 名 / tornado / heart / skull）。arc で弧を描く。着いたら boom を出すなら別に置く
  shot(g, f, lt, p, a0, c) {
    const S = f.S, ends = cfxAnchors(f, p.to || "tgt"), k = easeIn(Math.min(1, lt / (p.fly || p.d)));
    const [sx0, sy0] = p.from === "board" ? cfxAnchors(f, "board")[0] : [f.cx, f.cy];
    for (const [ex, ey] of ends) {
      const st = p.start || 0, sx = sx0 + (ex - sx0) * st, sy = sy0 + (ey - sy0) * st;   // start: 道のりの途中から（竜の口など）
      const mx = (sx + ex) / 2, my = (sy + ey) / 2, nx = -(ey - sy), ny = ex - sx, h = (p.arc || 0) * 0.5;
      const bx = (1 - k) ** 2 * sx + 2 * (1 - k) * k * (mx + nx * h) + k * k * ex, by = (1 - k) ** 2 * sy + 2 * (1 - k) * k * (my + ny * h) + k * k * ey;
      if (lt > (p.fly || p.d)) continue;
      // 尾
      for (let j = 1; j <= 8; j++) { const kk = Math.max(0, k - j * 0.025), tx = (1 - kk) ** 2 * sx + 2 * (1 - kk) * kk * (mx + nx * h) + kk * kk * ex, ty = (1 - kk) ** 2 * sy + 2 * (1 - kk) * kk * (my + ny * h) + kk * kk * ey; glow(g, tx, ty, S * (p.size || 0.3) * (1 - j * 0.08), p.c2 || p.c, 0.35 * (1 - j / 9)); }
      glow(g, bx, by, S * (p.size || 0.3) * 1.8, p.c, 0.9);
      g.save(); g.translate(bx, by); g.rotate(lt * (p.spin || 0));
      if (p.shape && p.shape !== "orb" && p.shape !== "fire") { if (SHAPES[p.shape]) { g.fillStyle = `rgba(${col(p.c2 || p.c)},1)`; drawShape(g, p.shape, S * (p.size || 0.3)); } else iconPath(g, p.shape, S * (p.size || 0.3), p.c2 || p.c, lt); }
      else glow(g, 0, 0, S * (p.size || 0.3), "white", 1);
      g.restore();
    }
  },
  // 爆発: 光の円・火の粉・煙
  boom(g, f, lt, p, [x, y], c) {
    const S = f.S, u = lt / p.d, r = S * (p.r || 1.0);
    if (!c.d) { const R = rng(p.seed || 11); c.d = Array.from({ length: 30 }, () => ({ a: R() * 6.28, v: 0.5 + R(), s: 0.03 + R() * 0.05 })); }
    glow(g, x, y, r * (0.5 + easeOut(u * 3) * 0.9), p.c2 || "white", (1 - u) * 0.95);
    glow(g, x, y, r * (0.8 + easeOut(u * 2) * 1.2), p.c || "fire", (1 - u) * 0.8);
    g.strokeStyle = `rgba(${col(p.c2 || "white")},${(1 - u) * 0.8})`; g.lineWidth = S * 0.04 * (1 - u) + 1; g.beginPath(); g.arc(x, y, r * (0.4 + u * 2), 0, 7); g.stroke();
    for (const d of c.d) { const rr = r * d.v * easeOut(u * 1.5) * 1.6; g.fillStyle = `rgba(${col(p.c || "fire")},${1 - u})`; g.beginPath(); g.arc(x + Math.cos(d.a) * rr, y + Math.sin(d.a) * rr, S * d.s * (1 - u), 0, 7); g.fill(); }
  },
  // 隕石: 空（持ち主から見て向こう側の斜め上）から落ちて爆発
  meteor(g, f, lt, p, [x, y], c) {
    const S = f.S, fall = p.fall || 0.7, k = easeIn(Math.min(1, lt / fall));
    const [sx, sy] = [x + S * 3 * (p.dir || 1), y - S * 4 * (f.flip ? -1 : 1)];
    if (lt < fall) {
      const bx = sx + (x - sx) * k, by = sy + (y - sy) * k;
      for (let j = 1; j <= 10; j++) { const kk = Math.max(0, k - j * 0.03); glow(g, sx + (x - sx) * kk, sy + (y - sy) * kk, S * (p.size || 0.35) * (1 - j * 0.07), p.c || "fire", 0.4 * (1 - j / 11)); }
      glow(g, bx, by, S * (p.size || 0.35) * 1.6, p.c || "fire", 1); glow(g, bx, by, S * (p.size || 0.35) * 0.6, "white", 1);
    } else LAYERS.boom(g, f, lt - fall, { d: p.d - fall, r: p.r || 1.2, c: p.c || "fire", seed: 13 }, [x, y], c);
  },
  // 魔法陣: 外の輪 → 星形 → 文字の輪が回る
  circle(g, f, lt, p, [x, y]) {
    const S = f.S, R = S * (p.r || 0.9), a = fadeA(lt, p.d, 0.15, 0.5), draw = easeOut(lt / 0.6), n = p.n || 5;
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.scale(1, p.flat ?? 1); g.rotate(lt * (p.spin ?? 0.6));
    g.strokeStyle = `rgba(${col(p.c)},${a})`; g.lineWidth = Math.max(1.5, S * 0.018); g.shadowColor = `rgba(${col(p.c)},1)`; g.shadowBlur = S * 0.1;
    g.beginPath(); g.arc(0, 0, R, 0, 6.283 * draw); g.stroke(); g.beginPath(); g.arc(0, 0, R * 0.82, 0, -6.283 * draw, true); g.stroke();
    if (lt > 0.2) { const k = clamp((lt - 0.2) / 0.5), step = n % 2 ? 2 : 1; g.beginPath(); for (let i = 0; i <= n * k; i++) { const an = -Math.PI / 2 + (i * step) * 6.283 / n; i ? g.lineTo(Math.cos(an) * R * 0.82, Math.sin(an) * R * 0.82) : g.moveTo(Math.cos(an) * R * 0.82, Math.sin(an) * R * 0.82); } g.stroke(); }
    if (lt > 0.4) { g.fillStyle = `rgba(${col(p.c)},${a * clamp((lt - 0.4) / 0.3)})`; for (let i = 0; i < 16; i++) { const an = i / 16 * 6.283; g.save(); g.translate(Math.cos(an) * R * 0.91, Math.sin(an) * R * 0.91); g.rotate(an); g.fillRect(-S * 0.015, -S * 0.03, S * 0.03, S * 0.06); if (i % 4 === 0) { g.beginPath(); g.arc(0, 0, S * 0.03, 0, 7); g.fill(); } g.restore(); } }
    g.restore();
  },
  // 翼（kind: dragon / angel / bat）
  wings(g, f, lt, p, [x, y]) {
    const S = f.S * (p.size || 1), open = easeOut(lt / (p.open || 0.7)), flap = Math.sin(lt * (p.flapHz || 4.5)) * Math.min(1, lt / 0.5), a = fadeA(lt, p.d, 0.1, 0.6);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.translate(0, S * (p.dy || 0));
    for (const side of [1, -1]) {
      g.save(); g.scale(side, 1); g.translate(S * 0.22, S * 0.1); g.rotate(-0.15 - 0.3 * open + flap * 0.1);
      const L = S * (0.4 + (p.span || 2.0) * open);
      if (p.kind === "angel" || p.kind === "feather") {
        // 羽の腕（肩 → 先）に沿って、根元から外・下へ羽根を並べる（先ほど長い）
        const tipX = L * 0.95, tipY = -L * 0.6;
        for (let row = 0; row < 2; row++) for (let i = 0; i < 11; i++) {
          const u = i / 10, px = tipX * u, py = tipY * u - L * 0.18 * Math.sin(u * Math.PI);
          const th = Math.PI / 2 - 0.25 - u * 1.05 - row * 0.15, len = L * (row ? 0.25 + 0.2 * u : 0.35 + 0.5 * u);
          g.save(); g.translate(px + Math.cos(th) * len / 2, py + Math.sin(th) * len / 2); g.rotate(th - Math.PI / 2);
          g.fillStyle = `rgba(${col(row ? p.c2 || "gold" : p.c || "white")},${a * (row ? 0.35 : 0.28)})`; shFeather(g, len / 2);
          g.strokeStyle = `rgba(${col(p.c || "white")},${a * 0.7})`; g.lineWidth = Math.max(1, S * 0.008); shLeaf(g, len / 2); g.stroke(); g.restore();
        }
        g.strokeStyle = `rgba(${col(p.c2 || "gold")},${a * 0.9})`; g.lineWidth = Math.max(2, S * 0.025); g.lineCap = "round";
        g.beginPath(); g.moveTo(0, 0); g.quadraticCurveTo(tipX * 0.5, tipY * 0.5 - L * 0.18, tipX, tipY); g.stroke();
        glow(g, tipX * 0.4, tipY * 0.4, L * 0.5, p.c2 || "gold", a * 0.18);
      } else {
        const elbow = [L * 0.38, -L * 0.5], tips = [[L * 1.02, -L * 0.78], [L * 1.08, -L * 0.3], [L * 0.95, L * 0.1], [L * 0.7, L * 0.42], [L * 0.35, L * 0.55]];
        const ctl = (q, k) => [(elbow[0] + q[0]) / 2 + (q[1] - elbow[1]) * k, (elbow[1] + q[1]) / 2 - (q[0] - elbow[0]) * k];
        const path = () => { g.beginPath(); g.moveTo(0, 0); g.quadraticCurveTo(L * 0.1, -L * 0.45, ...elbow); g.quadraticCurveTo(...ctl(tips[0], -0.12), ...tips[0]); for (let i = 1; i < tips.length; i++) { const [px, py] = tips[i - 1], [qx, qy] = tips[i], mx = (px + qx) / 2, my = (py + qy) / 2; g.quadraticCurveTo(mx + (elbow[0] - mx) * 0.38, my + (elbow[1] - my) * 0.38, qx, qy); } g.quadraticCurveTo(L * 0.12, L * 0.3, 0, S * 0.12); g.closePath(); };
        const gr = g.createRadialGradient(elbow[0], elbow[1], 0, elbow[0], elbow[1], L * 1.1);
        gr.addColorStop(0, `rgba(${col(p.c2 || p.c)},${0.6 * a})`); gr.addColorStop(0.6, `rgba(${col(p.c)},${0.38 * a})`); gr.addColorStop(1, `rgba(${col(p.c)},${0.14 * a})`);
        g.fillStyle = gr; path(); g.fill(); g.strokeStyle = `rgba(${col(p.c2 || p.c)},${0.7 * a})`; g.lineWidth = Math.max(1.5, S * 0.012); path(); g.stroke();
        const bones = () => { g.beginPath(); g.moveTo(0, 0); g.quadraticCurveTo(L * 0.1, -L * 0.45, ...elbow); g.stroke(); for (const tp of tips) { g.beginPath(); g.moveTo(...elbow); g.quadraticCurveTo(...ctl(tp, -0.12), ...tp); g.stroke(); } };
        g.lineCap = "round"; g.strokeStyle = `rgba(${col(p.c)},${0.35 * a})`; g.lineWidth = S * 0.07; bones();
        g.strokeStyle = `rgba(${col(p.bone || "white")},${0.95 * a})`; g.lineWidth = Math.max(2, S * 0.022); bones();
      }
      g.restore();
    }
    g.restore();
  },
  // 暗闇に光る目
  eyes(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.1, 0.4), op = easeOut((lt - 0.1) / 0.25), gap = S * (p.gap || 0.35), s = S * (p.size || 0.16);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.translate(0, -S * (p.fwd || 0));
    for (const side of [-1, 1]) {
      glow(g, side * gap, 0, s * 3.5, p.c || "red", a * 0.6);
      g.save(); g.translate(side * gap, 0); g.rotate(side * 0.25); g.fillStyle = `rgba(${col(p.c || "red")},${a})`;
      g.beginPath(); g.moveTo(-s * 1.3, 0); g.quadraticCurveTo(0, -s * op, s * 1.3, 0); g.quadraticCurveTo(0, s * op, -s * 1.3, 0); g.fill();
      g.fillStyle = `rgba(255,255,220,${a})`; g.beginPath(); g.ellipse(0, 0, s * 0.18, s * 0.6 * op, 0, 0, 7); g.fill(); g.restore();
    }
    g.restore();
  },
  // 渦: 腕が回りながら真ん中へ吸い込む
  vortex(g, f, lt, p, [x, y]) {
    const S = f.S, R = S * (p.r || 1.4) * easeOut(lt / 0.5), a = fadeA(lt, p.d, 0.2, 0.5), arms = p.arms || 5, sp = (p.spin ?? 3) * (p.dir || 1);
    g.save(); g.translate(x, y); g.lineCap = "round";
    for (let i = 0; i < arms; i++) for (let j = 0; j < 3; j++) {
      g.strokeStyle = `rgba(${col(j ? p.c2 || p.c : p.c)},${a * (0.7 - j * 0.2)})`; g.lineWidth = S * (0.05 - j * 0.012);
      g.beginPath(); for (let k = 0; k <= 40; k++) { const u = k / 40, an = i / arms * 6.28 + u * 4.5 * (p.dir || 1) - lt * sp + j * 0.12, rr = R * (1 - u) + S * 0.05; k ? g.lineTo(Math.cos(an) * rr, Math.sin(an) * rr) : g.moveTo(Math.cos(an) * rr, Math.sin(an) * rr); } g.stroke();
    }
    if (p.core !== false) { const gr = g.createRadialGradient(0, 0, 0, 0, 0, R * 0.5); gr.addColorStop(0, `rgba(${col(p.core || "black")},${a})`); gr.addColorStop(1, `rgba(${col(p.core || "black")},0)`); g.fillStyle = gr; g.beginPath(); g.arc(0, 0, R * 0.5, 0, 7); g.fill(); }
    g.restore();
  },
  // 落とし穴: 地面が割れて黒い穴が開き、カードの影が回りながら吸い込まれる
  hole(g, f, lt, p, [x, y], c) {
    const S = f.S, w = f.w, h = f.h, open = easeOut(lt / 0.45), a = fadeA(lt, p.d, 0.05, 0.6), sink = clamp((lt - 0.45) / 0.9);
    if (!c.r) { const R = rng(21); c.r = Array.from({ length: 22 }, () => ({ a: R() * 6.28, v: 0.4 + R() * 0.8, s: 0.03 + R() * 0.05, d: R() * 0.3 })); }
    g.save(); g.translate(x, y);
    // 縁の割れ目
    g.strokeStyle = `rgba(${col(p.c || "brown")},${a})`; g.lineWidth = Math.max(1.5, S * 0.02);
    for (let i = 0; i < 10; i++) { const an = i / 10 * 6.28 + 0.2, r0 = S * 0.55 * open, r1 = r0 + S * 0.35 * open; bolt(g, Math.cos(an) * r0, Math.sin(an) * r0 * 0.75, Math.cos(an) * r1, Math.sin(an) * r1 * 0.75, i * 31, Math.max(1, S * 0.01), p.c || "brown", a * 0.7); }
    // 穴（奥ほど暗い）
    const gr = g.createRadialGradient(0, 0, 0, 0, 0, S * 0.65 * open);
    gr.addColorStop(0, `rgba(0,0,0,${a})`); gr.addColorStop(0.75, `rgba(10,5,0,${a * 0.95})`); gr.addColorStop(1, `rgba(${col(p.c || "brown")},${a * 0.6})`);
    g.fillStyle = gr; g.beginPath(); g.ellipse(0, 0, S * 0.65 * open, S * 0.5 * open, 0, 0, 7); g.fill();
    // 落ちていくカードの影
    if (sink > 0 && sink < 1) { g.save(); g.rotate(sink * 4); const k = 1 - sink; g.fillStyle = `rgba(${col(p.c2 || "white")},${0.55 * k * a})`; g.fillRect(-w * 0.4 * k, -h * 0.4 * k, w * 0.8 * k, h * 0.8 * k); g.restore(); }
    // 飛び散る土
    for (const d of c.r) { const u = clamp((lt - d.d) / 0.6); if (u <= 0 || u >= 1) continue; const rr = S * (0.5 + d.v * u); g.fillStyle = `rgba(${col(p.c || "brown")},${(1 - u) * a})`; g.beginPath(); g.arc(Math.cos(d.a) * rr, Math.sin(d.a) * rr * 0.75 - S * 0.4 * Math.sin(u * Math.PI), S * d.s, 0, 7); g.fill(); }
    g.restore();
  },
  // 地割れ: ジグザグの裂け目が走り、中が光る
  crack(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.05, 0.5), k = easeOut(lt / 0.35), L = S * (p.len || 2.4);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.rotate(p.ang ?? 0.3);
    const R = rng(p.seed || 17), pts = []; for (let i = 0; i <= 14; i++) pts.push([-L / 2 + L * i / 14 * k, (R() - 0.5) * S * 0.35]);
    for (const [w, cc, al] of [[S * 0.22, p.c2 || "fire", 0.35], [S * 0.09, "black", 0.95], [S * 0.03, p.c2 || "orange", 0.9]]) { g.strokeStyle = `rgba(${col(cc)},${al * a})`; g.lineWidth = w; g.lineJoin = "round"; g.beginPath(); pts.forEach(([px, py], i) => i ? g.lineTo(px, py) : g.moveTo(px, py)); g.stroke(); }
    g.restore();
  },
  // 鎖: 盤面の外から対象へ伸びて縛る
  chains(g, f, lt, p, [x, y]) {
    const S = f.S, n = p.n || 4, a = fadeA(lt, p.d, 0.05, 0.5), k = easeOut(lt / 0.45);
    g.save(); g.translate(x, y);
    for (let i = 0; i < n; i++) {
      const an = i / n * 6.28 + 0.6, L = S * 2.4, sx = Math.cos(an) * L, sy = Math.sin(an) * L, ex = Math.cos(an) * S * 0.25 * (1 - k * 0.2), ey = Math.sin(an) * S * 0.25;
      const cx_ = sx + (ex - sx) * k, cy_ = sy + (ey - sy) * k, dist = Math.hypot(cx_ - sx, cy_ - sy), m = Math.floor(dist / (S * 0.12));
      for (let j = 0; j < m; j++) { const u = j / m, px = sx + (cx_ - sx) * u, py = sy + (cy_ - sy) * u; g.save(); g.translate(px, py); g.rotate(an + (j % 2 ? Math.PI / 2 : 0)); g.strokeStyle = `rgba(${col(p.c || "silver")},${a})`; g.lineWidth = Math.max(1.5, S * 0.02); g.beginPath(); g.ellipse(0, 0, S * 0.07, S * 0.04, 0, 0, 7); g.stroke(); g.restore(); }
    }
    if (k >= 1) { g.strokeStyle = `rgba(${col(p.c2 || p.c || "silver")},${a * 0.8})`; g.lineWidth = S * 0.03; for (let i = 0; i < 2; i++) { g.beginPath(); g.ellipse(0, 0, f.w * 0.65, f.h * 0.2, (i ? -1 : 1) * 0.5, 0, 7); g.stroke(); } glow(g, 0, 0, S * 0.9, p.c2 || "purple", a * 0.35); }
    g.restore();
  },
  // 障壁（ドーム）: 六角の模様が光り、波紋
  dome(g, f, lt, p, [x, y]) {
    const S = f.S, R = S * (p.r || 1.6) * easeOut(lt / 0.35), a = fadeA(lt, p.d, 0.05, 0.5);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    const gr = g.createRadialGradient(0, 0, R * 0.6, 0, 0, R); gr.addColorStop(0, `rgba(${col(p.c)},${0.05 * a})`); gr.addColorStop(1, `rgba(${col(p.c)},${0.4 * a})`);
    g.fillStyle = gr; g.beginPath(); g.arc(0, 0, R, 0, 7); g.fill();
    g.strokeStyle = `rgba(${col(p.c2 || "white")},${0.8 * a})`; g.lineWidth = Math.max(1.5, S * 0.02); g.beginPath(); g.arc(0, 0, R, 0, 7); g.stroke();
    g.save(); g.beginPath(); g.arc(0, 0, R, 0, 7); g.clip(); g.strokeStyle = `rgba(${col(p.c2 || "white")},${0.3 * a})`; g.lineWidth = 1;
    const hs = S * 0.22; for (let i = -8; i <= 8; i++) for (let j = -8; j <= 8; j++) { const hx = i * hs * 1.5, hy = j * hs * 1.73 + (i % 2 ? hs * 0.87 : 0); if (Math.hypot(hx, hy) > R) continue; g.beginPath(); for (let k = 0; k < 6; k++) { const an = k / 6 * 6.28; k ? g.lineTo(hx + Math.cos(an) * hs, hy + Math.sin(an) * hs) : g.moveTo(hx + hs, hy); } g.closePath(); g.stroke(); }
    g.restore(); g.restore();
  },
  // 光の剣が降って刺さる（at の周りに n 本）
  swords(g, f, lt, p, [x, y], c) {
    const S = f.S, n = p.n || 5;
    if (!c.s) { const R = rng(p.seed || 23); c.s = Array.from({ length: n }, (_, i) => ({ x: (i - (n - 1) / 2) * S * (p.spread || 0.55) + (R() - 0.5) * S * 0.2, y: (R() - 0.5) * S * 0.6, d: i * (p.gap || 0.08) + R() * 0.05 })); }
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (const s of c.s) {
      const u = lt - s.d; if (u < 0) continue; const k = easeIn(Math.min(1, u / 0.25)), a = fadeA(u, p.d - s.d, 0.05, 0.6);
      g.save(); g.translate(s.x, s.y - S * 2 * (1 - k)); g.rotate(Math.PI); glow(g, 0, 0, S * 0.5, p.c || "gold", a * 0.6); iconPath(g, "sword", S * (p.size || 0.45), p.c || "gold"); g.restore();
      if (k >= 1 && u < 0.6) { g.strokeStyle = `rgba(${col(p.c || "gold")},${1 - (u - 0.25) / 0.35})`; g.lineWidth = 2; g.beginPath(); g.ellipse(s.x, s.y + S * 0.45, S * 0.3 * (u + 0.2), S * 0.1 * (u + 0.2), 0, 0, 7); g.stroke(); }
    }
    g.restore();
  },
  // 歯車
  gears(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.2, 0.5), k = easeOut(lt / 0.4);
    const gs = p.list || [[-0.7, -0.3, 0.42, 1], [0.15, -0.55, 0.3, -1.4], [0.6, 0.25, 0.36, 1.2], [-0.25, 0.55, 0.26, -1.6]];
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (const [gx, gy, r, sp] of gs) { g.save(); g.translate(gx * S * (p.spread || 1.4), gy * S * (p.spread || 1.4)); g.rotate(lt * sp * 2); g.fillStyle = `rgba(${col(p.c || "silver")},${a * 0.85})`; shGear(g, S * r * k, 10); g.restore(); }
    g.restore();
  },
  // 磁力線（左右の極の間の弧）
  field(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.2, 0.5), W = S * (p.w || 1.2);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.lineWidth = Math.max(1.5, S * 0.015);
    for (let i = 1; i <= 6; i++) {
      const hgt = S * 0.15 * i, ph = (lt * 2 + i * 0.2) % 1;
      for (const sgn of [1, -1]) {
        g.strokeStyle = `rgba(${col(i % 2 ? p.c : p.c2 || p.c)},${a * (1 - i / 8)})`; g.setLineDash([S * 0.08, S * 0.06]); g.lineDashOffset = -ph * S * 0.6 * sgn;
        g.beginPath(); g.moveTo(-W / 2, 0); g.bezierCurveTo(-W / 2, sgn * hgt * 1.3, W / 2, sgn * hgt * 1.3, W / 2, 0); g.stroke();
      }
    }
    g.setLineDash([]); glow(g, -W / 2, 0, S * 0.3, p.c, a); glow(g, W / 2, 0, S * 0.3, p.c2 || p.c, a);
    g.restore();
  },
  // 催眠の渦巻き
  spiral(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.2, 0.5), R = S * (p.r || 0.9);
    g.save(); g.translate(x, y); g.rotate(-lt * (p.spin || 5)); g.lineWidth = S * 0.06; g.lineCap = "round";
    for (const [cc, off] of [[p.c || "magenta", 0], [p.c2 || "violet", Math.PI]]) { g.strokeStyle = `rgba(${col(cc)},${a})`; g.beginPath(); for (let k = 0; k <= 80; k++) { const u = k / 80, an = off + u * 6.28 * 3, rr = R * u; k ? g.lineTo(Math.cos(an) * rr, Math.sin(an) * rr) : g.moveTo(0, 0); } g.stroke(); }
    g.restore();
  },
  // 霧・煙が漂う（at の周り）
  mist(g, f, lt, p, [x, y], c) {
    const S = f.S, a = (p.a ?? 0.5) * fadeA(lt, p.d, 0.4, 0.7);
    if (!c.m) { const R = rng(p.seed || 31); c.m = Array.from({ length: p.n || 14 }, () => ({ x: (R() - 0.5) * S * (p.area || 3), y: (R() - 0.5) * S * (p.area || 3) * 0.6, r: S * (0.4 + R() * 0.6), vx: (R() - 0.5) * S * 0.4, ph: R() * 6 })); }
    for (const m of c.m) { glow(g, x + m.x + m.vx * lt + Math.sin(lt + m.ph) * S * 0.1, y + m.y - lt * S * (p.rise || 0.1) * (f.flip ? -1 : 1), m.r * (1 + lt * 0.2), p.c || "purple", a * 0.3); }
  },
  // 触手・影の手が伸びる
  tendrils(g, f, lt, p, [x, y]) {
    const S = f.S, n = p.n || 6, a = fadeA(lt, p.d, 0.1, 0.5), k = easeOut(lt / 0.6);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.lineCap = "round";
    for (let i = 0; i < n; i++) {
      const an = -Math.PI / 2 + (i - (n - 1) / 2) * (p.fan || 0.45), L = S * (p.len || 1.4) * k;
      for (const [w, cc, al] of [[S * 0.12, p.c || "dark", 0.7], [S * 0.04, p.c2 || "purple", 0.9]]) {
        g.strokeStyle = `rgba(${col(cc)},${al * a})`; g.lineWidth = w * (1 - 0.3 * k);
        g.beginPath(); g.moveTo(0, 0); for (let j = 1; j <= 12; j++) { const u = j / 12, wob = Math.sin(u * 7 + lt * 6 + i) * S * 0.12 * u; g.lineTo(Math.cos(an) * L * u - Math.sin(an) * wob, Math.sin(an) * L * u + Math.cos(an) * wob); } g.stroke();
      }
    }
    g.restore();
  },
  // 前へ走る流線（突進・速さ）
  streaks(g, f, lt, p, [x, y], c) {
    const S = f.S, a = fadeA(lt, p.d, 0.05, 0.3);
    if (!c.s) { const R = rng(p.seed || 41); c.s = Array.from({ length: p.n || 18 }, () => ({ x: (R() - 0.5) * S * (p.width || 1.6), d: R() * 0.4, l: 0.4 + R() * 0.8 })); }
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (const s of c.s) { const u = ((lt + s.d) % 0.4) / 0.4, yy = S * (1.2 - 3.2 * u), L = S * s.l; const gr = g.createLinearGradient(0, yy, 0, yy + L); gr.addColorStop(0, `rgba(${col(p.c || "white")},${a})`); gr.addColorStop(1, `rgba(${col(p.c || "white")},0)`); g.strokeStyle = gr; g.lineWidth = Math.max(1.5, S * 0.02); g.beginPath(); g.moveTo(s.x, yy); g.lineTo(s.x, yy + L); g.stroke(); }
    g.restore();
  },
  // 波（横に打ち寄せる）
  waves(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.2, 0.5), W = S * (p.w || 3.2);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (let i = 0; i < 4; i++) {
      const yy = S * (0.6 - i * 0.35) - lt * S * 0.4;
      g.strokeStyle = `rgba(${col(i % 2 ? p.c2 || "ice" : p.c || "cyan")},${a * (0.9 - i * 0.15)})`; g.lineWidth = S * 0.05;
      g.beginPath(); for (let k = 0; k <= 40; k++) { const u = k / 40, xx = -W / 2 + W * u; const yy2 = yy + Math.sin(u * 12 + lt * 6 + i) * S * 0.08; k ? g.lineTo(xx, yy2) : g.moveTo(xx, yy2); } g.stroke();
    }
    g.restore();
  },
  // 竜巻（at に立つ漏斗、少し移動）
  tornado(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.15, 0.5), H = S * (p.h || 1.8);
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (let i = 0; i < 26; i++) {
      const u = i / 25, yy = S * 0.4 - H * u, rr = S * (0.12 + 0.7 * u * u) * easeOut(lt / 0.4), off = Math.sin(lt * 8 + u * 5) * S * 0.08 * u;
      g.strokeStyle = `rgba(${col(i % 3 ? p.c || "sand" : p.c2 || "white")},${a * (0.35 + 0.5 * (1 - u))})`; g.lineWidth = Math.max(1.5, S * 0.03);
      g.beginPath(); g.ellipse(off, yy, rr, rr * 0.28, 0, lt * 10 + u * 3, lt * 10 + u * 3 + 4.5); g.stroke();
    }
    g.restore();
  },
  // サイコロを振るキャラクター（天使のサイコロ = 小さな天使、悪魔のサイコロ = 小悪魔。この盤面用に描いた絵）。
  // 持ち主の手元から飛んできて、カードの前（相手側）で止まり、サイコロを振りかぶって throw 秒に投げる（サイコロは
  // stage.html の tableRoll が転がす）。その後は喜ぶ（天使: 輪が光って羽ばたく / 小悪魔: 笑って尾を振る）
  dicer(g, f, lt, p, [x, y]) {
    const A = f.S * (p.size || 0.5), a = fadeA(lt, p.d, 0.15, 0.5), TH = p.throw ?? 0.9, devil = p.kind === "devil";
    const fly = easeOut(Math.min(1, lt / 0.6));
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    g.translate(0, f.S * (1.1 - 1.55 * fly) + Math.sin(lt * 5) * A * 0.06);   // 手元（下）から前（上）へ、ふわふわ
    g.globalAlpha = a; g.lineJoin = "round"; g.lineCap = "round";
    // 後ろの光（白い置き場の上でも姿が浮くように: 天使は金、小悪魔は暗い赤紫）
    const bg = g.createRadialGradient(0, 0, A * 0.2, 0, 0, A * 1.25);
    bg.addColorStop(0, devil ? "rgba(30,58,138,.6)" : "rgba(250,204,21,.55)"); bg.addColorStop(1, devil ? "rgba(30,58,138,0)" : "rgba(250,204,21,0)");
    g.fillStyle = bg; g.beginPath(); g.arc(0, 0, A * 1.25, 0, 7); g.fill();
    const flap = Math.sin(lt * (devil ? 16 : 12));
    // 羽（天使: 白い羽根、小悪魔: コウモリの翼）
    for (const s of devil ? [-1, 1] : []) {   // 天使の羽は帽子から生やす（下の頭のところ）
      g.save(); g.scale(s, 1); g.rotate(-0.25 - flap * 0.25);
      if (devil) {
        g.fillStyle = "#3b0a1e"; g.strokeStyle = "#9f1239"; g.lineWidth = A * 0.03;
        g.beginPath(); g.moveTo(A * 0.15, -A * 0.1); g.lineTo(A * 0.95, -A * 0.55); g.lineTo(A * 0.8, -A * 0.2); g.lineTo(A * 0.95, 0.05 * A);
        g.lineTo(A * 0.7, A * 0.05); g.lineTo(A * 0.75, A * 0.3); g.lineTo(A * 0.2, A * 0.1); g.closePath(); g.fill(); g.stroke();
      } else {
        g.fillStyle = "#ffffff"; g.strokeStyle = "#b45309"; g.lineWidth = A * 0.025;
        for (let i = 0; i < 4; i++) { g.beginPath(); g.ellipse(A * (0.35 + i * 0.13), -A * (0.2 - i * 0.07), A * 0.32 - i * A * 0.04, A * 0.1, -0.5 + i * 0.25, 0, 7); g.fill(); g.stroke(); }
      }
      g.restore();
    }
    // しっぽ（小悪魔）
    if (devil) { g.strokeStyle = "#4c0519"; g.lineWidth = A * 0.05; g.beginPath(); g.moveTo(0, A * 0.35);
      g.quadraticCurveTo(A * 0.35 * Math.sin(lt * 6), A * 0.7, A * 0.15, A * 0.85); g.stroke();
      g.fillStyle = "#e11d48"; g.beginPath(); g.moveTo(A * 0.15, A * 0.78); g.lineTo(A * 0.27, A * 0.92); g.lineTo(A * 0.06, A * 0.93); g.closePath(); g.fill(); }
    // 体（天使: 白い衣、小悪魔: 濃い紫）
    g.fillStyle = devil ? "#3f3f46" : "#f9a8b8"; g.strokeStyle = devil ? "#18181b" : "#be185d"; g.lineWidth = A * 0.035;
    g.beginPath(); g.ellipse(0, A * 0.18, A * 0.26, A * 0.3, 0, 0, 7); g.fill(); g.stroke();
    // 腕: 投げる前は振りかぶる（後ろ = 下へ）、投げた瞬間に前へ振り抜く
    const wind = lt < TH ? Math.min(1, Math.max(0, (lt - 0.45) / (TH - 0.45))) : 0;
    const swing = lt >= TH ? Math.min(1, (lt - TH) / 0.12) : 0;
    const armA = -Math.PI / 2 + 2.3 * wind - 2.9 * swing * (1 - Math.max(0, (lt - TH - 0.4) / 0.6));
    const hx = Math.cos(armA) * A * 0.5 + A * 0.22, hy = Math.sin(armA) * A * 0.5 + A * 0.05;
    g.strokeStyle = devil ? "#27272a" : "#fde7d4"; g.lineWidth = A * 0.1;
    g.beginPath(); g.moveTo(A * 0.18, A * 0.05); g.lineTo(hx, hy); g.stroke();
    g.beginPath(); g.moveTo(-A * 0.18, A * 0.05); g.lineTo(-A * 0.42, A * 0.15 - (lt > TH ? Math.abs(Math.sin(lt * 8)) * A * 0.2 : 0)); g.stroke();
    if (lt < TH) {   // 手に持ったサイコロ（小さな白い立方体）
      g.fillStyle = devil ? "#dc2626" : "#1d4ed8"; g.strokeStyle = devil ? "#7f1d1d" : "#1e3a8a"; g.lineWidth = A * 0.025;   // 赤い／青いサイコロ
      g.beginPath(); g.roundRect(hx - A * 0.1, hy - A * 0.1, A * 0.2, A * 0.2, A * 0.04); g.fill(); g.stroke();
      g.fillStyle = "#fff"; g.beginPath(); g.arc(hx, hy, A * 0.03, 0, 7); g.fill();
    }
    // 頭
    g.fillStyle = devil ? "#52525b" : "#fde7d4"; g.strokeStyle = devil ? "#18181b" : "#b45309"; g.lineWidth = A * 0.03;
    g.beginPath(); g.arc(0, -A * 0.28, A * 0.24, 0, 7); g.fill(); g.stroke();
    if (devil) {   // 角・赤い目・にやりとした口
      g.fillStyle = "#e5e7eb"; for (const s of [-1, 1]) { g.beginPath(); g.moveTo(s * A * 0.13, -A * 0.45); g.quadraticCurveTo(s * A * 0.3, -A * 0.6, s * A * 0.28, -A * 0.72); g.lineTo(s * A * 0.06, -A * 0.48); g.closePath(); g.fill(); }
      g.fillStyle = "#f43f5e"; g.shadowColor = "#f43f5e"; g.shadowBlur = A * 0.15;
      for (const s of [-1, 1]) { g.beginPath(); g.ellipse(s * A * 0.09, -A * 0.31, A * 0.05, A * 0.035, s * 0.4, 0, 7); g.fill(); }
      g.shadowBlur = 0; g.strokeStyle = "#fecdd3"; g.lineWidth = A * 0.025;
      const laugh = lt > TH ? 0.6 + 0.4 * Math.abs(Math.sin(lt * 14)) : 0.4;
      g.beginPath(); g.arc(0, -A * 0.22, A * 0.1, 0.2, Math.PI - 0.2); g.stroke();
      g.fillStyle = "#1c0010"; g.beginPath(); g.ellipse(0, -A * 0.17, A * 0.07, A * 0.03 * laugh * 2, 0, 0, 7); g.fill();
    } else {   // カードの絵に合わせて: 桃色の帽子をかぶり、帽子の両側から白い天使の羽が生えて羽ばたく
      for (const sd of [-1, 1]) {
        g.save(); g.translate(sd * A * 0.22, -A * 0.44); g.scale(sd, 1); g.rotate(-0.1 - flap * 0.3);
        g.fillStyle = "#ffffff"; g.strokeStyle = "#94a3b8"; g.lineWidth = A * 0.02;
        // 羽根を上から下へ短くして扇に（ふっくらした小さな翼）
        for (let i = 3; i >= 0; i--) { g.beginPath(); g.ellipse(A * (0.17 - i * 0.015), A * (-0.05 + i * 0.06), A * (0.2 - i * 0.035), A * 0.075, -0.35 + i * 0.22, 0, 7); g.fill(); g.stroke(); }
        g.fillStyle = "#fff"; g.beginPath(); g.ellipse(A * 0.06, 0, A * 0.08, A * 0.1, 0, 0, 7); g.fill();   // 付け根
        g.restore();
      }
      const hg = g.createLinearGradient(0, -A * 0.62, 0, -A * 0.34); hg.addColorStop(0, "#f9a8d4"); hg.addColorStop(1, "#db2777");
      g.fillStyle = hg; g.strokeStyle = "#9d174d"; g.lineWidth = A * 0.025;
      g.beginPath(); g.arc(0, -A * 0.38, A * 0.25, Math.PI, 0); g.closePath(); g.fill(); g.stroke();                 // 丸い帽子
      g.beginPath(); g.ellipse(0, -A * 0.38, A * 0.31, A * 0.06, 0, 0, 7); g.fill(); g.stroke();                       // つば
      g.fillStyle = "rgba(255,255,255,.55)"; g.beginPath(); g.ellipse(-A * 0.08, -A * 0.52, A * 0.07, A * 0.035, -0.4, 0, 7); g.fill();
      g.fillStyle = "#1e3a8a"; for (const s of [-1, 1]) { g.beginPath(); g.arc(s * A * 0.08, -A * 0.29, A * 0.03, 0, 7); g.fill(); }
      g.strokeStyle = "#be185d"; g.lineWidth = A * 0.025; g.beginPath(); g.arc(0, -A * 0.22, A * 0.07, 0.3, Math.PI - 0.3); g.stroke();
      g.fillStyle = "rgba(244,114,182,.5)"; for (const s of [-1, 1]) { g.beginPath(); g.arc(s * A * 0.15, -A * 0.22, A * 0.04, 0, 7); g.fill(); }
    }
    // 投げた瞬間のきらめき（天使: 金、小悪魔: 赤）
    if (lt >= TH && lt < TH + 0.35) { const u = (lt - TH) / 0.35; glow(g, hx, hy - A * 0.2 * u, A * (0.3 + 0.5 * u), devil ? "red" : "gold", 0.9 * (1 - u)); }
    g.restore();
  },
  // 墓場から蘇る（リビングデッドの呼び声。この盤面用に描いた絵）: 土が盛り上がって割れ、傾いた墓石が並び、骨ばった腕が
  // 何本も土から突き出て宙をかく → 真ん中から、ぼろをまとったゾンビの上半身がゆっくり這い上がり、光る目が開いて腕を前へ。
  // 色は灰と不気味な紫（緑は使わない）。持ち主から見た向きで、持ち主から見て奥（相手側）へ起き上がる
  zombie(g, f, lt, p, [x, y], c) {
    const A = f.S * (p.size || 1), a = fadeA(lt, p.d, 0.15, 0.6), R0 = rng(p.seed || 66);
    if (!c.h) c.h = Array.from({ length: p.n || 5 }, (_, i) => ({ x: (i / ((p.n || 5) - 1) - 0.5) * A * 1.5 + (R0() - 0.5) * A * 0.15,
      y: (R0() - 0.3) * A * 0.35, d: 0.15 + R0() * 0.7, s: 0.75 + R0() * 0.4, ph: R0() * 6, side: R0() < 0.5 ? -1 : 1 }));
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    g.globalAlpha = a; g.lineJoin = "round"; g.lineCap = "round";
    // 土の盛り上がりと割れ目（暗い灰紫）
    const op = easeOut(lt / 0.5);
    const gr = g.createRadialGradient(0, 0, 0, 0, 0, A * 1.0 * op);
    gr.addColorStop(0, "rgba(10,6,16,.95)"); gr.addColorStop(0.6, "rgba(38,30,48,.85)"); gr.addColorStop(1, "rgba(60,50,70,0)");
    g.fillStyle = gr; g.beginPath(); g.ellipse(0, 0, A * 1.0 * op, A * 0.6 * op, 0, 0, 7); g.fill();
    g.strokeStyle = "rgba(168,85,247,.7)"; g.lineWidth = Math.max(1.5, A * 0.015);
    for (let i = 0; i < 9; i++) { const an = i / 9 * 6.28 + 0.3, r0 = A * 0.25 * op, r1 = A * 0.9 * op; bolt(g, Math.cos(an) * r0, Math.sin(an) * r0 * 0.6, Math.cos(an) * r1, Math.sin(an) * r1 * 0.6, i * 17 + 3, Math.max(1, A * 0.008), "170,90,240", 0.6); }
    // 傾いた墓石（奥に 3 つ、地面からせり上がる）
    for (const [tx, ty, rot, sz] of [[-0.75, -0.55, -0.18, 0.9], [0, -0.75, 0.06, 1.1], [0.72, -0.5, 0.22, 0.85]]) {
      const u = easeOut(clamp((lt - 0.05) / 0.5)), W = A * 0.26 * sz, H = A * 0.36 * sz * u;
      g.save(); g.translate(tx * A, ty * A); g.rotate(rot);
      g.fillStyle = "#4b4556"; g.strokeStyle = "#1e1b24"; g.lineWidth = A * 0.015;
      g.beginPath(); g.moveTo(-W / 2, 0); g.lineTo(-W / 2, -H + W / 2); g.arc(0, -H + W / 2, W / 2, Math.PI, 0); g.lineTo(W / 2, 0); g.closePath(); g.fill(); g.stroke();
      if (u > 0.6) { g.strokeStyle = "#7c7289"; g.lineWidth = A * 0.02; g.beginPath(); g.moveTo(0, -H * 0.75); g.lineTo(0, -H * 0.3); g.moveTo(-W * 0.22, -H * 0.6); g.lineTo(W * 0.22, -H * 0.6); g.stroke(); }
      g.restore();
    }
    // 骨ばった腕が土から突き出て、指が宙をかく
    const arm = (L, k, wig, rot) => {
      g.save(); g.rotate(rot);
      g.strokeStyle = "#8d8798"; g.lineWidth = A * 0.07; g.beginPath(); g.moveTo(0, 0);
      const ex = Math.sin(wig) * A * 0.06, ey = -L * k; g.quadraticCurveTo(ex * 2, ey * 0.55, ex, ey); g.stroke();
      g.strokeStyle = "#5b5466"; g.lineWidth = A * 0.025; g.beginPath(); g.moveTo(-A * 0.01, -L * k * 0.3); g.lineTo(ex * 0.6 + A * 0.01, ey * 0.7); g.stroke();   // ぼろ布の影
      g.strokeStyle = "#a8a2b3"; g.lineWidth = A * 0.022;
      for (let j = -2; j <= 2; j++) { const fa = -Math.PI / 2 + j * 0.32 + Math.sin(wig * 1.7 + j) * 0.25, fl = A * (0.09 + 0.02 * (2 - Math.abs(j)));
        g.beginPath(); g.moveTo(ex + j * A * 0.012, ey); const mx = ex + Math.cos(fa) * fl * 0.55, my = ey + Math.sin(fa) * fl * 0.55; g.lineTo(mx, my);
        g.lineTo(mx + Math.cos(fa + 0.5 * Math.sin(wig + j)) * fl * 0.5, my + Math.sin(fa + 0.5 * Math.sin(wig + j)) * fl * 0.5); g.stroke(); }
      g.restore();
    };
    for (const h of c.h) {
      const k = easeOut(clamp((lt - h.d) / 0.55)); if (k <= 0) continue;
      const sink = clamp((lt - (p.rise ?? 1.3) - 0.4) / 0.6);   // ゾンビが出てきたら腕は引っ込む
      g.save(); g.translate(h.x, h.y);
      g.fillStyle = "rgba(20,14,26,.9)"; g.beginPath(); g.ellipse(0, 0, A * 0.1, A * 0.04, 0, 0, 7); g.fill();   // 土の穴
      arm(A * 0.42 * h.s, k * (1 - sink * 0.8), lt * 7 + h.ph, h.side * 0.18 + Math.sin(lt * 2 + h.ph) * 0.08);
      g.restore();
    }
    // ゾンビの上半身が這い上がる（rise 秒から）
    const zu = easeOut(clamp((lt - (p.rise ?? 1.3)) / 1.0));
    if (zu > 0) {
      g.save(); g.translate(0, A * 0.15 - zu * A * 0.55);
      g.beginPath(); g.rect(-A * 2, -A * 3, A * 4, A * 3 + A * 0.15 + (1 - zu) * 0 + zu * A * 0.55 - A * 0.02); g.clip();   // 地面より下は見せない
      const sway = Math.sin(lt * 2.2) * 0.06; g.rotate(sway);
      // 胴（ぼろぼろの布）
      g.fillStyle = "#3f3a4a"; g.strokeStyle = "#16131b"; g.lineWidth = A * 0.02;
      g.beginPath(); g.moveTo(-A * 0.3, A * 0.3); g.lineTo(-A * 0.26, -A * 0.12); g.quadraticCurveTo(0, -A * 0.26, A * 0.26, -A * 0.12); g.lineTo(A * 0.3, A * 0.3);
      for (let i = 0; i <= 6; i++) g.lineTo(A * 0.3 - i * A * 0.1, A * (0.3 + (i % 2 ? 0.08 : 0))); g.closePath(); g.fill(); g.stroke();
      g.strokeStyle = "#5b5466"; g.lineWidth = A * 0.015; for (const sx of [-0.12, 0.05, 0.16]) { g.beginPath(); g.moveTo(A * sx, -A * 0.1); g.lineTo(A * (sx + 0.03), A * 0.25); g.stroke(); }
      // 前へ伸ばす両腕
      const reach = clamp((lt - (p.rise ?? 1.3) - 0.5) / 0.6);
      g.strokeStyle = "#8d8798"; g.lineWidth = A * 0.075;
      for (const s of [-1, 1]) { g.beginPath(); g.moveTo(s * A * 0.24, -A * 0.08); g.quadraticCurveTo(s * A * 0.42, -A * 0.2 - reach * A * 0.1, s * A * (0.32 - 0.1 * reach), -A * (0.3 + 0.3 * reach) + Math.sin(lt * 5 + s) * A * 0.03); g.stroke(); }
      // 頭（灰色の肌・こけた頬・ぼさぼさの髪・光る紫の目・開いた口）
      g.fillStyle = "#9a93a6"; g.strokeStyle = "#16131b"; g.lineWidth = A * 0.02;
      g.beginPath(); g.ellipse(0, -A * 0.32, A * 0.15, A * 0.18, 0, 0, 7); g.fill(); g.stroke();
      g.fillStyle = "#2a2531"; g.beginPath(); for (let i = 0; i <= 8; i++) { const an = Math.PI + i / 8 * Math.PI; g.lineTo(Math.cos(an) * A * 0.17, -A * 0.38 + Math.sin(an) * A * (0.16 + (i % 2) * 0.05)); } g.closePath(); g.fill();
      g.fillStyle = "rgba(60,50,70,.5)"; for (const s of [-1, 1]) { g.beginPath(); g.ellipse(s * A * 0.08, -A * 0.25, A * 0.035, A * 0.05, 0, 0, 7); g.fill(); }
      const eye = clamp((lt - (p.rise ?? 1.3) - 0.3) / 0.3);
      g.fillStyle = `rgba(216,180,254,${eye})`; g.shadowColor = "#c084fc"; g.shadowBlur = A * 0.15;
      for (const s of [-1, 1]) { g.beginPath(); g.ellipse(s * A * 0.06, -A * 0.34, A * 0.03, A * 0.022 * (0.4 + 0.6 * eye), 0, 0, 7); g.fill(); }
      g.shadowBlur = 0; g.fillStyle = "#120e16"; g.beginPath(); g.ellipse(0, -A * 0.22, A * 0.05, A * 0.02 + A * 0.025 * Math.abs(Math.sin(lt * 3)), 0, 0, 7); g.fill();
      g.restore();
    }
    g.restore();
  },
  // 墓荒らしの小人（この盤面用に描いた絵。緑の肌・にやりと笑う大きな歯・茶色の帽子・スコップ）: カードから相手の墓地へ
  // 跳ねながら走り（0〜walk 秒）、墓地でスコップを振るって土を掘り（〜dig 秒、土が飛ぶ・紫に光るカードが出てくる）、
  // カードを頭の上に掲げて持ち主の方へ走って帰る。対象がなければ相手側の帯へ
  robber(g, f, lt, p, _xy, c) {
    const A = f.S * (p.size || 0.6), a = fadeA(lt, p.d, 0.1, 0.4), W = p.walk ?? 1.1, D = p.dig ?? 2.3;
    const B = f.bounds, home = [f.cx, f.cy];
    const gy = f.tg[0] || [f.cx, f.flip ? B.y1 : B.y0];
    let x, y, carry = false, digging = false, dir;
    if (lt < W) { const u = easeOut(lt / W); x = home[0] + (gy[0] - home[0]) * u; y = home[1] + (gy[1] - home[1]) * u; dir = Math.sign(gy[0] - home[0]) || 1; }
    else if (lt < D) { x = gy[0] - A * 0.35 * (Math.sign(gy[0] - home[0]) || 1); y = gy[1]; digging = true; dir = Math.sign(gy[0] - home[0]) || 1; }
    else { const u = clamp((lt - D) / (p.d - D - 0.2)); const e = u * u * (3 - 2 * u); x = gy[0] + (home[0] - gy[0]) * e; y = gy[1] + (home[1] - gy[1]) * e; carry = true; dir = Math.sign(home[0] - gy[0]) || -1; }
    const run = !digging, hop = run ? Math.abs(Math.sin(lt * 14)) * A * 0.12 : 0;
    // 掘った穴と飛ぶ土（墓地のマス）
    if (lt > W) {
      const u = clamp((lt - W) / (D - W)), hs = A * (0.25 + 0.25 * u);
      g.save(); g.globalAlpha = a * (1 - clamp((lt - D - 0.8) / 0.6));
      g.fillStyle = "rgba(30,18,10,.9)"; g.beginPath(); g.ellipse(gy[0], gy[1], hs, hs * 0.55, 0, 0, 7); g.fill();
      g.restore();
      if (!c.dirt) { const R = rng(41); c.dirt = Array.from({ length: 26 }, () => ({ t: W + R() * (D - W - 0.3), a: -Math.PI / 2 + (R() - 0.5) * 1.6, v: 0.6 + R() * 0.7, s: 0.03 + R() * 0.04 })); }
      for (const d0 of c.dirt) { const u2 = (lt - d0.t) / 0.5; if (u2 <= 0 || u2 >= 1) continue;
        const rr = A * d0.v * u2, px = gy[0] + Math.cos(d0.a) * rr * dir * -1, py = gy[1] + (Math.sin(d0.a) * rr + A * 1.2 * u2 * u2) * (f.flip ? -1 : 1);
        g.fillStyle = `rgba(110,70,40,${a * (1 - u2)})`; g.beginPath(); g.arc(px, py, A * d0.s, 0, 7); g.fill(); }
    }
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.translate(0, -hop);
    g.globalAlpha = a; g.lineJoin = "round"; g.lineCap = "round";
    g.fillStyle = "rgba(0,0,0,.3)"; g.beginPath(); g.ellipse(0, A * 0.55 + hop, A * 0.3, A * 0.08, 0, 0, 7); g.fill();   // 影
    g.scale(dir, 1);   // 進む向きを向く
    const ln = A * 0.04, st = "#14301a";
    // 墓荒らしの特徴（緑の先のとがったフードのマント・フードの奥の白い顔・白い爪の手・スコップ）を、二頭身の可愛い形で
    // 足（緑のぶかぶかのズボン、走る時は交互に）
    const leg = run ? Math.sin(lt * 14) * 0.6 : 0;
    for (const s2 of [-1, 1]) {
      const lx = s2 * A * 0.1 + Math.sin(leg * s2) * A * 0.12;
      g.fillStyle = "#2f6b2f"; g.strokeStyle = st; g.lineWidth = ln * 0.5;
      g.beginPath(); g.ellipse(lx, A * 0.42, A * 0.1, A * 0.13, 0, 0, 7); g.fill(); g.stroke();
      g.fillStyle = "#3f2a14"; g.beginPath(); g.ellipse(lx + A * 0.03, A * 0.54, A * 0.09, A * 0.05, 0, 0, 7); g.fill();
    }
    // スコップ（背中側、掘る時は振り下ろす）
    const sw = digging ? Math.sin((lt - W) * 11) : 0.3;
    g.save(); g.translate(A * 0.14, A * 0.08); g.rotate(digging ? 0.9 + sw * 0.7 : carry ? -2.6 : -0.5);
    g.strokeStyle = "#8b5a2b"; g.lineWidth = A * 0.045; g.beginPath(); g.moveTo(0, A * 0.1); g.lineTo(0, -A * 0.5); g.stroke();
    g.fillStyle = "#cbd5e1"; g.strokeStyle = "#475569"; g.lineWidth = ln * 0.5;
    g.beginPath(); g.moveTo(-A * 0.09, -A * 0.48); g.lineTo(A * 0.09, -A * 0.48); g.lineTo(A * 0.08, -A * 0.68); g.quadraticCurveTo(0, -A * 0.78, -A * 0.08, -A * 0.68); g.closePath(); g.fill(); g.stroke();
    g.fillStyle = "rgba(255,255,255,.7)"; g.fillRect(-A * 0.05, -A * 0.66, A * 0.025, A * 0.14);
    g.restore();
    // 体: 丸い緑のマント（裾はぎざぎざ、少し揺れる）
    const flap = run ? Math.sin(lt * 14) * A * 0.02 : 0;
    const cg = g.createLinearGradient(-A * 0.3, 0, A * 0.3, 0); cg.addColorStop(0, "#2e7d32"); cg.addColorStop(0.6, "#43a047"); cg.addColorStop(1, "#1b5e20");
    g.fillStyle = cg; g.strokeStyle = st; g.lineWidth = ln * 0.6;
    g.beginPath(); g.moveTo(-A * 0.16, -A * 0.08); g.quadraticCurveTo(-A * 0.34, A * 0.12, -A * 0.3, A * 0.36);
    for (let i = 0; i <= 6; i++) g.lineTo(-A * 0.3 + i * A * 0.1, A * (0.36 + (i % 2 ? 0.05 : 0)) + (i % 2 ? flap : -flap));
    g.quadraticCurveTo(A * 0.34, A * 0.12, A * 0.16, -A * 0.08); g.closePath(); g.fill(); g.stroke();
    // 白い爪の手（前に出す。カードを掲げる時は上へ）
    const claw = (hx, hy, rot) => {
      g.save(); g.translate(hx, hy); g.rotate(rot);
      g.fillStyle = "#f1f5f9"; g.strokeStyle = "#64748b"; g.lineWidth = ln * 0.4;
      g.beginPath(); g.ellipse(0, 0, A * 0.07, A * 0.06, 0, 0, 7); g.fill(); g.stroke();
      for (let j = -1; j <= 1; j++) { g.beginPath(); g.moveTo(j * A * 0.04 - A * 0.015, -A * 0.03); g.lineTo(j * A * 0.05, -A * 0.12); g.lineTo(j * A * 0.04 + A * 0.015, -A * 0.03); g.closePath(); g.fill(); g.stroke(); }
      g.restore();
    };
    if (carry) { claw(-A * 0.16, -A * 0.62, 0); claw(A * 0.16, -A * 0.62, 0); }
    else { const wig = run ? Math.sin(lt * 14) * 0.3 : Math.sin(lt * 6) * 0.15; claw(-A * 0.1, A * 0.1, wig - 0.2); claw(A * 0.12, A * 0.08, -wig + 0.2); }
    // 頭: 大きな緑のとがったフード（先が後ろへ垂れて揺れる）と、奥の暗がりの白い顔・光る大きな目・いたずらな笑い
    const tip = Math.sin(lt * (run ? 12 : 4)) * A * 0.05;
    g.fillStyle = "#388e3c"; g.strokeStyle = st; g.lineWidth = ln * 0.6;
    g.beginPath(); g.moveTo(-A * 0.27, -A * 0.08); g.bezierCurveTo(-A * 0.36, -A * 0.5, -A * 0.12, -A * 0.66, A * 0.02, -A * 0.62);
    g.quadraticCurveTo(-A * 0.2 + tip, -A * 0.82, -A * 0.36 + tip, -A * 0.76);   // 垂れたフードの先
    g.quadraticCurveTo(-A * 0.05, -A * 0.8, A * 0.14, -A * 0.6);
    g.bezierCurveTo(A * 0.34, -A * 0.48, A * 0.34, -A * 0.18, A * 0.27, -A * 0.08); g.closePath(); g.fill(); g.stroke();
    g.fillStyle = "#4caf50"; g.beginPath(); g.ellipse(-A * 0.06, -A * 0.5, A * 0.1, A * 0.05, -0.5, 0, 7); g.fill();   // フードのつや
    g.fillStyle = "#0b1a0d"; g.beginPath(); g.ellipse(A * 0.02, -A * 0.28, A * 0.2, A * 0.18, 0, 0, 7); g.fill();          // フードの奥の暗がり
    g.fillStyle = "#e8e4dc"; g.beginPath(); g.ellipse(A * 0.03, -A * 0.25, A * 0.15, A * 0.14, 0, 0, 7); g.fill();          // 白い顔
    const bl = ((lt + 0.4) % 1.7) < 0.1 ? 0.15 : 1;
    for (const ex of [-0.04, 0.1]) {   // 大きな黄色い目（光る）
      g.fillStyle = "#facc15"; g.shadowColor = "#fde047"; g.shadowBlur = A * 0.08;
      g.beginPath(); g.ellipse(A * ex, -A * 0.28, A * 0.045, A * 0.055 * bl, 0, 0, 7); g.fill(); g.shadowBlur = 0;
      if (bl === 1) { g.fillStyle = "#1c1917"; g.beginPath(); g.arc(A * (ex + 0.012), -A * 0.275, A * 0.022, 0, 7); g.fill();
        g.fillStyle = "#fff"; g.beginPath(); g.arc(A * (ex + 0.02), -A * 0.29, A * 0.01, 0, 7); g.fill(); }
    }
    g.fillStyle = "#7f1d1d"; g.beginPath(); g.moveTo(-A * 0.04, -A * 0.19); g.quadraticCurveTo(A * 0.04, -A * 0.12, A * 0.12, -A * 0.19); g.quadraticCurveTo(A * 0.04, -A * 0.16, -A * 0.04, -A * 0.19); g.fill();   // にやり
    g.fillStyle = "#fff"; g.fillRect(A * 0.0, -A * 0.185, A * 0.02, A * 0.02); g.fillRect(A * 0.06, -A * 0.185, A * 0.02, A * 0.02);   // 小さな歯
    g.fillStyle = "rgba(244,114,182,.45)"; for (const cx2 of [-0.07, 0.13]) { g.beginPath(); g.arc(A * cx2, -A * 0.2, A * 0.025, 0, 7); g.fill(); }   // ほっぺ
    // 掲げたカード（紫に光る）
    if (carry || (digging && lt > D - 0.4)) {
      const cy0 = carry ? -A * 0.82 : A * 0.1 - (lt - (D - 0.4)) / 0.4 * A * 0.5;
      g.shadowColor = "#c084fc"; g.shadowBlur = A * 0.3; g.fillStyle = "#ede9fe"; g.strokeStyle = "#7c3aed"; g.lineWidth = ln * 0.8;
      g.beginPath(); g.roundRect(-A * 0.16, cy0 - A * 0.22, A * 0.32, A * 0.44, A * 0.03); g.fill(); g.stroke();
      g.shadowBlur = 0; g.fillStyle = "#a78bfa"; g.fillRect(-A * 0.11, cy0 - A * 0.15, A * 0.22, A * 0.18);
    }
    g.restore();
  },
  // 磁石の戦士の合体（マグネット・バルキリオン。この盤面用に描いた絵）: α（黄）・β（赤）・γ（緑）の部品が磁力の線を引きながら
  // 渦を巻いて集まり（〜snap 秒）、0.3 秒おきに 3 回噛み合って（衝撃波）、巨大な機械の戦士（U 字の磁石の兜・金の胴・
  // 赤い肩・緑の脚・大剣と丸い盾）が現れて目が光り、slash 秒に大剣を相手側へ振り抜く
  magna(g, f, lt, p, [x, y], c) {
    const A = f.S * (p.size || 1.6), a = fadeA(lt, p.d, 0.1, 0.6), SN = p.snap ?? 1.3, SL = p.slash ?? 3.0;
    const COLS = [["#facc15", "#a16207", "250,204,21"], ["#ef4444", "#7f1d1d", "239,68,68"], ["#22c55e", "#14532d", "34,197,94"]];
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    g.globalAlpha = a; g.lineJoin = "round"; g.lineCap = "round";
    const join = i => SN + i * 0.3;   // i 番目が噛み合う時刻
    const dest = [[0, -A * 0.42], [0, -A * 0.05], [0, A * 0.32]];   // 頭と腕（β）・胴（α）・脚（γ）の位置
    const order = [1, 0, 2];   // 赤（上）→ 黄（胴）→ 緑（脚）の順に噛み合う
    // 磁力の線（集まる間）
    if (lt < join(2) + 0.2) {
      const k = Math.min(1, lt / 0.4) * (1 - clamp((lt - join(2)) / 0.2));
      for (let i = 0; i < 7; i++) {
        const r = A * (0.4 + i * 0.13), wob = Math.sin(lt * 6 + i) * 0.1;
        g.strokeStyle = `rgba(${i % 2 ? "250,204,21" : "239,68,68"},${0.35 * k})`; g.lineWidth = Math.max(1.5, A * 0.012);
        g.beginPath(); g.ellipse(0, 0, r * 0.55, r * (1 + wob), 0, 0, 7); g.stroke();
      }
    }
    // 集まる部品（3 方向から渦を巻いて）
    for (let j = 0; j < 3; j++) {
      const i = order[j], tj = join(j); if (lt >= tj) continue;
      const u = easeOut(clamp(lt / tj)), ang = j * 2.094 + 0.5 + (1 - u) * 4, R = A * 1.6 * (1 - u);
      const px = dest[i][0] + Math.cos(ang) * R, py = dest[i][1] + Math.sin(ang) * R;
      g.save(); g.translate(px, py); g.rotate((1 - u) * 6);
      glow(g, 0, 0, A * 0.35, COLS[i][2], 0.5);
      g.fillStyle = COLS[i][0]; g.strokeStyle = COLS[i][1]; g.lineWidth = A * 0.02;
      // U 字の磁石の形
      g.beginPath(); g.arc(0, 0, A * 0.16, Math.PI, 0); g.lineTo(A * 0.16, A * 0.16); g.lineTo(A * 0.08, A * 0.16); g.lineTo(A * 0.08, 0); g.arc(0, 0, A * 0.08, 0, Math.PI, true); g.lineTo(-A * 0.08, A * 0.16); g.lineTo(-A * 0.16, A * 0.16); g.closePath(); g.fill(); g.stroke();
      g.fillStyle = "#e5e7eb"; g.fillRect(-A * 0.16, A * 0.1, A * 0.08, A * 0.06); g.fillRect(A * 0.08, A * 0.1, A * 0.08, A * 0.06);
      g.restore();
    }
    // 噛み合う衝撃波と火花
    for (let j = 0; j < 3; j++) {
      const u = (lt - join(j)) / 0.45; if (u < 0 || u > 1) continue;
      const i = order[j];
      g.strokeStyle = `rgba(${COLS[i][2]},${1 - u})`; g.lineWidth = A * 0.04 * (1 - u);
      g.beginPath(); g.arc(dest[i][0], dest[i][1], A * (0.2 + u * 0.9), 0, 7); g.stroke();
      g.strokeStyle = `rgba(255,255,255,${1 - u})`; g.lineWidth = A * 0.012;
      for (let k = 0; k < 10; k++) { const an = k * 0.628 + j; g.beginPath(); g.moveTo(dest[i][0] + Math.cos(an) * A * 0.15, dest[i][1] + Math.sin(an) * A * 0.15);
        g.lineTo(dest[i][0] + Math.cos(an) * A * (0.3 + u * 0.5), dest[i][1] + Math.sin(an) * A * (0.3 + u * 0.5)); g.stroke(); }
    }
    // 合体した戦士
    const built = j => lt >= join(j);
    const grow = 0.85 + 0.15 * easeOut(clamp((lt - join(2)) / 0.5));
    const pw = clamp((lt - join(2)) / 0.4);
    if (built(0)) {
      g.save(); g.scale(grow, grow);
      if (pw > 0) {   // 背中の光
        const rg = g.createRadialGradient(0, -A * 0.1, A * 0.1, 0, -A * 0.1, A * 1.1);
        rg.addColorStop(0, `rgba(255,240,180,${0.6 * pw})`); rg.addColorStop(1, "rgba(255,200,60,0)");
        g.fillStyle = rg; g.beginPath(); g.arc(0, -A * 0.1, A * 1.1, 0, 7); g.fill();
      }
      const metal = (c0, c1, path) => { g.fillStyle = c0; g.strokeStyle = c1; g.lineWidth = A * 0.018; g.beginPath(); path(); g.fill(); g.stroke(); };
      // 脚（γ 緑）
      if (built(2)) for (const sx of [-1, 1]) metal("#22c55e", "#14532d", () => { g.moveTo(sx * A * 0.06, A * 0.12); g.lineTo(sx * A * 0.22, A * 0.14); g.lineTo(sx * A * 0.2, A * 0.5); g.lineTo(sx * A * 0.06, A * 0.5); g.closePath(); });
      // 胴（α 金）
      if (built(1)) {
        metal("#facc15", "#713f12", () => { g.moveTo(-A * 0.24, -A * 0.2); g.lineTo(A * 0.24, -A * 0.2); g.lineTo(A * 0.18, A * 0.15); g.lineTo(-A * 0.18, A * 0.15); g.closePath(); });
        g.fillStyle = `rgba(56,189,248,${0.6 + 0.4 * pw})`; g.beginPath(); g.arc(0, -A * 0.04, A * 0.06, 0, 7); g.fill();   // 胸の核
        g.strokeStyle = "#a16207"; g.lineWidth = A * 0.012; g.beginPath(); g.moveTo(-A * 0.2, -A * 0.12); g.lineTo(0, A * 0.02); g.lineTo(A * 0.2, -A * 0.12); g.stroke();
      }
      // 肩・腕・頭（β 赤と銀）
      const raise = clamp((lt - (SL - 0.5)) / 0.4), swing = clamp((lt - SL) / 0.15);
      const swA = -0.4 - 1.6 * raise + 2.6 * swing;   // 大剣の角度（振りかぶって振り下ろす）
      for (const sx of [-1, 1]) metal("#ef4444", "#7f1d1d", () => { g.ellipse(sx * A * 0.27, -A * 0.2, A * 0.11, A * 0.08, 0, 0, 7); });
      // 盾（左）
      metal("#cbd5e1", "#334155", () => { g.arc(-A * 0.4, -A * 0.02, A * 0.15, 0, 7); });
      g.fillStyle = "#ef4444"; g.beginPath(); g.arc(-A * 0.4, -A * 0.02, A * 0.07, 0, 7); g.fill();
      g.fillStyle = "#facc15"; g.beginPath(); g.arc(-A * 0.4, -A * 0.02, A * 0.03, 0, 7); g.fill();
      // 大剣（右）
      g.save(); g.translate(A * 0.33, -A * 0.18); g.rotate(swA);
      g.fillStyle = "#e2e8f0"; g.strokeStyle = "#475569"; g.lineWidth = A * 0.012;
      g.beginPath(); g.moveTo(-A * 0.045, -A * 0.08); g.lineTo(-A * 0.045, -A * 0.78); g.lineTo(0, -A * 0.88); g.lineTo(A * 0.045, -A * 0.78); g.lineTo(A * 0.045, -A * 0.08); g.closePath(); g.fill(); g.stroke();
      if (pw > 0) { g.strokeStyle = `rgba(250,204,21,${0.8 * pw})`; g.lineWidth = A * 0.02; g.shadowColor = "#fde047"; g.shadowBlur = A * 0.2; g.beginPath(); g.moveTo(0, -A * 0.1); g.lineTo(0, -A * 0.82); g.stroke(); g.shadowBlur = 0; }
      g.fillStyle = "#ef4444"; g.fillRect(-A * 0.12, -A * 0.1, A * 0.24, A * 0.05);
      g.fillStyle = "#a16207"; g.fillRect(-A * 0.025, -A * 0.05, A * 0.05, A * 0.12);
      g.restore();
      // 頭: U 字の磁石の兜（赤、先は銀）と光る目
      metal("#9ca3af", "#1f2937", () => { g.roundRect(-A * 0.09, -A * 0.44, A * 0.18, A * 0.2, A * 0.04); });
      metal("#ef4444", "#7f1d1d", () => { g.arc(0, -A * 0.44, A * 0.17, Math.PI, 0); g.lineTo(A * 0.17, -A * 0.3); g.lineTo(A * 0.11, -A * 0.3); g.lineTo(A * 0.11, -A * 0.44); g.arc(0, -A * 0.44, A * 0.11, 0, Math.PI, true); g.lineTo(-A * 0.11, -A * 0.3); g.lineTo(-A * 0.17, -A * 0.3); g.closePath(); });
      g.fillStyle = "#e5e7eb"; g.fillRect(-A * 0.17, -A * 0.33, A * 0.06, A * 0.04); g.fillRect(A * 0.11, -A * 0.33, A * 0.06, A * 0.04);
      const eye = clamp((lt - join(2) - 0.3) / 0.25);
      if (eye > 0) { g.fillStyle = `rgba(56,189,248,${eye})`; g.shadowColor = "#38bdf8"; g.shadowBlur = A * 0.2; g.fillRect(-A * 0.07, -A * 0.37, A * 0.14, A * 0.03); g.shadowBlur = 0; }
      g.restore();
      // 振り抜いた斬撃（相手側＝前へ飛ぶ金の三日月）
      const su = (lt - SL) / 0.7;
      if (su > 0 && su < 1) {
        g.save(); g.translate(0, -A * 0.3 - su * A * 2.4);
        g.strokeStyle = `rgba(253,224,71,${1 - su})`; g.lineWidth = A * 0.09 * (1 - su * 0.5); g.shadowColor = "#facc15"; g.shadowBlur = A * 0.4;
        g.beginPath(); g.arc(0, A * 0.4, A * (0.7 + su * 0.5), -Math.PI * 0.85, -Math.PI * 0.15); g.stroke();
        g.strokeStyle = `rgba(255,255,255,${1 - su})`; g.lineWidth = A * 0.03; g.stroke();
        g.restore();
      }
    }
    g.restore();
  },
  // 融合: 橙と青の光の玉（n 組）が渦を巻きながら真ん中へ吸い込まれ、紫に混ざって膨らみ、at（p.burst 秒）で白く弾ける
  fuse(g, f, lt, p, [x, y], c) {
    const S = f.S, a = fadeA(lt, p.d, 0.1, 0.4), B = p.burst ?? 1.2, n = p.n || 3, R0 = S * (p.r || 1.6);
    g.save(); g.translate(x, y);
    const k = clamp(lt / B);
    if (lt < B) {
      for (let i = 0; i < n * 2; i++) {
        const cc = i % 2 ? "blue" : "orange", ang = i / (n * 2) * 6.283 + k * k * 9, r = R0 * (1 - easeIn(k)) + S * 0.05;
        const px = Math.cos(ang) * r, py = Math.sin(ang) * r * 0.8;
        for (let j = 1; j <= 5; j++) { const aj = ang - j * 0.12, rj = r + j * S * 0.03; glow(g, Math.cos(aj) * rj, Math.sin(aj) * rj * 0.8, S * 0.12 * (1 - j / 6), cc, a * 0.35 * (1 - j / 6)); }   // 尾
        glow(g, px, py, S * 0.22, cc, a * 0.9); glow(g, px, py, S * 0.08, "white", a);
      }
      glow(g, 0, 0, S * (0.3 + 0.6 * k * k), "purple", a * (0.4 + 0.6 * k));   // 混ざっていく紫の核
      glow(g, 0, 0, S * 0.2 * k, "white", a * k);
    } else {
      const u = clamp((lt - B) / 0.9);
      glow(g, 0, 0, S * (0.9 + 2.2 * u), "violet", a * (1 - u));
      glow(g, 0, 0, S * (0.5 + 1.2 * u), "white", a * (1 - u) * 0.9);
      g.strokeStyle = `rgba(233,213,255,${a * (1 - u)})`; g.lineWidth = S * 0.05 * (1 - u);
      for (let i = 0; i < 16; i++) { const an = i * 0.3927; g.beginPath(); g.moveTo(Math.cos(an) * S * 0.4, Math.sin(an) * S * 0.4); g.lineTo(Math.cos(an) * S * (0.6 + 2.4 * u), Math.sin(an) * S * (0.6 + 2.4 * u)); g.stroke(); }
    }
    g.restore();
  },
  // ウインクと投げキッス（ブラック・マジシャン・ガールの華やかさ。カードの絵の写しではなく、仕草と小物だけ）:
  // 前に大きなまつげのウインクの目ときらめき（0.3〜）、星の杖がくるりと回り（0.6〜）、桃色の唇のキスマークが
  // ハートの尾を引いて相手側へ飛び（kiss 秒〜）、相手の陣地でハートに弾ける
  kiss(g, f, lt, p, [x, y], c) {
    const S = f.S, a = fadeA(lt, p.d, 0.15, 0.5), K = p.kiss ?? 1.5, B = f.bounds;
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    g.lineCap = "round"; g.lineJoin = "round";
    // ウインクの目（左は開いた目にハイライト、右は閉じた弧と長いまつげ）
    const we = clamp((lt - 0.3) / 0.3) * (1 - clamp((lt - K - 0.6) / 0.4));
    if (we > 0 && p.eye) {   // ウインクの目（ユーザーの希望で今は出さない: p.eye が無いと描かない）
      g.save(); g.translate(0, -S * 0.75); g.globalAlpha = a * we; const E = S * 0.45 * (0.8 + 0.2 * we);
      g.fillStyle = "#fff"; g.strokeStyle = "#1e1b4b"; g.lineWidth = E * 0.08;
      g.beginPath(); g.ellipse(-E * 0.75, 0, E * 0.42, E * 0.5, 0, 0, 7); g.fill(); g.stroke();
      g.fillStyle = "#16a34a"; g.beginPath(); g.arc(-E * 0.72, E * 0.06, E * 0.3, 0, 7); g.fill();   // 緑の瞳
      g.fillStyle = "#052e16"; g.beginPath(); g.arc(-E * 0.72, E * 0.06, E * 0.14, 0, 7); g.fill();
      g.fillStyle = "#fff"; g.beginPath(); g.arc(-E * 0.62, -E * 0.08, E * 0.09, 0, 7); g.fill(); g.beginPath(); g.arc(-E * 0.82, E * 0.18, E * 0.04, 0, 7); g.fill();
      for (let i = 0; i < 4; i++) { const an = -2.5 + i * 0.32; g.beginPath(); g.moveTo(-E * 0.75 + Math.cos(an) * E * 0.42, Math.sin(an) * E * 0.5); g.lineTo(-E * 0.75 + Math.cos(an) * E * 0.62, Math.sin(an) * E * 0.7); g.stroke(); }
      const blink = 0.5 + 0.5 * Math.sin(Math.min(1, (lt - 0.3) / 0.25) * Math.PI / 2);
      g.beginPath(); g.arc(E * 0.75, -E * 0.1, E * 0.42, 0.25 * Math.PI, 0.75 * Math.PI); g.stroke();   // 閉じた目（ウインク）
      for (let i = 0; i < 3; i++) { const an = 0.35 * Math.PI + i * 0.15 * Math.PI; g.beginPath(); g.moveTo(E * 0.75 + Math.cos(an) * E * 0.42, -E * 0.1 + Math.sin(an) * E * 0.42); g.lineTo(E * 0.75 + Math.cos(an) * E * 0.62 * blink, -E * 0.1 + Math.sin(an) * E * 0.62 * blink); g.stroke(); }
      g.fillStyle = `rgba(253,224,71,${we})`; g.save(); g.translate(E * 1.35, -E * 0.55); g.rotate(lt * 3); drawShape(g, "star", E * 0.35); g.restore();   // きらっ
      g.restore();
    }
    // 星の杖がくるりと回る
    const wu = clamp((lt - 0.6) / 0.9);
    if (wu > 0 && lt < K + 0.4) {
      g.save(); g.globalAlpha = a; g.translate(S * 0.55, -S * 0.2); g.rotate(-0.6 + wu * Math.PI * 2);
      g.strokeStyle = "#7c3aed"; g.lineWidth = S * 0.035; g.beginPath(); g.moveTo(0, S * 0.35); g.lineTo(0, -S * 0.25); g.stroke();
      g.fillStyle = "#facc15"; g.translate(0, -S * 0.32); drawShape(g, "star", S * 0.13);
      glow(g, 0, 0, S * 0.3, "gold", 0.5);
      g.restore();
      for (let i = 0; i < 10; i++) { const an = -0.6 + (wu - i * 0.03) * Math.PI * 2; if (wu - i * 0.03 < 0) break;   // 杖先の軌跡
        glow(g, S * 0.55 + Math.sin(an) * S * 0.32, -S * 0.2 - Math.cos(an) * S * 0.32, S * 0.08 * (1 - i / 10), "pink", a * 0.6 * (1 - i / 10)); }
    }
    // 投げキッス: 唇が前（相手側）へ飛ぶ
    const ku = (lt - K) / 1.0;
    if (ku > 0 && ku < 1.4) {
      const fly = easeIn(clamp(ku)), dist = Math.abs((f.flip ? B.y1 : B.y0) - f.cy) * 0.9;
      const ly = -S * 0.5 - fly * dist, sc = S * (0.28 + 0.25 * fly) * (ku > 1 ? 1 + (ku - 1) * 2 : 1), la = ku > 1 ? 1 - (ku - 1) / 0.4 : 1;
      for (let i = 1; i <= 6; i++) { const yy = ly + i * S * 0.18; if (yy > -S * 0.4) break; g.save(); g.translate(Math.sin(lt * 8 + i) * S * 0.08, yy); g.globalAlpha = a * la * (1 - i / 7);
        g.fillStyle = i % 2 ? "#f472b6" : "#fb7185"; drawShape(g, "heart", S * 0.1); g.restore(); }   // ハートの尾
      g.save(); g.translate(0, ly); g.rotate(Math.sin(lt * 5) * 0.15); g.globalAlpha = a * la;
      glow(g, 0, 0, sc * 1.4, "pink", 0.5);
      // 唇はやめて（ユーザーの希望）、大きな桃色のハートがくるくる揺れながら飛ぶ（中に白いつや）
      const pul = 1 + 0.12 * Math.sin(lt * 14);
      g.scale(pul, pul);
      g.fillStyle = "#f472b6"; drawShape(g, "heart", sc * 1.5);
      g.fillStyle = "#fb7185"; drawShape(g, "heart", sc * 1.1);
      g.fillStyle = "rgba(255,255,255,.6)"; g.beginPath(); g.ellipse(-sc * 0.35, -sc * 0.25, sc * 0.2, sc * 0.1, -0.6, 0, 7); g.fill();
      g.restore();
    }
    g.restore();
  },
  // マスを光らせる（対象のゾーンが分かるように）: マスの中が脈打つ色・明るい縁・縁を走る光・横切る光の帯（d 秒）
  zone(g, f, lt, p, [x, y]) {
    const w = f.w * 0.94, h = f.h * 0.94, a = fadeA(lt, p.d, 0.15, 0.5), d0 = (p.stagger || 0) * ((x - f.bounds.x0) / (f.bounds.x1 - f.bounds.x0));
    const u = lt - d0; if (u < 0) return;
    const k = Math.min(1, u / 0.25), pulse = 0.5 + 0.5 * Math.sin(u * (p.hz || 7));
    g.save(); g.translate(x, y);
    g.fillStyle = `rgba(${col(p.c)},${a * k * (0.18 + 0.17 * pulse)})`; g.fillRect(-w / 2, -h / 2, w, h);
    g.shadowColor = `rgb(${col(p.c)})`; g.shadowBlur = f.S * 0.12;
    g.strokeStyle = `rgba(${col(p.c2 || p.c)},${a * k * (0.6 + 0.4 * pulse)})`; g.lineWidth = Math.max(2, f.S * 0.035);
    g.strokeRect(-w / 2 * (1.25 - 0.25 * k), -h / 2 * (1.25 - 0.25 * k), w * (1.25 - 0.25 * k), h * (1.25 - 0.25 * k));
    // 縁を走る光（2 つ）
    const per = 2 * (w + h);
    for (const o of [0, 0.5]) {
      let q = ((u * 0.9 + o) % 1) * per, px, py;
      if (q < w) [px, py] = [-w / 2 + q, -h / 2]; else if ((q -= w) < h) [px, py] = [w / 2, -h / 2 + q];
      else if ((q -= h) < w) [px, py] = [w / 2 - q, h / 2]; else [px, py] = [-w / 2, h / 2 - (q - w)];
      glow(g, px, py, f.S * 0.12, p.c2 || "white", a * 0.9);
    }
    // 横切る光の帯
    const sx = -w / 2 + ((u * 1.2) % 1) * w * 1.4 - w * 0.2;
    g.beginPath(); g.rect(-w / 2, -h / 2, w, h); g.clip();
    const gr = g.createLinearGradient(sx - w * 0.2, 0, sx + w * 0.2, 0);
    gr.addColorStop(0, `rgba(${col(p.c2 || "white")},0)`); gr.addColorStop(0.5, `rgba(${col(p.c2 || "white")},${0.35 * a})`); gr.addColorStop(1, `rgba(${col(p.c2 || "white")},0)`);
    g.fillStyle = gr; g.fillRect(-w / 2, -h / 2, w, h);
    g.restore();
  },
  // 置き場所から盤面の真ん中（to）へ吸い込まれる光の線（ブラックホール）
  pull(g, f, lt, p, [x, y]) {
    const [tx, ty] = cfxAnchors(f, p.to || "board")[0], a = fadeA(lt, p.d, 0.2, 0.4), n = p.n || 4;
    const dx = tx - x, dy = ty - y, L = Math.hypot(dx, dy) || 1, nx = -dy / L, ny = dx / L;
    g.save(); g.lineCap = "round";
    for (let i = 0; i < n; i++) {
      const ph = ((lt * (p.speed || 1.3) + i / n) % 1), s0 = ph, s1 = Math.min(1, ph + 0.18), bend = Math.sin(i * 2.3) * f.S * 0.25;
      const P = s => [x + dx * s + nx * bend * Math.sin(s * Math.PI), y + dy * s + ny * bend * Math.sin(s * Math.PI)];
      const [ax, ay] = P(s0), [bx, by] = P(s1);
      g.strokeStyle = `rgba(${col(i % 2 ? p.c2 || p.c : p.c)},${a * (0.4 + 0.6 * ph)})`; g.lineWidth = Math.max(1.5, f.S * 0.03 * (1 - ph * 0.6));
      g.beginPath(); g.moveTo(ax, ay); g.lineTo(bx, by); g.stroke();
    }
    g.restore();
  },
  // 2 点を入れ替える矢印（at = src と最初の対象）
  swap(g, f, lt, p) {
    const S = f.S, [tx, ty] = cfxAnchors(f, "tgt1")[0], a = fadeA(lt, p.d, 0.1, 0.4), k = (lt * 1.2) % 1;
    for (const [x0, y0, x1, y1, cc] of [[f.cx, f.cy, tx, ty, p.c || "pink"], [tx, ty, f.cx, f.cy, p.c2 || "violet"]]) {
      const mx = (x0 + x1) / 2 + (y1 - y0) * 0.25, my = (y0 + y1) / 2 - (x1 - x0) * 0.25;
      g.strokeStyle = `rgba(${col(cc)},${a * 0.6})`; g.lineWidth = S * 0.04; g.setLineDash([S * 0.1, S * 0.08]); g.lineDashOffset = -lt * S;
      g.beginPath(); g.moveTo(x0, y0); g.quadraticCurveTo(mx, my, x1, y1); g.stroke(); g.setLineDash([]);
      const bx = (1 - k) ** 2 * x0 + 2 * (1 - k) * k * mx + k * k * x1, by = (1 - k) ** 2 * y0 + 2 * (1 - k) * k * my + k * k * y1;
      glow(g, bx, by, S * 0.3, cc, a);
      if (p.shape) { g.save(); g.translate(bx, by); g.fillStyle = `rgba(${col(cc)},${a})`; drawShape(g, p.shape, S * 0.15); g.restore(); }
    }
  },
  // 絵（icon）: pop（ぽんと出る）/ float（ふわっと昇る）/ drop（上から落ちる）/ spin / wobble。size はマス比
  icon(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.12, 0.45), s = S * (p.size || 0.5), m = p.motion || "pop";
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI); g.translate(S * (p.dx || 0), -S * (p.fwd || 0));
    let sc = 1, oy = 0, rot = 0;
    if (m === "pop") sc = lt < 0.25 ? easeOut(lt / 0.25) * 1.15 : 1 + 0.15 * Math.exp(-(lt - 0.25) * 8) * Math.cos((lt - 0.25) * 20);
    else if (m === "float") { sc = easeOut(lt / 0.3); oy = -lt * S * 0.4; }
    else if (m === "drop") { const k = easeIn(Math.min(1, lt / 0.35)); oy = -S * 2 * (1 - k); }
    else if (m === "spin") { sc = easeOut(lt / 0.3); rot = lt * (p.spin || 6); }
    else if (m === "wobble") { sc = easeOut(lt / 0.25); rot = Math.sin(lt * 14) * 0.25 * Math.exp(-lt * 1.2); }
    g.translate(0, oy); g.rotate(rot); g.scale(sc, sc); g.globalAlpha = a;
    if (p.halo !== false) { g.save(); g.globalCompositeOperation = "lighter"; glow(g, 0, 0, s * 1.25, p.h || p.c, 0.3); g.restore(); }
    if (SHAPES[p.name]) { g.fillStyle = `rgba(${col(p.c)},1)`; drawShape(g, p.name, s); } else iconPath(g, p.name, s, p.c, p.t ?? lt);
    g.restore();
  },
  // カードが飛ぶ（デッキ → 手札、手札 → 墓地 など。from / to は置き場所の名前、n 枚）
  cards(g, f, lt, p) {
    const S = f.S, n = p.n || 2, [sx, sy] = cfxAnchors(f, p.from || "tgt1")[0], [ex, ey] = cfxAnchors(f, p.to || "ownband")[0];
    for (let i = 0; i < n; i++) {
      const u = clamp((lt - i * 0.18) / 0.7); if (u <= 0 || u >= 1) continue; const k = easeOut(u);
      const bx = sx + (ex - sx) * k + (i - (n - 1) / 2) * S * 0.4 * k, by = sy + (ey - sy) * k - S * 0.6 * Math.sin(k * Math.PI);
      glow(g, bx, by, S * 0.45, p.c || "gold", 0.6 * (1 - u)); g.save(); g.translate(bx, by); g.rotate(k * 6); g.fillStyle = `rgba(${col(p.c2 || "white")},${1 - u * 0.5})`; shCard(g, S * 0.5); g.restore();
    }
  },
  // 光の柱（上へ）
  pillar(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.1, 0.5), w = S * (p.w || 0.6) * (0.9 + 0.1 * Math.sin(lt * 20)), H = S * 4;
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    const gr = g.createLinearGradient(-w, 0, w, 0); gr.addColorStop(0, `rgba(${col(p.c)},0)`); gr.addColorStop(0.5, `rgba(${col(p.c)},${0.8 * a})`); gr.addColorStop(1, `rgba(${col(p.c)},0)`);
    g.fillStyle = gr; g.fillRect(-w, -H * easeOut(lt / 0.3), w * 2, H * easeOut(lt / 0.3) + S * 0.3); glow(g, 0, 0, S * 0.8, p.c2 || "white", a * 0.7);
    g.restore();
  },
  // 上向きの矢印（攻撃力アップ・巨大化）
  arrows(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.1, 0.4), dir = p.down ? 1 : -1;
    g.save(); g.translate(x, y); if (f.flip) g.rotate(Math.PI);
    for (let i = 0; i < 3; i++) { const u = ((lt * 1.5 + i / 3) % 1), yy = dir * (-S * 0.4 + S * 1.0 * u) * -1; g.fillStyle = `rgba(${col(p.c || "gold")},${a * (1 - u)})`; g.save(); g.translate((i - 1) * S * 0.35, yy); if (p.down) g.rotate(Math.PI); g.beginPath(); g.moveTo(0, -S * 0.2); g.lineTo(S * 0.15, 0); g.lineTo(S * 0.06, 0); g.lineTo(S * 0.06, S * 0.15); g.lineTo(-S * 0.06, S * 0.15); g.lineTo(-S * 0.06, 0); g.lineTo(-S * 0.15, 0); g.closePath(); g.fill(); g.restore(); }
    g.restore();
  },
  // カードの縁を光らせる（対象が「選ばれた」印）
  frame(g, f, lt, p, [x, y]) {
    const a = fadeA(lt, p.d, 0.08, 0.4) * (0.7 + 0.3 * Math.sin(lt * (p.hz || 10)));
    g.save(); g.translate(x, y); g.strokeStyle = `rgba(${col(p.c)},${a})`; g.lineWidth = f.S * 0.05; g.shadowColor = `rgba(${col(p.c)},1)`; g.shadowBlur = f.S * 0.2;
    g.strokeRect(-f.w * 0.48, -f.h * 0.48, f.w * 0.96, f.h * 0.96); g.restore();
  },
  // 照準（対象を狙う）
  target(g, f, lt, p, [x, y]) {
    const S = f.S, a = fadeA(lt, p.d, 0.05, 0.3), r = S * (0.9 - 0.4 * easeOut(lt / 0.4));
    g.save(); g.translate(x, y); g.rotate(lt * 1.5); g.strokeStyle = `rgba(${col(p.c || "red")},${a})`; g.lineWidth = Math.max(2, S * 0.02);
    g.beginPath(); g.arc(0, 0, r, 0, 7); g.stroke(); for (let i = 0; i < 4; i++) { g.rotate(Math.PI / 2); g.beginPath(); g.moveTo(r * 0.6, 0); g.lineTo(r * 1.25, 0); g.stroke(); }
    g.restore();
  },
};

// ---- 描く ------------------------------------------------------------------------------------
function cfxStart(ev, L) {
  const spec = CFX.table[ev.fx];
  if (!spec || ev.cell === null || ev.cell === undefined || ev.cell >= L.cols * L.rows) return null;
  const pos = k => { const r = Math.floor(k / L.cols), c = k % L.cols; return [L.x0 + (c + 0.5) * L.cw, L.y0 + (r + 0.5) * L.ch]; };
  const r = Math.floor(ev.cell / L.cols), [cx, cy] = pos(ev.cell);
  return { cfx: ev.fx, spec, dur: spec.dur || 3, t0: performance.now(), cx, cy, S: Math.max(L.cw, L.ch), w: L.cw, h: L.ch,
           flip: r < L.rows / 2, bounds: { x0: L.x0, x1: L.x0 + L.cols * L.cw, y0: L.y0, y1: L.y0 + L.rows * L.ch },
           tg: (ev.targets || []).filter(k => k >= 0 && k < L.cols * L.rows).map(pos), ownTgt: /^own/.test(spec.tgt || ""), cache: {},
           label: ev.label || "", zones: cfxZones(L, pos) };
}
function cfxZones(L, pos) {
  const z = {};
  if (typeof zoneAt !== "function") return z;
  for (let r = 0; r < L.rows; r++) for (let c = 0; c < L.cols; c++) (z[zoneAt(r, c, L.rows, L.cols)] ||= []).push(pos(r * L.cols + c));
  return z;
}
// 暗い色は「足す」と見えないので普通に重ねる
function isDark(c) { if (typeof c !== "string") return false; const v = col(c).split(",").map(Number); return v.length >= 3 && v[0] + v[1] + v[2] < 200; }
function cfxDraw(g, f, t) {
  if (!f.spec.fx) return 0;
  const B = f.bounds;
  g.save(); g.beginPath(); g.rect(B.x0, B.y0, B.x1 - B.x0, B.y1 - B.y0); g.clip();
  f.shake = 0;
  f.spec.fx.forEach(([t0, name, p0], i) => {
    const p = { d: 1.0, ...(p0 || {}) }, lt = t - t0, own = CFX.parts[f.cfx]?.[name], fn = own || LAYERS[name];
    if (!fn || lt < 0 || lt > p.d) return;
    const c = f.cache[i] || (f.cache[i] = {});
    g.save(); g.globalCompositeOperation = p.blend || (own || ["dim", "flash", "hole", "crack", "icon", "label", "dragon", "dicer", "zombie", "robber", "magna", "kiss"].includes(name) || p.dark || isDark(p.c) ? "source-over" : "lighter");
    try { for (const a of cfxAnchors(f, p.at || "src")) fn(g, f, lt, p, a, c); }
    catch (e) { if (!c.err) { c.err = 1; console.error("cfx", f.cfx, name, e); fetch("/api/action", { method: "POST", body: JSON.stringify({ action: "stage_log", text: `cfx ${f.cfx} ${name}: ${e}` }) }); } }
    g.restore();
  });
  g.restore();
  return f.shake;
}
