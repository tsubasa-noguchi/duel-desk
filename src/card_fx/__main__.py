"""card-fx を起動し、操作パネルをブラウザで開く。

  python -m card_fx                 # 操作パネル http://127.0.0.1:8765/ が開く
  python -m card_fx --no-browser    # ブラウザは開かない
  （リポジトリ直下の card-fx.command、Windows は card-fx.bat をダブルクリックでも起動できる）

カメラ・机の範囲・ゾーン・しきい値は操作パネルで設定し、config.json に保存される。
終了はこのターミナルで Ctrl+C（またはターミナルのウィンドウを閉じる）。
操作パネルの「アプリを再起動」は、このプロセスを同じ引数で起動し直す（コードの変更を読み込む）。
"""

from __future__ import annotations

import argparse
import errno
import os
import sys
import time
import webbrowser
from pathlib import Path

from . import osdep
from .engine import Engine
from .web import serve

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    p = argparse.ArgumentParser(description="card-fx: 置かれたカードで BGM と映像を流す")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="起動時にブラウザを開かない")
    p.add_argument("--no-stage", action="store_true", help="起動時にプロジェクターへステージを開かない")
    args = p.parse_args()

    for st in (sys.stdout, sys.stderr):   # Windows で、表示できない文字があっても止まらないように
        if hasattr(st, "reconfigure"):
            st.reconfigure(errors="replace")
    engine = Engine(ROOT)
    try:
        servers = serve(engine, args.port)
    except OSError as e:
        engine.stop()
        if e.errno == errno.EADDRINUSE:
            url = f"http://127.0.0.1:{args.port}/"
            print(f"card-fx はすでに起動しているようです。ブラウザで {url} を開きます")
            webbrowser.open(url)
            return
        raise
    engine.start()
    url = f"http://127.0.0.1:{args.port}/"
    print(f"card-fx 起動: 操作パネル {url}   ステージ {url}stage")
    print("終了は Ctrl+C")
    if not args.no_browser:
        # 前回から開いたままの操作パネルは数秒でつなぎ直してくる。その時はタブを増やさない
        # （タブが増えると Chrome の同時接続数の上限に近づく）
        time.sleep(3.5)
        if engine.clients("panel") == 0:
            webbrowser.open(url)
        else:
            print("開いたままの操作パネルにつなぎ直しました（新しいタブは開きません）")
    if not args.no_stage:
        # プロジェクターがつながっていれば、ステージも自動で開く（無ければ後でプレイ画面から開く）
        try:
            print(f"ステージを「{engine.open_stage_window(args.port)}」に開きました")
        except Exception as e:
            print(f"ステージは開きませんでした: {e}")
    restart = False
    try:
        # 操作パネルから再起動・終了を頼まれるまで待つ（Ctrl+C でも終了）
        while not engine.restart_requested.wait(1.0):
            if engine.quit_requested.is_set():
                break
        else:
            restart = True
    except KeyboardInterrupt:
        pass
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()    # ポートを空けてから起動し直す
        if not restart:   # 終わる時はプロジェクターのステージとピンチの曲の Chrome も閉じる
            try:
                engine.close_stage_window()
                engine.pinch_stop()
            except Exception:
                pass
        engine.stop()
    if restart:
        print("\n再起動します…\n")
        os.environ["CARD_FX_LP"] = ",".join(str(v) for v in engine.lp)   # ライフは引き継ぐ
        argv = [a for a in sys.argv[1:] if a not in ("--no-browser", "--no-stage")] + ["--no-browser", "--no-stage"]   # 開いている画面がつなぎ直すので
        osdep.restart(argv)
    print("終了しました")


if __name__ == "__main__":
    main()
