"""OS ごとの処理（osdep.py）が、この PC で動くか調べる。カメラ・プロジェクターは要らない。

  python scripts/check_os.py
"""
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import numpy as np  # noqa: E402

from card_fx import carddb, cardfx, osdep, web  # noqa: E402


def main() -> int:
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, "reconfigure"):
            st.reconfigure(errors="replace")
    ng = 0

    def check(name, ok, note=""):
        nonlocal ng
        ng += not ok
        print(f"{'OK' if ok else 'NG'}  {name} {note}", flush=True)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp) / "日本語 の フォルダ"
        tmp.mkdir()
        im = np.arange(300, dtype=np.uint8).reshape(10, 10, 3)
        p = tmp / "青眼の白龍.png"
        back = osdep.imread(p) if osdep.imwrite(p, im) else None
        check("日本語の名前の画像を読み書きできる", back is not None and bool((back == im).all()))
        check("無い画像は None", osdep.imread(tmp / "nai.png") is None)
        check("カードのデータを読める", (carddb.get("青眼の白龍") or {}).get("atk") == 3000)
        check("演出を読める", cardfx.special_of("青眼の白龍") == "white_dragon", f"{len(cardfx.table())} 個")
        sc = osdep.screens()
        check("画面の位置が分かる", bool(sc) and sc[0]["w"] > 0, str([(s["name"], s["x"], s["top"], s["w"], s["h"]) for s in sc]))
        srv = web._Server(("127.0.0.1", 0), web.BaseHTTPRequestHandler)
        try:
            web._Server(("127.0.0.1", srv.server_port), web.BaseHTTPRequestHandler).server_close()
            twice = True
        except OSError:
            twice = False
        srv.server_close()
        check("二重に起動したら気づける", not twice)
        exe = osdep.find_browser()
        prof = tmp / "ブラウザ"
        osdep.open_app_window(prof, "about:blank", 0, 0, 320, 240)
        time.sleep(4)
        closed = osdep.close_app_window(prof)
        time.sleep(1)
        check("専用の窓だけを開いて閉じられる", closed and not osdep.close_app_window(prof), exe.name)
        wav = tmp / "声.wav"
        try:
            said = osdep.say_to_wav("召喚！", "Kyoko", wav) and wav.stat().st_size > 1000
        except Exception as e:
            said, wav = False, e
        print(f"{'OK' if said else '--'}  読み上げ{'' if said else '（日本語の声が無い PC では、読み上げだけが出ません）'}", flush=True)
    print("直す所があります" if ng else "問題ありません")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
