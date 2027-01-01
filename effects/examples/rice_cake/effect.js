// "mochi" という部品を作る。effect.json の "fx" に ["mochi"] と書くと、ここが毎コマ呼ばれる。
// 原点はカードの真ん中、上は相手の側。大きさは o.S（マスの大きさ）を基準にすると、どの盤面でも同じ見た目になる
part("mochi", (g, o) => {
  const puff = Math.min(1, o.t / 1.5);                         // 1.5 秒かけてふくらむ
  const burst = Math.max(0, (o.t - 1.6) / 0.5);                // 1.6 秒ではじける
  const r = o.S * (o.p.size || 0.4) * (0.6 + 0.4 * puff + 0.5 * burst);
  const wobble = 1 + 0.06 * Math.sin(o.t * 14) * (1 - puff * 0.5);
  g.globalAlpha = Math.max(0, 1 - burst);
  g.scale(wobble, 1 / wobble);
  g.fillStyle = "rgb(255,252,240)";
  g.strokeStyle = "rgb(190,140,80)";
  g.lineWidth = o.S * 0.02;
  g.beginPath(); g.ellipse(0, 0, r, r * 0.8, 0, 0, Math.PI * 2); g.fill(); g.stroke();
  g.fillStyle = `rgba(${o.color("orange")},${0.5 * puff})`;     // 焼き目
  g.beginPath(); g.ellipse(0, -r * 0.3, r * 0.5, r * 0.22, 0, 0, Math.PI * 2); g.fill();
});
