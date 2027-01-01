"""演出を全部、本物のブラウザで描いてみて、エラーや重すぎるものが無いか調べる（画面は開かない）。

  python scripts/draw_effects.py            # 全部
  python scripts/draw_effects.py my_effect  # 1 つだけ
  python scripts/draw_effects.py --shots out my_effect   # 途中の絵を 6 枚並べた画像も out/ に残す
"""
import argparse
import json
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from card_fx import cardfx, osdep  # noqa: E402

PAGE = """<!doctype html><meta charset="utf-8"><canvas id="c" width="1280" height="720"></canvas>
<script>
const errs = [];
console.error = (...a) => errs.push(a.map(String).join(" "));
window.onerror = (m, s, l) => { errs.push(`${s}:${l} ${m}`); };
function zoneAt(r, c, R, C) { return c === 0 || c === C - 1 ? "extra" : r === 0 || r === R - 1 ? "st" : "monster"; }
</script><script src="/fx/cardfx.js"></script>
<script>
const only = ONLY, shots = SHOTS, done = o => fetch("/done", { method: "POST", body: JSON.stringify(o) });
(async () => {
  while (CFX.loading) await CFX.loading;
  const g = document.getElementById("c").getContext("2d", { willReadFrequently: true }), L = { x0: 90, y0: 60, cw: 157, ch: 150, cols: 7, rows: 4 };
  const bad = {}, blank = [], slow = []; let n = 0;
  for (const fx of Object.keys(CFX.table)) {
    if (only.length && !only.includes(fx)) continue;
    n++; errs.length = 0; let seen = CFX.table[fx].bespoke, worst = 0;
    for (const cell of [17, 3]) {   // 下の人・上の人
      const f = cfxStart({ fx, cell, targets: [9, 10, 18], label: "+500" }, L);
      for (let t = 0.02; t < f.dur; t += f.dur / 16) {
        g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.fillStyle = "#b9a58c"; g.fillRect(0, 0, 1280, 720);
        const t0 = performance.now(); cfxDraw(g, f, t); const px = g.getImageData(0, 0, seen ? 1 : 1280, seen ? 1 : 720).data; worst = Math.max(worst, performance.now() - t0);
        if (!seen) for (let i = 0; i < px.length; i += 64) if (Math.abs(px[i] - 185) + Math.abs(px[i + 1] - 165) + Math.abs(px[i + 2] - 140) > 24) { seen = true; break; }
      }
    }
    if (errs.length) bad[fx] = [...new Set(errs)];
    if (!seen) blank.push(fx);
    if (shots) {   // 手前の人が出した時の、途中の 6 コマ
      const s = document.createElement("canvas"), h = s.getContext("2d"), f = cfxStart({ fx, cell: 17, targets: [9, 10, 18], label: "+500" }, L); s.width = 1440; s.height = 540;
      for (let i = 0; i < 6; i++) {
        g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.fillStyle = "#b9a58c"; g.fillRect(0, 0, 1280, 720); g.strokeStyle = "#8d7a63"; g.lineWidth = 2;
        for (let k = 0; k < 28; k++) g.strokeRect(L.x0 + k % 7 * L.cw, L.y0 + Math.floor(k / 7) * L.ch, L.cw, L.ch);
        cfxDraw(g, f, f.dur * (i + 0.5) / 6); h.drawImage(g.canvas, i % 3 * 480, Math.floor(i / 3) * 270, 480, 270);
      }
      await fetch("/shot/" + fx, { method: "POST", body: await new Promise(r => s.toBlob(r, "image/png")) });
    }
    if (worst > 120) slow.push(`${fx} ${Math.round(worst)}ms`);
  }
  done({ n, bad, blank, slow });
})().catch(e => done({ n: 0, bad: { page: [String(e)] }, blank: [], slow: [] }));
</script>"""


def main() -> int:
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, "reconfigure"):
            st.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("effects", nargs="*")
    ap.add_argument("--shots", type=Path)
    a = ap.parse_args()
    if a.shots:
        a.shots.mkdir(parents=True, exist_ok=True)
    result: dict = {}
    got = threading.Event()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def out(self, body, ctype="text/javascript"):
            b = body.encode()
            self.send_response(200 if b else 404)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/":
                self.out(PAGE.replace("ONLY", json.dumps(a.effects)).replace("SHOTS", json.dumps(bool(a.shots))), "text/html")
            elif p == "/fx/table":
                self.out(json.dumps({"rev": cardfx.rev(), "cards": cardfx.table()}), "application/json")
            elif p == "/fx/cardfx.js":
                self.out((cardfx.ROOT / "src/card_fx/static/cardfx.js").read_text(encoding="utf-8"))
            else:
                self.out(cardfx.script(p.removeprefix("/fx/effect/").removesuffix(".js")) or "")

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.out("ok")
            name = self.path.removeprefix("/shot/")
            if a.shots and name in cardfx.table():
                (a.shots / f"{name}.png").write_bytes(body)
            if self.path == "/done":
                result.update(json.loads(body))
                got.set()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        br = subprocess.Popen([str(osdep.find_browser()), "--headless=new", "--no-first-run", "--disable-gpu", "--mute-audio",
                               f"--user-data-dir={tmp}", f"http://127.0.0.1:{srv.server_port}/"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ok = got.wait(180)
        br.terminate()
        br.wait(20)
    if not ok:
        print("ブラウザから結果が返ってきませんでした")
        return 1
    for fx, es in result["bad"].items():
        print(f"✗ {fx}: {' / '.join(es)[:300]}")
    for fx in result["blank"]:
        print(f"✗ {fx}: 何も描かれていません")
    for s in result["slow"]:
        print(f"注意: 重い演出 {s}")
    print(f"{result['n']} 個を描きました。" + ("直す所があります" if result["bad"] or result["blank"] else "エラーはありません"))
    return 1 if result["bad"] or result["blank"] or not result["n"] else 0


if __name__ == "__main__":
    sys.exit(main())
