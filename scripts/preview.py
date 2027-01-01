"""エフェクト図鑑: 机・カメラ・プロジェクターなしで、演出をブラウザで見る。

  python scripts/preview.py                # 手元で開く。effects/ を書き直すと、すぐ再生し直す
  python scripts/preview.py --build site   # そのまま公開できるファイルを site/ に書き出す
"""
import argparse
import io
import json
import shutil
import sys
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from card_fx import audio, carddb, cardfx  # noqa: E402

BUILT_IN = {"dragon": audio.make_dragon_sound, "magical": audio.make_magical_sound}   # 名前で指している音
FX_JS = ROOT / "src/card_fx/static/cardfx.js"


def info() -> dict:
    """一覧に出す名前など。"""
    out = {}
    for fx, d in cardfx.table().items():
        db = next((c for n in d["names"] if (c := carddb.get(n))), None) or {}
        folder = cardfx._folders[fx]
        out[fx] = {"group": "cards" if folder.parent.parent.name == "assets" else folder.parent.name, "ja": db.get("name") or (d["names"] or [""])[0],
                   "en": db.get("en", ""), "ruby": db.get("ruby", ""), "kind": db.get("kind", ""),
                   "src": (folder / "effect.json").read_text(encoding="utf-8")}
    return out


def sound(fx: str) -> bytes:
    d = cardfx.table()[fx]
    snd = d.get("snd")
    x = BUILT_IN[snd]() if isinstance(snd, str) else cardfx.make_sound(fx, d)
    buf = io.BytesIO()
    with sf.SoundFile(buf, "w", 48000, 2, format="OGG", subtype="VORBIS") as f:
        for i in range(0, len(x), 4096):   # 長い配列を一度に渡すと、ogg の書き出しが落ちることがある
            f.write(np.clip(x[i:i + 4096], -1, 1))
    return buf.getvalue()


def get(path: str) -> tuple[bytes, str] | None:
    if path in ("", "index.html"):
        return (ROOT / "web/index.html").read_bytes(), "text/html; charset=utf-8"
    if path == "fx/cardfx.js":
        return FX_JS.read_bytes(), "text/javascript; charset=utf-8"
    if path == "fx/table":
        return json.dumps({"rev": cardfx.rev(), "cards": cardfx.table()}, ensure_ascii=False).encode(), "application/json"
    if path == "fx/info":
        return json.dumps(info(), ensure_ascii=False).encode(), "application/json"
    if path == "fx/rev":
        return str(cardfx.rev()).encode(), "text/plain"
    name = path.rpartition("/")[2].rpartition(".")[0]
    if name in cardfx.table():
        if path == f"fx/effect/{name}.js" and (js := cardfx.script(name)):
            return js.encode(), "text/javascript; charset=utf-8"
        if path == f"fx/sound/{name}.ogg":
            return sound(name), "audio/ogg"
    return None


def build(out: Path) -> None:
    if out.exists() and not (out / ".effects-site").exists() and any(out.iterdir()):
        raise SystemExit(f"{out} には、ほかのファイルが入っています。空の場所を指定してください")
    shutil.rmtree(out, ignore_errors=True)
    cardfx.DIRS = [d for d in cardfx.DIRS if "assets" not in d.parts]   # 自分だけの演出は公開しない
    t = cardfx.table()
    paths = ["index.html", "fx/cardfx.js", "fx/table", "fx/info"] + [f"fx/effect/{k}.js" for k in t if t[k].get("js")] + [f"fx/sound/{k}.ogg" for k in t]
    with ThreadPoolExecutor(4) as ex:
        for p, r in zip(paths, ex.map(get, paths)):
            f = out / p
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(r[0])
    (out / ".effects-site").touch()
    (out / ".nojekyll").touch()
    print(f"{len(t)} 個を {out} に書き出しました（{sum(f.stat().st_size for f in out.rglob('*') if f.is_file()) / 1e6:.1f} MB）")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        try:
            r = get(self.path.split("?")[0].lstrip("/"))
        except Exception as e:
            print(f"{self.path}: {e}")
            r = None
        body, ctype = r or (b"", "text/plain")
        self.send_response(200 if r else 404)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, "reconfigure"):
            st.reconfigure(errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("--build", type=Path)
    p.add_argument("--port", type=int, default=8770)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    if a.build:
        return build(a.build)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"エフェクト図鑑: {url}   終了は Ctrl+C")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
