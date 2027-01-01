"""Web 画面（操作パネルとステージ）。標準ライブラリの http.server だけで動かす。

  /            プレイ画面（ライフ・盤面・出来事・サイコロ。調整はしない）
  /admin       調整画面（盤面の判定・認識の履歴・カメラと校正・演出と音・設定・カードの登録。タブは URL の # に）
  /cells       → /admin#board
  /stage       ステージ画面（演出映像を流す。全画面にしてモニター/プロジェクターへ）
  /stream.mjpg カメラ映像（プレビュー用に縮小した MJPEG）      ※メディア用ポート（本体 +1）で配信
  /media/...   演出映像                                       ※メディア用ポート
  /events      イベント通知（Server-Sent Events）
  /api/...     状態取得・操作

127.0.0.1 でだけ待ち受ける（同じ PC のブラウザからだけ開ける）。
カメラ映像・動画をポートを分けて配信するのは、Chrome が「同じホスト:ポートへの同時接続は6本まで」だから。
操作パネルとステージを何枚か開くと、映像や通知のような開きっぱなしの接続だけで6本埋まり、
ボタン操作（API）が順番待ちで止まってしまう。
"""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import random
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import cv2
import numpy as np

from . import cardfx, inbox, osdep
from .engine import Engine

STATIC = Path(__file__).resolve().parent / "static"
PREVIEW_WIDTH = 1280
PREVIEW_HEIGHT = 720
PREVIEW_FPS = 15
BLACK = np.zeros((180, 320, 3), np.uint8)
# 見るだけの起動（CARD_FX_UI_SAFE=1）: 画面の確かめ用に2つ目を起動する時。POST（演出・保存・登録など）を受け付けない
# （登録の dry_run だけは通す）。config.json・assets は動いている本体と同じものを使うため
SAFE = os.environ.get("CARD_FX_UI_SAFE") == "1"


def make_handler(engine: Engine):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):   # アクセスログは出さない
            pass

        # ---- 応答の小道具 ----
        def _send(self, body: bytes, ctype: str, status: int = 200, headers: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if "Cache-Control" not in (headers or {}):
                self.send_header("Cache-Control", "no-store")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, data, status: int = 200):
            self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

        def _error(self, msg: str, status: int = 400):
            self._json({"error": msg}, status)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            return json.loads(self.rfile.read(n))

        def _file(self, path: Path):
            """Range 対応のファイル送信（video 要素はシークに Range を使う）。"""
            if not path.is_file():
                return self._error("not found", 404)
            size = path.stat().st_size
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].split(",")[0].partition("-")
                if a:
                    start, end = int(a), int(b) if b else size - 1
                else:
                    start = max(0, size - int(b))
                end = min(end, size - 1)
                if start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            if self.command == "HEAD":
                return
            with path.open("rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

        # ---- GET ----
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            url = urlparse(self.path)
            path = unquote(url.path)
            try:
                if path in ("/", "/index.html"):
                    return self._file(STATIC / "index.html")
                if path in ("/stage", "/stage.html"):
                    return self._file(STATIC / "stage.html")
                if path.startswith("/fx/") and path[4:] in ("cardfx.js", "duelfx.js"):   # カード別の演出
                    return self._file(STATIC / path[4:])
                if path == "/fx/table":   # 演出の表（effects/ をまとめたもの）
                    return self._json({"rev": cardfx.rev(), "cards": cardfx.table()})
                if path.startswith("/fx/effect/") and path.endswith(".js"):   # その演出だけの絵（effect.js）
                    js = cardfx.script(path[len("/fx/effect/"):-3])
                    return self._send(js.encode(), "text/javascript; charset=utf-8") if js else self._error("not found", 404)
                if path.startswith("/bg/"):   # 盤面の背景の画像（assets/backgrounds）
                    f = engine.assets / "backgrounds" / Path(path[4:]).name
                    if f.suffix.lower() in engine.BG_EXT and f.exists():
                        return self._file(f)
                    return self._error("not found", 404)
                if path in ("/admin", "/admin.html"):
                    return self._file(STATIC / "admin.html")
                if path == "/cells":   # マスごとの判定は /admin の「盤面」へ移した
                    return self._send(b"", "text/html", 302, {"Location": "/admin#board"})
                if path == "/cells.html":
                    return self._file(STATIC / "cells.html")
                if path == "/api/cells":
                    data = engine.cells()
                    for c in data["cells"]:   # ステージ（プロジェクター）側のマス番号（プレイ画面の盤面の向き）
                        c["stage"] = engine.stage_cell(c["cell"])
                        try:
                            c["stats"] = engine.battle.cell_info(c["cell"])
                        except Exception:
                            c["stats"] = None
                    data["battle"] = engine.battle.state()
                    return self._json(data)
                if path == "/api/ui_flags":
                    return self._json({"safe": SAFE})
                if path == "/api/recog":
                    return self._json(inbox.recog_list(engine))
                if path.startswith("/api/recog/"):   # /api/recog/<番号>.png
                    eid = path[len("/api/recog/"):].removesuffix(".png")
                    png = inbox.get(engine)[1].png(int(eid)) if eid.isdigit() else None
                    if png:
                        return self._send(png, "image/png", headers={"Cache-Control": "max-age=3600"})
                    return self._error("none", 404)
                if path == "/api/inbox":
                    q = parse_qs(url.query)
                    thr = float(q.get("thr", [inbox.CLUSTER_THR])[0])
                    box = inbox.get(engine)[0]
                    return self._json({"groups": box.stacks(thr), "thr": thr, "limit": box.limit})
                if path.startswith("/api/inbox/art/"):   # /api/inbox/art/<id>.png?f=1: 真ん中の絵だけ（f=1 は 180° 回す）
                    png = inbox.art_png(engine, path[len("/api/inbox/art/"):].removesuffix(".png"),
                                        parse_qs(url.query).get("f", ["0"])[0] == "1")
                    return self._send(png, "image/png", headers={"Cache-Control": "max-age=3600"}) if png else self._error("none", 404)
                if path.startswith("/api/inbox/"):   # /api/inbox/<id>.png
                    p = inbox.get(engine)[0].path(path[len("/api/inbox/"):].removesuffix(".png"))
                    return self._file(p) if p else self._error("none", 404)
                if path == "/api/library":
                    return self._json({"groups": inbox.library_view(engine)})
                if path == "/api/state":
                    return self._json(engine.state())
                if path == "/api/cards":
                    return self._json({"cards": engine.cards(), **engine.media_lists()})
                if path == "/api/lp":
                    return self._json(engine.lp_state())
                if path == "/api/history":
                    with engine.lock:
                        return self._json(list(engine.history))
                if path.startswith("/api/cell_shot/"):   # /api/cell_shot/<マス>/<area|card|art>.png
                    parts = path[len("/api/cell_shot/"):].removesuffix(".png").split("/")
                    if len(parts) == 2 and parts[0].isdigit() and parts[1] in ("area", "card", "art"):
                        png = engine.cell_shot_png(int(parts[0]), parts[1])
                        if png:   # URL に撮った回が入るので、同じ URL は同じ画像（0.5 秒ごとの描き直しで取り直さない）
                            return self._send(png, "image/png", headers={"Cache-Control": "max-age=3600"})
                    return self._error("none", 404)
                if path == "/api/last_warp.png":
                    png = engine.last_warp_png()
                    return self._send(png, "image/png") if png else self._error("none", 404)
                if path.startswith("/cards/"):
                    return self._safe_file(engine.assets / "cards", path[len("/cards/"):])
                if path.startswith("/media/videos/"):
                    return self._safe_file(engine.assets / "videos", path[len("/media/videos/"):])
                if path == "/stream.mjpg":
                    return self._stream(parse_qs(url.query).get("crop", [""])[0] == "roi")
                if path == "/events":
                    return self._events(parse_qs(url.query).get("client", [""])[0])
                return self._error("not found", 404)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _safe_file(self, base: Path, name: str):
            p = (base / name).resolve()
            if base.resolve() not in p.parents:
                return self._error("not found", 404)
            return self._file(p)

        def _stream(self, crop_roi: bool):
            """プレビュー映像。crop_roi なら机の範囲だけを元解像度から切り出して送る（小さいカードの確認用）。"""
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            last_seq, last_sent = -1, 0.0
            while True:
                frame, seq = engine.frame, engine.frame_seq
                # 新しいフレームが無くても1秒ごとに送り直す（閉じたタブの接続を早く検知して片付けるため。
                # 片付かないと Chrome の同一サーバー6接続の上限に達し、映像が出なくなる）
                if (frame is None or seq == last_seq) and time.monotonic() - last_sent < 1.0:
                    time.sleep(0.03)
                    continue
                if frame is None:
                    frame = BLACK   # カメラがまだ無いときも送り続ける
                last_seq, last_sent = seq, time.monotonic()
                if crop_roi:
                    fh, fw = frame.shape[:2]
                    x, y, w, h = engine.config["roi"]
                    frame = frame[int(y * fh):int((y + h) * fh), int(x * fw):int((x + w) * fw)]
                    if frame.size == 0:
                        continue
                h, w = frame.shape[:2]
                sc = min(PREVIEW_WIDTH / w, PREVIEW_HEIGHT / h)
                small = cv2.resize(frame, (max(1, int(w * sc)), max(1, int(h * sc))),
                                   interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR)
                ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
                if not ok:
                    continue
                data = buf.tobytes()
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                time.sleep(1 / PREVIEW_FPS)

        def _events(self, client: str = ""):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            q = engine.subscribe(client)
            try:
                self.wfile.write(b": hello\n\n")
                self.wfile.flush()
                while True:
                    try:
                        ev = q.get(timeout=5)
                        self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")   # 切断検知と、接続の維持
                    self.wfile.flush()
            finally:
                engine.unsubscribe(q)

        # ---- POST ----
        def do_POST(self):
            path = urlparse(self.path).path
            try:
                body = self._body()
                if SAFE and not (path == "/api/inbox/register" and body.get("dry_run")):
                    return self._error("見るだけの起動なので、操作はできません（CARD_FX_UI_SAFE）", 403)
                if path == "/api/inbox/register":
                    return self._json(inbox.register(engine, str(body.get("name", "")), list(body.get("ids") or []),
                                                     bool(body.get("dry_run")), body.get("flips")))
                if path == "/api/inbox/discard":
                    return self._json({"removed": inbox.get(engine)[0].remove([str(i) for i in body.get("ids") or []],
                                                                            trash=bool(body.get("trash")))})
                if path == "/api/inbox/restore":
                    return self._json({"restored": inbox.get(engine)[0].restore([str(i) for i in body.get("ids") or []])})
                if path == "/api/cards/rename":
                    return self._json(inbox.rename_card(engine, str(body["name"]), str(body.get("new", ""))))
                if path == "/api/config":
                    return self._json(engine.update_config(body))
                if path == "/api/register":
                    return self._json({"file": engine.register_last(str(body.get("name", "")))})
                if path == "/api/auto_register":
                    with engine.lock:
                        engine.auto_register = str(body.get("name", "")).strip()
                    return self._json({"auto_register": engine.auto_register})
                if path == "/api/cards/delete":
                    engine.delete_card(str(body["name"]), body.get("file"))
                    return self._json({"ok": True})
                if path == "/api/effect":
                    engine.set_effect(str(body["card"]), body.get("sound", "__auto__"),
                                      body.get("video", "__auto__"), float(body.get("gain", 1.0)))
                    return self._json(engine.effect_for(str(body["card"])))
                if path == "/api/action":
                    return self._action(body)
                if path == "/api/grid":
                    act = body.get("action")
                    if act == "calibrate":
                        return self._json(engine.grid_calibrate(body["corners"], int(body["long"]), int(body["short"])))
                    if act == "auto":
                        return self._json(engine.grid_auto(int(body["long"]), int(body["short"])))
                    if act == "project":
                        engine.set_proj_grid(body.get("show"), body.get("long"), body.get("short"),
                                             body.get("square"), body.get("dark"), body.get("extra"), body.get("lp"))
                        return self._json({"ok": True})
                    if act == "empty":
                        engine.grid_reset_empty()
                    elif act == "clear":
                        engine.grid_clear()
                    else:
                        return self._error("unknown grid action")
                    return self._json({"ok": True})
                if path == "/api/roll":
                    return self._json(engine.roll(str(body.get("kind", ""))))
                if path == "/api/lp":
                    act = body.get("action")
                    if act == "change":
                        engine.lp_change(int(body["player"]), int(body["delta"]))
                    elif act == "undo":
                        engine.lp_undo()
                    elif act == "reset":
                        engine.lp_reset()
                    elif act == "names":
                        engine.lp_names(list(body["names"]))
                    else:
                        return self._error("unknown lp action")
                    return self._json(engine.lp_state())
                return self._error("not found", 404)
            except ValueError as e:
                return self._error(str(e))
            except (KeyError, json.JSONDecodeError) as e:
                return self._error(f"bad request: {e}")

        def _action(self, body: dict):
            act = body.get("action")
            if act == "reset_bg":
                engine._rebuild_detector = True
                engine.emit(type="info", text="背景をリセットしました（いまの机を「空の机」として覚えます）")
            elif act == "stop":
                engine.stop_effects()
            elif act == "test":
                eff = engine.play_effect(str(body["card"]))
                if not eff["sound"] and not eff["video"]:
                    return self._error("このカードには音も映像も割り当てられていません")
            elif act == "reload_media":
                failed = engine.reload_media()
                engine.emit(type="info", text="素材を読み込み直しました" + (f"（読めないファイル: {', '.join(failed)}）" if failed else ""))
                engine.emit(type="stage", action="reload")
            elif act == "duel_clear":
                engine._duel_clear()
            elif act == "board_theme":
                return self._json({"theme": engine.set_board_theme(body.get("theme") or None),
                                   "themes": engine.BOARD_THEMES})
            elif act == "touch_layout":
                engine.set_touch_layout(body.get("buttons") or [])
            elif act == "pinch_test":
                if body.get("on"):
                    engine.pinch_start("テスト")
                else:
                    engine.pinch_stop()
            elif act == "stage_msg":
                engine.emit(type="error" if body.get("error") else "info", text=str(body.get("text", ""))[:200])
            elif act == "teach_type":
                return self._json(engine.teach_type(str(body.get("type", ""))))
            elif act == "test_phases":   # モンスターの召喚の順番を試す（kind: card / fusion / ritual、cell はステージのマス）
                d = bool(body.get("defense"))
                kind = str(body.get("kind") or "card")
                sub = {"fusion": "融合召喚", "ritual": "儀式召喚"}.get(kind, "守備表示" if d else "攻撃表示")
                engine._summon_phased(int(body.get("cell", 10)), kind, "defense" if d else "attack",
                                      str(body.get("name") or "テスト"), sub,
                                      {"fusion": "融合", "ritual": "儀式"}.get(kind, "通常"), test=True,
                                      card=str(body.get("name") or ""))
            elif act == "test_special":   # カード別の追加演出を試す（fx、cell はステージのマス、targets もステージのマス）
                fx = str(body.get("fx") or "magical_girl")
                if fx not in cardfx.table():
                    raise ValueError(f"演出がありません: {fx}")
                tg = body.get("targets")
                engine._special_fx(fx, int(body.get("cell", 10)), test=True,
                                   targets=[int(k) for k in tg] if isinstance(tg, list) else None)
            elif act == "stage_log":   # ステージの演出のエラー（調べる用）
                print(f"[stage] {str(body.get('text'))[:300]}", flush=True)
            elif act == "test_summon":
                cell = body.get("cell")
                return self._json(engine.test_summon(body.get("name") or None, None if cell is None else int(cell),
                                                     body.get("ctype") or "monster", body.get("defense")))
            elif act == "test_draw":
                cell = body.get("cell")
                if cell is None:
                    g = engine.grid_det
                    total = g.model.rows * g.model.cols if g else 28
                    cells = [k for k in range(total) if engine.zone_of(k) == "deck"]
                    cell = random.choice(cells) if cells else None
                engine.draw_fx(None if cell is None else int(cell))
                return self._json({"cell": cell})
            elif act == "test_pos":
                # 表示形式の変更の演出のテスト。cell はカメラ側のマス番号、defense は守備表示へ
                engine.pos_fx(int(body.get("cell", 17)), bool(body.get("defense")))
                return self._json({"ok": True})
            elif act == "test_grave":
                # 墓地の演出のテスト。cell はカメラ側のマス番号（省略すると墓地のマスのどちらか）
                cell = body.get("cell")
                if cell is None:
                    g = engine.grid_det
                    total = g.model.rows * g.model.cols if g else 28
                    cells = [k for k in range(total) if engine.zone_of(k) == "gy"]
                    cell = random.choice(cells) if cells else None
                engine.grave_fx(None if cell is None else int(cell))
                return self._json({"cell": cell})
            elif act == "stage_window":
                if body.get("open"):
                    return self._json({"screen": engine.open_stage_window(self.server.server_address[1])})
                if not engine.close_stage_window():
                    return self._error("プロジェクターのステージは開いていません")
                engine.emit(type="info", text="プロジェクターのステージを閉じました")
            elif act == "open_folder":
                if body.get("folder") not in ("sounds", "videos", "cards"):
                    return self._error("bad folder")
                engine.open_folder(body["folder"])
            elif act == "restart_app":
                engine.emit(type="info", text="アプリを再起動しています…（数秒でつなぎ直します）")
                engine.restart_requested.set()
            elif act == "battle":   # バトル: player 0/1、act start/end/back/a<マス>/t<マス>（カメラ側のマス）
                return self._json(engine.battle.press(int(body.get("player", 0)), str(body.get("act", ""))))
            elif act == "battle_ui":   # ステージを開いた時: 今の状態を送り直す
                engine.battle.refresh()
                engine.duel_state_emit()
                engine._tokens_emit()
                engine.emit(type="stage", action="seal", cells=sorted(engine.stage_cell(k) for k in engine.sealed))
            elif act == "duel_start":   # デュエル開始（ライフを戻し、開始の演出・曲・先攻を決めるコイン）
                return self._json(engine.duel_start(int(body.get("player", 0))))
            elif act == "duel_idle":    # 初期画面に戻す
                engine.duel_idle()
            elif act == "test_deck":    # 初期画面でデッキを置いた演出を試す（cell はステージのマス）
                engine._deck_fx(int(body.get("cell", 27)))
            elif act == "quit_app":
                engine.emit(type="info", text="アプリを終了します")
                engine.quit_requested.set()
            elif act == "restart_camera":
                engine._restart_camera = True
            else:
                return self._error("unknown action")
            return self._json({"ok": True})

    return Handler


class _Server(ThreadingHTTPServer):
    allow_reuse_address = not osdep.WIN   # Windows では、使用中のポートにも重ねて開けてしまう（二重起動に気づけない）


def serve(engine: Engine, port: int) -> list[ThreadingHTTPServer]:
    """本体（port）とメディア用（port + 1）の2つを立てる。中身は同じハンドラ。"""
    servers = []
    try:
        for p in (port, port + 1):
            server = _Server(("127.0.0.1", p), make_handler(engine))
            server.daemon_threads = True
            servers.append(server)
    except OSError:
        for s in servers:
            s.server_close()
        raise
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    engine.media_port = port + 1
    return servers
