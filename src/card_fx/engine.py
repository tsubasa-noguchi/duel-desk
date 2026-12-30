"""検知・認識・演出の本体。Web 画面（web.py）から操作する。

別スレッドでカメラを回し続け、
  置かれた → 即「検知音」→ カードを切り出して照合 → そのカードの BGM（Python で鳴らす）＋映像（ステージ画面へ通知）
を行う。設定（カメラ・机の範囲・ゾーン・しきい値）は config.json、演出の割り当ては assets/effects.json に保存する。
座標（机の範囲・ゾーン・切り出した四隅）はすべてカメラ画像全体に対する 0〜1 の割合で持つ。
"""

from __future__ import annotations

import csv
import hashlib
import dataclasses
import json
import os
import queue
import random
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from .card_type import MONSTER, SPELL, TRAP, TYPE_LABELS, classify, color_word, frame_color, frame_color_plain, is_fusion, monster_kind, monster_kind_wb

FIELD = "field"   # フィールドゾーンに表向きで置かれたカード（色に関係なくフィールドカード）

from .audio import SoundBank, _to_stream_format, lp_count_duration, make_lp_sound, make_win_sound
from .camera import Camera
from .detector import DetectorConfig, Placement, PlacementDetector
from .grid import GridDetector, GridModel, _project, auto_corners, calibrate
from .touch import TouchPads
from .battle import Battle
from .recognizer import BACK_MIN, CardLibrary, CardQuad, Match, card_like, find_cards, table_color, table_fraction, warp_card
from .stage import extract_audio, list_videos

BGM = "bgm"
AUTO = "__auto__"   # 演出の割り当て: 同じ名前の音・映像を使う

DEFAULTS = {
    "device": 0, "width": 1920, "height": 1080, "fps": 30,
    "roi": [0.0, 0.0, 1.0, 1.0],
    "zones": [],                  # [{"name": "自分 モンスター", "rect": [x, y, w, h]}]
    "min_area": 0.005, "max_area": 0.3, "min_score": 0.5, "cooldown": 0.8,
    "card_long_px": 0,            # カードの長辺(px)。登録時に自動で覚える。0 = 大きさは見ない
    "lp_start": 8000,
    "player_names": ["プレイヤー1", "プレイヤー2"],
    "grid": None,                 # マス目: {"model": GridModel.to_json(), "H": 正規化画像→画像全体比 0〜1 の射影変換}
    "grid_on": False,             # マス目でカードを検知する
    "grid_size": [7, 4],          # マスの数（長い辺, 短い辺）
    "proj_grid": False,
    "grid_square": True,         # 映すマスを正方形に（守備表示の横向きカードも収まる）。変えたら校正し直す
    "grid_dark": True,
    "grid_extra": True,
    "grid_lp": True,
    "board_theme": "classic",     # 盤面の絵柄（BOARD_THEMES）。ステージのボタン・プレイヤー画面で切り替える
    "touch_buttons": True,        # マス目の左右にライフ・サイコロ・コインのボタンを映し、指で押せるようにする              # マス目の手前と奥に、それぞれのプレイヤー名とライフを映す（変えたら校正し直す）
    "pinch_lp": 3000,             # ライフがこれ以下になったらピンチの曲（0 = 流さない）
    # 流す曲（音の名前 = assets/sounds・assets/videos のファイル名。"" = 流さない）。ステージの帯の「設定」→「開始曲」など で選ぶ
    "music_start": "duel_start", "music_end": "duel_end", "music_pinch": "pinch",
    # 切り札のモンスターが出た時の曲（既定はピンチの曲。すでにその曲が流れていればそのまま）
    "music_blue_eyes": "pinch", "music_black_chaos": "pinch", "music_ultimate": "pinch",
    "pinch_url": "",              # assets/sounds/pinch.* が無い時に開く動画の URL（空 = 流さない）
    "type_samples": [],           # 教えてもらったカードの種類の見本 [[種類, a, b], ...]（card_type.py）            # 墓地のマスを暗めに映す
    "grid_flip": "",              # カメラのマス番号 → ステージのマス番号の向き（""/rot180/flipH/flipV）。校正の時に調べる           # ステージ（プロジェクター）にマス目を映す
    "voice_on": True,             # カードを出した時に「〇〇、召喚！」と読み上げる
    "voice": "Eddy (日本語（日本）)",  # macOS の読み上げの声（say -v '?' の名前）
    "settle_frames": DetectorConfig.settle_frames, "pixel_thresh": DetectorConfig.pixel_thresh,
    "motion_ratio": DetectorConfig.motion_ratio,
}
CAMERA_KEYS = {"device", "width", "height", "fps"}
DETECTOR_KEYS = {"roi", "min_area", "max_area", "settle_frames", "pixel_thresh", "motion_ratio", "card_long_px"}


# カード別の追加演出の表は static/cardfx.json（cardfx.py が読む）。名前から演出を引く
from .cardfx import special_of  # noqa: E402


def label(name: str | None) -> str:
    return "裏向き" if name == "_back" else (name or "?")


def _open_csv(path: Path, header: list[str]):
    path.parent.mkdir(exist_ok=True)
    new = not path.exists()
    f = path.open("a", newline="")
    w = csv.writer(f)
    if new:
        w.writerow(header)
    return f, w


class Engine:
    def __init__(self, root: Path):
        self.root = root
        self.assets = root / "assets"
        self.config_path = root / "config.json"
        self.effects_path = self.assets / "effects.json"
        self.lock = threading.RLock()   # config / library / effects / last_* を守る

        self.config = dict(DEFAULTS)
        try:
            self.config.update(json.loads(self.config_path.read_text()))
        except (FileNotFoundError, json.JSONDecodeError):
            pass

        CardLibrary.type_samples = list(self.config.get("type_samples") or [])
        self.library = CardLibrary(self.assets / "cards", min_score=self.config["min_score"])
        self.videos: dict[str, Path] = {}
        self.bank = SoundBank(self.assets / "sounds")
        self.reload_media()

        self._subs: list[queue.Queue] = []
        self.history: deque[dict] = deque(maxlen=100)
        self.frame: np.ndarray | None = None      # 最新のカメラ画像（プレビュー配信用）
        self.frame_seq = 0
        self.last_warp: np.ndarray | None = None  # 直近に切り出したカード
        self._boot = int(time.time())             # 起動ごとに変わる（/cells の画像の URL に入れる）
        self.cell_shots: dict[int, dict] = {}     # マスごとの、認識した時の画像（マス・切り出したカード・絵）。/cells で見る
        self.last_warp_seq = 0
        self.last_quad: list[list[float]] | None = None
        self.last_long_px = 0.0
        self.last_text = ""
        self.auto_register = ""                   # 空でなければ、置くたびにこの名前で登録
        self.lp = [int(self.config["lp_start"])] * 2
        try:   # 操作パネルから再起動した時は、ライフを引き継ぐ（__main__ が渡す）
            saved = [int(v) for v in os.environ.pop("CARD_FX_LP", "").split(",")]
            if len(saved) == 2:
                self.lp = saved
        except ValueError:
            pass
        self._lp_undo: list[list[int]] = []
        self.status = {"camera": "starting", "error": "", "fps": 0.0, "state": "", "motion": 0.0,
                       "change": 0.0, "reject": "", "resolution": ""}
        self._restart_camera = True
        self._rebuild_detector = True
        self.grid_path = self.assets / ".cache" / "grid_empty.png"   # 空のマス目（正規化画像）
        self.sealed: set[int] = set()             # サイコ・ショッカーで封印している魔法・罠ゾーンのマス（カメラのマス）
        self._seal_ref: dict[int, np.ndarray] = {} # 封印の絵を映す前の、そのマスの空の見本（解いた時に戻す）
        self._seal_cap: dict[int, float] = {}      # 封印の絵を映した・消した後に、そのマスの見本を撮る時刻
        self.gy_cards: dict[int, list[str]] = {1: [], 2: []}
        self.tokens: dict[int, dict] = {}         # トークン（カメラのマス → name・kind・idx・defense）。ステージに絵を映す
        self._token_ref: dict[int, tuple] = {}    # トークンを映す前の、そのマスの見本（消した時に戻す）
        self._token_cap: dict[int, float] = {}    # トークンの絵を映した後に、そのマスを撮って見本にする時刻
        self._spot_cap: dict[int, float] = {}      # 縦・横にしたマスの見本を撮る時刻
        self._spot_hold: dict[int, float] = {}     # 安全策で十字に戻したマス → この時刻までは縦・横に絞り直さない
        self._spot_patch: dict = {}                # 縦・横にしたマスを撮った見本（明るい範囲の外）
        self._spot_shape: dict[int, str] = {}   # スポットの絵柄で、モンスターのマスの明るい形（"v" 縦 / "h" 横。無ければ十字）
        self.grid_blank_path = self.assets / ".cache" / "grid_empty_blank.png"   # 文字・色を消して白くした時の空のマス目
        self.grid_det: GridDetector | None = None
        self.grid_H: np.ndarray | None = None     # 正規化画像 → カメラ画像（px）
        self._grid_dirty = True
        self._running = True
        self._pinch_on = False   # ピンチの曲を流している
        self._last_draw: dict = {}   # デッキのマスごとの最後のドロー時刻
        self._hand_on_deck: set = set()   # 手が乗ったまま止まっているデッキのマス
        self._pos: dict = {}              # モンスターゾーンのマスごとの向き（True = 横 = 守備表示）
        self._back_base: dict = {}        # デッキのマスごとの、静かな時の「裏面の色」のマスク（周りを含む）
        self._back_base_t = 0.0
        self._deck_since: dict = {}       # デッキのマスごとの、デッキが置かれた時刻
        self._hold_shown: dict = {}       # 長押しのメーターでステージに知らせた値（ボタンごと）
        self._grid_pause = False   # マス目の向き調べ中（目印を映している間は検知しない）
        self._duel_overlay = False   # 決着の演出が盤面を覆っている間はカードの検知を止める
        self._st_flash_t: dict[int, float] = {}   # 魔法・罠ゾーンで置いた瞬間に稲妻を出した時刻（マス → 時刻）
        # デュエルの段階: idle（初期画面。「デュエル開始」を待つ）/ start（開始の演出・先攻のコイン）/ play / end（決着）
        self.duel_phase = "idle" if self.config.get("start_screen", True) else "play"
        self._fx_pause_until = 0.0   # サイコロ・コインが机の上を転がっている間はカードの検知を止める
        self._label_stale: set[int] = set()       # 絵柄を変えた時にカードがあって、新しい絵柄の見本がまだないマス
        self._stale_due: dict[int, float] = {}    # そのうち、カードがどいて撮るのを待っているマス（撮る時刻）
        self._theme_recap: float | None = None    # 絵柄を変えた後、カードのない所を撮り直す時刻
        self._card_t: dict[int, float] = {}   # マス → カードを置いた（認識した）時刻（カード別の演出の対象を決める）
        self._resync_req = False        # ステージを開き直した: 検知を止めて盤面を見直す（_grid_step）
        self._touch_pause_until = 0.0   # この時刻まで映したボタンの押し判定をしない（カード別の演出の間）
        self._fx_on: dict[int, float] = {}   # 召喚の演出がカードの上に映っている間（マス → 終わる時刻）
        self._phased_cell: int | None = None
        self._fx_cells: dict[int, float] = {}   # 演出が映っている間、検知で見ないマス（セットの演出）
        self.cell_diag: dict[int, dict] = {}   # マス（カメラ側）ごとの判定の途中経過（/cells で見る）
        self.touch: TouchPads | None = None
        self.lp_pending = [0, 0]     # 映したボタンで積み上げ中のライフの増減
        self._lp_pend_t = [0.0, 0.0]  # 積み上げを最後に足した時刻
        self._touch_btns: list[dict] = []   # ステージが知らせてくる、ライフの帯の中のボタンの位置（マス目の単位）
        self.boot = f"{time.time():.3f}"   # 起動ごとに変わる。開いている画面が再起動に気づいて読み込み直すのに使う
        self.restart_requested = threading.Event()   # 操作パネルの「アプリを再起動」（__main__ が起動し直す）
        self.quit_requested = threading.Event()      # プレイ画面の「終了」（__main__ が終わる）
        self.battle = Battle(self)                   # バトルフェイズ（攻撃の操作・ダメージ計算、battle.py）
        self._thread = threading.Thread(target=self._run, daemon=True)

        self.log_file, self.log = _open_csv(root / "logs" / "latency.csv", [
            "timestamp", "kind", "sound", "motion_ms", "settle_wait_ms", "settle_to_play_ms",
            "play_to_dac_ms", "system_ms", "area_pct"])
        self.rlog_file, self.rlog = _open_csv(root / "logs" / "recognition.csv", [
            "timestamp", "result", "card", "candidate", "score", "second", "flipped", "horizontal",
            "aspect_ok", "recog_ms", "settle_to_bgm_dac_ms", "video", "zone"])

    # ---- 起動・終了 -------------------------------------------------------------------------
    def start(self) -> None:
        self._thread.start()
        threading.Thread(target=self._prepare_voices, daemon=True).start()
        threading.Thread(target=self._prepare_cardfx, daemon=True).start()

    def stop(self) -> None:
        self._running = False
        self._thread.join(timeout=2.0)
        self.bank.close()
        self.log_file.close()
        self.rlog_file.close()

    # ---- イベント配信（Web 画面の SSE） ------------------------------------------------------
    def subscribe(self, client: str = "") -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        q.client = client   # "panel" / "stage"（起動時に操作パネルが既に開いているかの判定に使う）
        with self.lock:
            self._subs.append(q)
        return q

    def clients(self, kind: str) -> int:
        with self.lock:
            return sum(1 for q in self._subs if getattr(q, "client", "") == kind)

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self._subs:
                self._subs.remove(q)

    def emit(self, **event) -> None:
        event.setdefault("time", time.strftime("%H:%M:%S"))
        with self.lock:
            if event["type"] not in ("stage",):
                self.history.append(event)
            for q in self._subs:
                try:
                    q.put_nowait(event)
                except queue.Full:
                    pass
        if event["type"] in ("removed", "ignored", "info"):
            self._inbox_event(event)   # 認識の履歴（/admin）

    # ---- 設定 ----------------------------------------------------------------------------
    MUSIC_MIN_SEC = 20.0   # これより長い音を「曲」として選べる（効果音は除く）
    MUSIC_LABEL = {"duel_start": "開始の曲", "duel_end": "決着の曲", "pinch": "ピンチの曲", "demo": "デモ"}

    def music_list(self) -> list[str]:
        """選べる曲: assets/sounds・assets/videos のファイルで、MUSIC_MIN_SEC 秒以上のもの（名前の順）。"""
        from .audio import SAMPLE_RATE
        files = {p.stem for d in ("sounds", "videos") for p in (self.assets / d).glob("*") if not p.name.startswith(".")}
        return sorted(n for n, a in self.bank.sounds.items() if n in files and len(a) / SAMPLE_RATE >= self.MUSIC_MIN_SEC)

    def music_file(self, key: str) -> str:
        """曲の名前 → ファイル名（assets/sounds を先に、無ければ assets/videos）。表示用。"""
        for d in ("sounds", "videos"):
            for p in sorted((self.assets / d).glob(f"{key}.*")):
                if not p.name.endswith(".json"):
                    return p.name
        return key

    ACE_MUSIC = {"blue_eyes": "ブルーアイズ・ホワイトドラゴン", "black_chaos": "マジシャン・オブ・ブラック・カオス",
                 "ultimate": "ブルーアイズ・アルティメット・ドラゴン"}

    def _play_loop(self, key: str) -> None:
        """曲を BGM で繰り返し流す（繰り返しの頭は assets/sounds/<曲>.loop.json の loop_from、無ければ頭から）。"""
        try:
            lf = float(json.loads((self.assets / "sounds" / f"{key}.loop.json").read_text())["loop_from"])
        except Exception:
            lf = 0.0
        self.bank.play(key, channel=BGM, loop=True, loop_from=lf)

    def ace_music(self, name: str | None) -> str | None:
        """切り札のモンスター（ACE_MUSIC）が出たら、そのカードに選んだ曲を流す。同じ曲が流れていればそのまま。流す曲を返す。"""
        from .cardfx import norm
        slot = next((k for k, n in self.ACE_MUSIC.items() if norm(n) == norm(name)), None) if name else None
        key = self.music_key(slot) if slot else None
        if not key:
            return None
        if self.bank.playing(BGM) != key:
            self._play_loop(key)
            self.emit(type="info", text=f"{label(name)} の曲: {self.music_file(key)}")
        return key

    def ace_key_of(self, name: str | None) -> str | None:
        from .cardfx import norm
        slot = next((k for k, n in self.ACE_MUSIC.items() if norm(n) == norm(name)), None) if name else None
        return self.music_key(slot) if slot else None

    def toggle_music_mute(self) -> bool:
        """BGM（曲・決着の映像の音）のミュートを切り替える。ミュート中も曲は進み、戻すと続きから。今ミュートか返す。"""
        if BGM in self.bank.muted:
            self.bank.muted.discard(BGM)
        else:
            self.bank.muted.add(BGM)
        on = BGM in self.bank.muted
        self.emit(type="info", text="音楽をミュートしました" if on else "音楽のミュートを戻しました")
        return on

    def music_key(self, slot: str) -> str | None:
        """slot（start / end / pinch）で流す曲の名前。無い・"" なら None。"""
        k = self.config.get(f"music_{slot}", DEFAULTS.get(f"music_{slot}"))
        return k if k and k in self.bank.sounds else None

    def set_music(self, slot: str, key: str) -> None:
        self.update_config({f"music_{slot}": key})
        if key and key in self.bank.sounds:   # 試し聞き（6 秒）
            self.bank.play(key, channel=BGM)
            threading.Timer(6.0, lambda: self.bank.playing(BGM) == key and self.bank.stop(BGM, fade_ms=600)).start()

    def update_config(self, patch: dict) -> dict:
        patch = {k: v for k, v in patch.items() if k in DEFAULTS}
        with self.lock:
            changed = {k for k, v in patch.items() if self.config.get(k) != v}
            self.config.update(patch)
            self.config_path.write_text(json.dumps(self.config, indent=2, ensure_ascii=False))
            if changed & CAMERA_KEYS:
                self._restart_camera = True
            if changed & DETECTOR_KEYS:
                self._rebuild_detector = True
            if "min_score" in changed:
                self.library.min_score = float(self.config["min_score"])
            cfg = dict(self.config)
        if changed & {"grid_flip", "proj_grid", "touch_buttons"} and self.grid_det is not None:
            self._build_touch()   # 映したボタンの位置を合わせ直す
        return cfg

    # ---- 素材・演出の割り当て -----------------------------------------------------------------
    def _read_effects(self) -> dict:
        try:
            data = json.loads(self.effects_path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict)}

    def reload_media(self) -> list[str]:
        """assets/sounds・assets/videos を読み直す。読めなかったファイル名を返す。"""
        videos = list_videos(self.assets / "videos")
        failed = self.bank.load(self.assets / "sounds", extra=extract_audio(self.assets / "videos",
                                                                             self.assets / ".cache"))
        with self.lock:
            self.videos = videos
        return failed

    def effect_for(self, card: str) -> dict:
        """{"sound": 音 or None, "video": 映像 or None, "gain": 音量, "sound_setting", "video_setting"}"""
        with self.lock:
            c = self._read_effects().get(card, {})
            sound = c.get("sound", card)
            video = c.get("video", card)
            return {
                "sound": sound if sound in self.bank.sounds else None,
                "video": video if video in self.videos else None,
                "gain": float(c.get("gain", 1.0)),
                "sound_setting": c["sound"] if "sound" in c else AUTO,
                "video_setting": c["video"] if "video" in c else AUTO,
            }

    def set_effect(self, card: str, sound=AUTO, video=AUTO, gain: float = 1.0) -> None:
        with self.lock:
            data = {}
            try:
                data = json.loads(self.effects_path.read_text())
            except (FileNotFoundError, json.JSONDecodeError):
                pass
            entry = {}
            if sound != AUTO:
                entry["sound"] = sound or None
            if video != AUTO:
                entry["video"] = video or None
            if abs(gain - 1.0) > 1e-6:
                entry["gain"] = gain
            if entry:
                data[card] = entry
            else:
                data.pop(card, None)
            self.effects_path.parent.mkdir(parents=True, exist_ok=True)
            self.effects_path.write_text(json.dumps(data, indent=2, ensure_ascii=False))

    def media_lists(self) -> dict:
        with self.lock:
            sounds = sorted(n for n in self.bank.sounds if n != "detect")
            return {"sounds": sounds, "videos": sorted(self.videos), "media_port": getattr(self, "media_port", 0),
                    "video_files": {n: p.name for n, p in self.videos.items()}}

    def play_effect(self, card: str) -> dict:
        eff = self.effect_for(card)
        if eff["sound"]:
            self.bank.play(eff["sound"], channel=BGM, gain=eff["gain"])
        if eff["video"]:
            self.emit(type="stage", action="play", video=eff["video"])
        return eff

    def stop_effects(self) -> None:
        self.bank.stop(BGM)
        self.pinch_stop()
        self.emit(type="stage", action="stop")

    def open_folder(self, which: str) -> None:
        path = self.assets / which
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", str(path)], check=False)

    # ---- プロジェクター（外部ディスプレイ）にステージを出す ----------------------------------------
    CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

    @staticmethod
    def _screens() -> list[dict]:
        """接続中の画面（名前・左上の位置・大きさ。位置は画面全体の左上が原点）。先頭がメイン画面。"""
        js = ('ObjC.import("AppKit"); var s=$.NSScreen.screens, o=[];'
              'for (var i=0;i<s.count;i++){var f=s.objectAtIndex(i).frame;'
              'o.push({name:ObjC.unwrap(s.objectAtIndex(i).localizedName),x:f.origin.x,y:f.origin.y,w:f.size.width,h:f.size.height});}'
              'JSON.stringify(o)')
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", js], capture_output=True, text=True, timeout=10)
        screens = json.loads(r.stdout or "[]")
        if screens:   # macOS の座標は左下が原点なので、メイン画面の高さを基準に左上原点へ直す
            main_h = screens[0]["h"]
            for s in screens:
                s["top"] = main_h - (s["y"] + s["h"])
        return screens

    def open_stage_window(self, port: int) -> str:
        """外部ディスプレイ（プロジェクター）に、ステージを全画面で開く。開いた画面の名前を返す。"""
        if not self.CHROME.exists():
            raise ValueError("Google Chrome が見つかりません（/Applications に必要です）")
        screens = self._screens()
        if len(screens) < 2:
            raise ValueError("プロジェクター（外部ディスプレイ）が見つかりません。つながっているか確かめてください")
        s = screens[1]
        self.close_stage_window()
        self._resync_req = True   # 開き直す間は映像が消える・描き直す: 検知を止めて、開いた後に盤面を見直す
        profile = self.assets / ".cache" / "stage-chrome"   # 普段の Chrome とは別の設定（タブ・ログインに触らない）
        profile.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([str(self.CHROME), f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                          "--autoplay-policy=no-user-gesture-required", f"--app=http://127.0.0.1:{port}/stage",
                          f"--window-position={int(s['x'])},{int(s['top'])}", f"--window-size={int(s['w'])},{int(s['h'])}",
                          "--kiosk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.emit(type="info", text=f"ステージを「{s['name']}」に全画面で開きました")
        return s["name"]

    def close_stage_window(self) -> bool:
        """open_stage_window で開いたステージを閉じる（その専用の Chrome だけを終了する）。"""
        profile = str(self.assets / ".cache" / "stage-chrome")
        # 映したボタンが消える: 閉じる前から押し判定を止める（SSE の切断に気づくまでの間に「押した」とならないよう）
        self._touch_pause_until = max(self._touch_pause_until, time.time() + 8.0)
        r = subprocess.run(["pkill", "-f", f"user-data-dir={profile}"], check=False)   # 先頭が - だと pkill が引数と取り違える
        if r.returncode == 0:
            time.sleep(0.8)   # 終わるのを待ってから開き直す（同じ設定フォルダは同時に1つしか使えない）
        return r.returncode == 0

    # ---- 読み上げ（カードを出した時のセリフ） ---------------------------------------------------
    def voice_line(self, name: str | None, defense: bool = False, ctype: str = MONSTER, fusion: bool = False) -> str:
        """読み上げるセリフ。defense: 横向き（守備表示）に置かれた。ctype: 枠の色で見分けた種類。
        裏向きで横 = 裏側守備表示でモンスターをセット、裏向きで縦 = 魔法・罠のセット。"""
        if name == "_back":
            return "モンスターを守備表示で召喚！" if defense else "カードをセット！"
        n = name.replace('_', ' ').replace('-', ' ') if name else ""
        if ctype in (SPELL, TRAP, FIELD):
            head = {SPELL: "魔法カード", TRAP: "トラップカード", FIELD: "フィールドカード"}[ctype]
            return f"{head}、{n}、発動！" if n else f"{head}発動！"
        if fusion:
            return f"{n}、融合召喚！" if n else "融合召喚！"
        pos = "守備表示" if defense else "攻撃表示"
        return f"{n}、{pos}で召喚！" if n else f"モンスターを{pos}で召喚！"

    def _voice_variants(self, name: str | None) -> list[str]:
        if name == "_back":
            return [self.voice_line(name), self.voice_line(name, True)]
        return [self.voice_line(name, d, t) for d, t in
                ((False, MONSTER), (True, MONSTER), (False, SPELL), (False, TRAP), (False, FIELD))] + \
               [self.voice_line(name, fusion=True)]

    def _voice_file(self, text: str) -> Path:
        with self.lock:
            voice = str(self.config.get("voice") or "Kyoko")
        key = hashlib.sha1(f"{voice}|{text}".encode()).hexdigest()[:16]
        return self.assets / ".cache" / "voice" / f"{key}.wav"

    def _make_voice(self, text: str) -> Path | None:
        """macOS の say でセリフを wav にする（0.5〜1秒かかるので、カード登録時・起動時に作っておく）。"""
        path = self._voice_file(text)
        if path.exists():
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            voice = str(self.config.get("voice") or "Kyoko")
        tmp = path.with_suffix(".tmp.wav")
        r = subprocess.run(["say", "-v", voice, "-r", "200", "-o", str(tmp), "--file-format=WAVE",
                            "--data-format=LEI16@48000", text], capture_output=True, timeout=20)
        if r.returncode != 0 or not tmp.exists():
            return None
        tmp.rename(path)
        return path

    def _prepare_cardfx(self) -> None:
        """カード別の演出の音を、起動の後で作っておく（1 つ 0.1 秒前後）。"""
        from . import cardfx
        t0 = time.time()
        n = cardfx.render_sounds(self.bank)
        print(f"[cardfx] 演出の音 {n} 個を作りました（{time.time() - t0:.1f} 秒）", flush=True)

    def _prepare_voices(self) -> None:
        names = [None, "_back"] + [c["name"] for c in self.cards()]
        for n in names:
            try:
                for line in self._voice_variants(n):
                    self._make_voice(line)
            except Exception:
                pass

    def speak(self, text: str, delay: float = 0.45) -> None:
        """セリフを読み上げる（効果音の「ドンッ」の後に重なるよう少し遅らせる）。別スレッドで鳴らす。"""
        with self.lock:
            if not self.config.get("voice_on", True):
                return
        t0 = time.perf_counter()

        def run():
            try:
                path = self._make_voice(text)
                if path is None:
                    return
                import soundfile as sf
                data, sr = sf.read(path, dtype="float32", always_2d=True)
                wait = delay - (time.perf_counter() - t0)
                if wait > 0:
                    time.sleep(wait)
                self.bank.play_data("voice", _to_stream_format(data, sr) * 1.6, channel="voice")
            except Exception as e:
                self.emit(type="error", text=f"読み上げに失敗しました: {e}")
        threading.Thread(target=run, daemon=True).start()

    def summon_fx(self, name: str | None, cell: int | None, play_sound: bool = False, defense: bool = False,
                  ctype: str = MONSTER, fusion: bool = False, mkind: str | None = None) -> None:
        """カードを出した演出: ステージにエフェクト、セリフを読み上げ（効果音は検知の瞬間に鳴らしている）。"""
        kind = "defense" if name == "_back" and defense else "back" if name == "_back" else (ctype if ctype in (SPELL, TRAP, FIELD) else ("defense" if defense else "card"))
        # 攻撃表示・守備表示・魔法／罠の発動は文字を出さない（剣・盾と光の色、魔法の緑・罠の赤紫の演出で分かる）
        sub = ""
        if play_sound:
            self.bank.play("detect")
        shown = label(name) if name and name != "_back" else ""
        if not shown and ctype in (SPELL, TRAP, FIELD):
            shown = {SPELL: "", TRAP: "", FIELD: "フィールドカード発動"}[ctype]
        elif ctype == FIELD:
            sub = "フィールドカード"
        if name == "_back" and defense:
            shown = ""   # 裏側守備表示でモンスターをセット（青い盾で分かるので文字なし）
        if not shown and sub:
            shown, sub = f"{sub}で召喚", ""
        if fusion and ctype == MONSTER and name != "_back":   # 融合モンスター（枠が紫）
            sub, kind = "融合召喚", "fusion"
            if not shown:
                shown, sub = "融合召喚", ""
        elif mkind == "儀式" and ctype == MONSTER and name != "_back":   # 儀式モンスター（枠が青）
            sub, kind = "儀式召喚", "ritual"
            if not shown:
                shown, sub = "儀式召喚", ""
        # pos: モンスターの表示形式（attack = 攻撃表示・縦、defense = 守備表示・横）。魔法・罠・裏向きの縦は None
        pos = None if ctype in (SPELL, TRAP, FIELD) or (name == "_back" and not defense) else ("defense" if defense else "attack")
        pre = 0.0
        phased = cell is not None and cell == self._phased_cell
        if kind == "trap" and cell is not None and self._trap_negated(cell, name):
            return   # サイコ・ショッカーがいる: 罠は使えない（発動の演出・効果は出さない）
        if ctype == MONSTER and name and name != "_back":
            try:
                self.ace_music(name)   # 切り札のモンスターの曲
            except Exception as ex:
                self.emit(type="info", text=f"切り札の曲を流せませんでした: {ex}")
        self._battle_named(name, cell, ctype, phased and pos is not None)
        if phased and pos is not None:
            # モンスターゾーン（マスを白くした時）: 枠の色で種類が決まってから、演出と音を順に出す
            self._summon_phased(cell, kind, pos, shown, sub, mkind if ctype == MONSTER and name != "_back" else None,
                                card=name)
            self.speak(self.voice_line(name, defense, ctype, fusion), delay=0.45)
            return
        if kind == FIELD:
            self.bank.play("spell")   # フィールド魔法も魔法の発動の音
        if kind in ("spell", "trap"):
            self.bank.play(kind)    # 魔法の発動（明るい和音ときらめき）・罠の発動（金属が噛み合う音と鎖）
        elif kind == "back":
            if pos is None and cell is not None and time.time() - self._st_flash_t.get(cell, -1e9) < 20.0:
                # 魔法・罠ゾーンの伏せカード: 置いた瞬間に稲妻と音を出してあるので、ここでは何も出さない
                self.speak(self.voice_line(name, defense, ctype, fusion), delay=0.1)
                return
            self.bank.play("set")   # セット（カードが滑る軽い音）
        if kind in ("fusion", "ritual"):
            self.bank.stop("summon", fade_ms=200)   # 置いた時に鳴らし始めた召喚の音は、融合・儀式の音に入れ替える
            # 融合召喚: 先に渦に2つの光が吸い込まれて混ざる（1.1 秒）。儀式召喚: 儀式の魔法陣・青い炎・光の柱が集まる
            # （1.1 秒）。弾けてから、いつもの召喚演出（stage.html fusionPre / ritualPre）
            self.bank.play(kind)
            pre = 1.1
        self.emit(type="stage", action="summon", cell=self.stage_cell(cell), name=shown, sub=sub, kind=kind, pos=pos,
                  mkind=mkind if ctype == MONSTER and name != "_back" else None,
                  phase=None)
        sp = self.summon_special(name)
        if sp and cell is not None and len(self.battle.choice_cands(cell, name)) >= 2:
            sp = None   # 対象を選ぶカード（闇の呪縛など）: 演出は対象を選んでから（battle._choose）
        if sp:
            # 魔法・罠・フィールドは発動の演出の後に、モンスター（マス目でない時）は召喚の演出の後に重ねる
            self._special_fx(sp, cell, delay=(0.9 if ctype in (SPELL, TRAP, FIELD) else 1.6) + pre)
        # 魔法陣・光・文字が映っている間（stage.html で 2.6 秒、融合は＋1.1 秒）は、それをカードと間違えないよう検知を止める
        if kind == "back" and pos is None:
            # セット（stage.html drawSet、マスの中だけ・0.9 秒）は検知を止めない: 続けて伏せる・すぐモンスターを出す時に
            # 遅れないよう。そのマスだけ、演出が消えるまで動き・変化を見ない（紺の縁を「表にした」と間違えない）
            self._fx_cells[cell] = time.time() + 1.6
        else:
            self._fx_pause_until = max(self._fx_pause_until, time.time() + 2.9 + pre)
        self.speak(self.voice_line(name, defense, ctype, fusion), delay=(0.45 if play_sound else 0.35) + pre)

    PRE_T = 1.1   # 融合・儀式の先の演出（stage.html FUSION_T / RITUAL_T）

    def _battle_named(self, name: str | None, cell: int | None, ctype: str, phased: bool) -> None:
        """名前が決まったカードをバトルに知らせる（装備を付ける・強化を見せる・裏守備への攻撃の続き）。
        強化の光は、そのカードの演出が終わってから出す。"""
        if cell is None:
            return
        g = self.grid_det
        if g is not None and name and 0 <= cell < len(g.names) and g.occupied[cell]:
            g.names[cell] = name   # バトル（強化・起動効果のボタン）がこのカードを見られるよう、先に覚える（呼んだ側も後で同じ名前を入れる）
        from . import cardfx
        sp = self.summon_special(name)
        dur = float(cardfx.table().get(sp, {}).get("dur", 0)) if sp else 0.0
        if ctype in (SPELL, TRAP, FIELD):
            delay = 0.9 + dur + 0.2 if sp else 1.6
        else:
            delay = (self.POS_AT if phased else 1.6) + (0.8 + dur if sp else 1.0)
        try:
            self.battle.on_named(cell, name, delay=delay)
        except Exception as e:
            print(f"[battle] {e}", flush=True)

    def _summon_phased(self, cell: int, kind: str, pos: str, shown: str, sub: str, mkind: str | None,
                       test: bool = False, card: str | None = None) -> None:
        """モンスターの召喚（マスを白くして認識した時）。枠の色・名前が決まってから順に出す:
        （融合・儀式なら先にその演出と音 PRE_T 秒）→ ①召喚の光（攻撃 赤・守備 青）と召喚の音 → ②剣・盾（召喚の音の
        「ジューン」POS_AT 秒）、名前は①の少し後。前は①を置いた瞬間に出していたので、融合・儀式の演出が①の後に来ていた。"""
        sc = cell if test else self.stage_cell(cell)   # test: cell はステージのマス番号（/api/action test_phases）
        pre = 0.0
        if kind in ("fusion", "ritual"):
            self.bank.play(kind)
            self.emit(type="stage", action="summon", phase="pre", cell=sc, kind=kind)
            pre = self.PRE_T
        t_pos = pre + (self.POS_AT if pre == 0 else 0.6)   # 融合・儀式は召喚の音を鳴らさないので、光の少し後
        g = None if test else self.grid_det
        alive = lambda: test or (g is not None and g.occupied[cell])
        from . import carddb
        lv = int((carddb.get(card) or {}).get("level") or 0)   # レベルで召喚の光の格を変える（stage.html drawBurst の tier）

        def burst():
            if not alive():
                return
            if pre == 0:
                self.bank.play("summon", channel="summon") if "summon" in self.bank.sounds else self.bank.play("detect")
            self.emit(type="stage", action="summon", phase="burst", cell=sc, kind="card", pos=pos, lv=lv)

        def name_():
            if not alive():
                return
            self.emit(type="stage", action="summon", phase="name", cell=sc, name=shown, sub=sub, kind=kind, pos=pos,
                      mkind=mkind)

        if pre:
            threading.Timer(pre, burst).start()
        else:
            burst()
        threading.Timer(pre + 0.5, name_).start()
        def pos_():
            if alive():
                self.emit(type="stage", action="summon", phase="pos", cell=sc, pos=pos)
        threading.Timer(t_pos, pos_).start()
        sp = self.summon_special(card)   # 墓地へ送られた時の効果は召喚では出さない
        if sp:
            self._special_fx(sp, cell, delay=t_pos + 0.8, test=test)   # 剣・盾が決まった後に重ねる
        if test:
            return
        now = time.time()
        self._fx_on[cell] = now + t_pos + 2.6   # 剣・盾が消えるまで: 向きの変更を見ない
        self._fx_pause_until = max(self._fx_pause_until, now + t_pos + 1.2)   # 演出の絵をカードと間違えない

    # ---- トークン（スケープ・ゴートの羊、増殖のクリボー）------------------------------------------------------
    # 空いているモンスターゾーンに、トークンの絵（ステージ）を守備表示のカードとして映し、バトルでは普通のモンスターとして扱う
    # （battle.py: 攻撃の対象になる、破壊されたら消える）。映した絵はカメラには「空のマス」と見えるよう、映した後に
    # そのマスを撮って見本にする（消したら元の見本に戻す）。リセット・初期画面・デュエル開始で全部消す。
    TOKEN_FX = {"scapegoat": ("羊トークン", "sheep", 1.0), "multiply": ("クリボートークン", "kuriboh", 1.4)}
    TOKEN_KILL_FX = {"dark_hole"}   # 対象のモンスターを全部破壊する演出: トークンも消す

    def _tokens_emit(self) -> None:
        # 札の攻守は、元々の数値ではなく効果（装備・フィールド・サイコロ・ギルファーなど）を受けた今の数値（battle.stats）。
        # base_atk / base_def は元々の数値（上がった・下がったで色を変える）
        out = []
        for k, v in list(self.tokens.items()):
            st = self.battle.stats(k) if getattr(self, "battle", None) else None
            out.append({"cell": self.stage_cell(k), "kind": v["kind"], "idx": v["idx"], "name": v["name"], "defense": v["defense"],
                        "atk": st["atk"] if st else v["atk"], "def": st["def"] if st else v["def"],
                        "base_atk": v["atk"], "base_def": v["def"]})
        sig = repr(out)
        if sig == getattr(self, "_tokens_sig", None) and not out:
            return
        self._tokens_sig = sig
        self.emit(type="stage", action="tokens", tokens=out)

    def token_spawn(self, name: str, kind: str, cells: list[int]) -> None:
        """cells（カメラのマス）にトークンを出す。カードがある・トークンがあるマスには出さない。"""
        from . import carddb
        g = self.grid_det
        d = carddb.get(name) or {}
        new = []
        for i, k in enumerate(cells):
            if g is None or g.occupied[k] or k in self.tokens or self.zone_of(k) != "monster":
                continue
            self.tokens[k] = {"name": name, "kind": kind, "idx": i, "defense": True,
                              "atk": int(d.get("atk") or 0), "def": int(d.get("def") or 0)}
            x0, y0, x1, y1 = g.box[k]
            self._token_ref[k] = tuple(None if r is None else r[y0:y1, x0:x1].copy()
                                       for r in (g.empty, g.empty_label, g.empty_blank))
            self._token_cap[k] = time.time() + 1.2   # 出てくる絵（0.6 秒）が止まってから撮る
            self._fx_cells[k] = max(self._fx_cells.get(k, 0), time.time() + 1.6)
            new.append(k)
        if new:
            self._tokens_emit()
            self.emit(type="info", text=f"{name} を {len(new)} 体、守備表示で出しました")
            self.battle.refresh()

    def token_set_pos(self, k: int, defense: bool) -> None:
        """トークンの表示形式を変える（帯の「トークン」のボタンから）: 剣・盾の演出と音、札の表示を変える。"""
        t = self.tokens.get(k)
        if t is None or t["defense"] == defense:
            return
        t["defense"] = defense
        self._tokens_emit()
        self.pos_fx(k, defense)
        self.emit(type="info", text=f"{t['name']} を{'守備' if defense else '攻撃'}表示にしました")

    def token_remove(self, cells, fx: bool = False) -> None:
        g = self.grid_det
        gone = [k for k in cells if k in self.tokens]
        for k in gone:
            self.tokens.pop(k, None)
            self._token_cap.pop(k, None)
            ref = self._token_ref.pop(k, None)
            if g is not None and ref is not None:
                x0, y0, x1, y1 = g.box[k]
                for dst, src in zip((g.empty, g.empty_label, g.empty_blank), ref):
                    if dst is not None and src is not None and dst[y0:y1, x0:x1].shape == src.shape:
                        dst[y0:y1, x0:x1] = src
                if g.last is not None and ref[0] is not None:
                    g.last[y0:y1, x0:x1] = ref[0]
            self._fx_cells[k] = max(self._fx_cells.get(k, 0), time.time() + 1.2)   # 絵が消えるまで見ない
        if gone:
            self.emit(type="stage", action="tokens_gone", cells=[self.stage_cell(k) for k in gone], fx=fx)
            self._tokens_emit()
            self.battle.refresh()

    def tokens_clear(self) -> None:
        if self.tokens:
            self.token_remove(list(self.tokens))

    # ---- サイコ・ショッカーの封印 ----------------------------------------------------------------------------
    # 場に表向きでいる間、持ち主の相手の魔法・罠ゾーンのマスに封印の絵（鎖・錠前・紫）を残す（stage.html drawSeal）。
    # 絵は盤面の一部なので、映した後にそのマスを撮って空の見本にする（スポットの絵柄でカードがあるマスは、白くしている
    # 置き場の外だけ撮る。ほかの絵柄で白くしているマスには絵を描かないので、カードがどいた後に撮り直す _label_stale）。
    SEAL_NAMES = ("人造人間サイコショッカー",)

    def _seal_wanted(self, gdet: GridDetector) -> set[int]:
        from .cardfx import norm
        keys = {norm(n) for n in self.SEAL_NAMES}
        out: set[int] = set()
        for k in range(len(gdet.box)):
            if self.zone_of(k) == "monster" and gdet.occupied[k] and gdet.names[k] and norm(gdet.names[k]) in keys:
                me = self._owner(k)
                out |= {j for j in range(len(gdet.box)) if self.zone_of(j) == "st" and self._owner(j) != me}
        return out

    def _trap_negated(self, cell: int, name: str | None) -> bool:
        """表向きのサイコ・ショッカーが場にいる時に罠を表にした: 罠は発動できない。ショッカーから罠へ電撃・鎖・× と「無効」
        （cardfx.json trap_negated）。罠の発動の演出・音・効果（対象・強化）は出さない。ショッカーがいなければ False。"""
        from .cardfx import norm
        g = self.grid_det
        if g is None:
            return False
        keys = {norm(n) for n in self.SEAL_NAMES}
        sh = [k for k in range(len(g.box)) if self.zone_of(k) == "monster" and g.occupied[k] and g.names[k]
              and g.names[k] != "_back" and norm(g.names[k]) in keys]
        if not sh:
            return False
        src = min(sh, key=lambda k: self._owner(k) == self._owner(cell))   # 相手のショッカーを先に
        self._special_fx("trap_negated", src, targets=[self.stage_cell(cell)])
        self.emit(type="info", text=f"サイコ・ショッカー: 罠「{name or '不明'}」は使えません（無効）")
        return True

    def _owner(self, k: int) -> int:
        from .cardfx import owner
        return owner(self, k)

    def _seal_sync(self, gdet: GridDetector, canon) -> None:
        want = self._seal_wanted(gdet)
        if want != self.sealed:
            now = time.time()
            for k in want - self.sealed:
                if gdet.empty_label is not None:
                    x0, y0, x1, y1 = gdet.box[k]
                    self._seal_ref[k] = gdet.empty_label[y0:y1, x0:x1].copy()
            for k in want ^ self.sealed:
                self._seal_cap[k] = now + 1.0
                self._fx_cells[k] = max(self._fx_cells.get(k, 0), now + 1.4)
            gone = self.sealed - want
            self.sealed = want
            self.emit(type="stage", action="seal", cells=sorted(self.stage_cell(k) for k in want))
            if want and not gone:
                self.emit(type="info", text="サイコ・ショッカー: 相手の魔法・罠ゾーンの罠を封印しました")
            elif gone and not want:
                self.emit(type="info", text="サイコ・ショッカーがいなくなったので、封印を解きました")
        now = time.time()
        for k, due in list(self._seal_cap.items()):
            if now < due:
                continue
            del self._seal_cap[k]
            x0, y0, x1, y1 = gdet.box[k]
            if gdet.empty_label is None:
                continue
            if k not in self.sealed:   # 解いた: 封印の前の見本に戻す
                ref = self._seal_ref.pop(k, None)
                if ref is not None and ref.shape == gdet.empty_label[y0:y1, x0:x1].shape:
                    gdet.empty_label[y0:y1, x0:x1] = ref
                    if k not in gdet.blank:
                        gdet.empty[y0:y1, x0:x1] = ref
                        if gdet.last is not None and not gdet.occupied[k]:
                            gdet.last[y0:y1, x0:x1] = ref
                    elif self._spot_on():
                        self._spot_cell_ref(k)
                continue
            sub = canon[y0:y1, x0:x1]
            if k not in gdet.blank and not gdet.occupied[k]:
                for r in (gdet.empty_label, gdet.empty, gdet.last):
                    if r is not None:
                        r[y0:y1, x0:x1] = sub
                if self._spot_on():
                    self._spot_cell_ref(k)
            elif k in gdet.blank and self._spot_on():
                # 白くした置き場（カード）の外だけ撮る（絵は置き場の外にも描いてある）
                m = ~self._spot_mask(y1 - y0, x1 - x0, self.zone_of(k), self._spot_shape.get(k, "x"))
                lab = gdet.empty_label[y0:y1, x0:x1]
                lab[m] = sub[m]
                self._spot_cell_ref(k)
            else:
                self._label_stale = getattr(self, "_label_stale", set()) | {k}   # カードがどいてから撮る
            self._fx_cells[k] = max(self._fx_cells.get(k, 0), now + 0.3)

    def _token_tick(self, gdet: GridDetector, canon) -> None:
        """トークンの絵を映し終えたマスを撮って、そのマスの見本にする（カードが無い＝トークンの絵の見え方）。"""
        now = time.time()
        for k, due in list(self._token_cap.items()):
            if now < due:
                continue
            del self._token_cap[k]
            x0, y0, x1, y1 = gdet.box[k]
            sub = canon[y0:y1, x0:x1]
            for r in (gdet.empty, gdet.empty_label, gdet.last):
                if r is not None:
                    r[y0:y1, x0:x1] = sub
            if gdet.empty_blank is not None and gdet.empty_blank is not gdet.white_ref:
                gdet.empty_blank[y0:y1, x0:x1] = sub
            self._fx_cells[k] = max(self._fx_cells.get(k, 0), now + 0.3)

    def _special_fx(self, fx: str, cell: int | None, delay: float = 0.0, test: bool = False,
                    targets: list[int] | None = None, label: str | None = None) -> None:
        """カード別の追加演出（cardfx.json）を delay 秒後に出す。cell はカメラのマス（test ならステージのマス）。
        対象のあるカード（落とし穴など）は、出す時の盤面から対象のマスを決めて一緒に送る（cardfx.targets）。"""
        from . import cardfx
        d = cardfx.table().get(fx)
        if d is None:
            return
        sc = cell if test else self.stage_cell(cell)
        cam = self.stage_cell(cell) if test else cell   # stage_cell は向きの入れ替えなので、2 回でもとに戻る
        g = self.grid_det

        def go():
            if not test and cell is not None and g is not None and not g.occupied[cell] \
                    and self.zone_of(cell) == "monster" and cell not in self.tokens:
                return   # その間に取られた
            tg = targets if targets is not None else \
                [self.stage_cell(k) for k in cardfx.targets(self, d.get("tgt"), cam)] if cam is not None and g is not None else []
            key = cardfx.sound_key(fx)
            if key not in self.bank.sounds and isinstance(d.get("snd"), list):
                cardfx.render_sounds(self.bank, only=[fx])   # まだ作っていない（起動直後）: その場で作る
            if key in self.bank.sounds:
                self.bank.play(key)
            self.emit(type="stage", action="special", fx=fx, cell=sc, targets=tg, label=label)
            self._fx_pause_until = max(self._fx_pause_until, time.time() + d.get("dur", 3.0) + 0.2)   # 演出の絵をカードと間違えない
            if d.get("dice"):   # キャラクターが throw 秒にサイコロを投げる → 机の上を転がる → 出た目だけ強化・弱体化
                self._dice_card(fx, d, sc, cam, tg, test)
            if fx in self.TOKEN_FX and not test:
                nm, kind, at = self.TOKEN_FX[fx]   # 演出で羊・クリボーが出てくる所（at 秒）で、トークンを盤面に残す
                cams = [self.stage_cell(k) for k in tg]
                threading.Timer(at, lambda: self.token_spawn(nm, kind, cams)).start()
            if fx in self.TOKEN_KILL_FX and not test and self.tokens:
                kill = [k for k in (self.stage_cell(t) for t in tg) if k in self.tokens]
                if kill:
                    threading.Timer(d.get("dur", 3.0) - 0.6, lambda: self.token_remove(kill, fx=True)).start()
            # 映したボタン（ライフ・サイコロ）も見ない: 盤面が暗く・白くなる、揺れる光をボタンを押したと間違えない
            self._touch_pause_until = max(self._touch_pause_until, time.time() + d.get("dur", 3.0) + 0.3)

        threading.Timer(delay, go).start() if delay > 0 else go()
        if d.get("also"):   # 一緒に重ねる演出（専用の演出に表の演出を足す: ブラック・マジシャン・ガール）
            self._special_fx(d["also"], cell, delay=delay, test=test, targets=targets)
        if not test:
            self._fx_pause_until = max(self._fx_pause_until, time.time() + delay + d.get("dur", 3.0) + 0.2)

    def _dice_card(self, fx: str, d: dict, sc, cam, tg: list[int], test: bool) -> None:
        th = next((p.get("throw", 0.9) for _, n, p in d.get("fx", []) if n == "dicer"), 0.9)
        result = self._rng.randint(1, 6)
        up = d.get("tgt", "").startswith("own")
        player = self._owner(cam) - 1 if cam is not None else 0

        def throw():
            self.emit(type="roll", color=("red" if "skull" in fx else "blue"), kind="dice", result=result, text=f"サイコロ: {result}", player=player,
                      **{"from": "cell"}, cell=sc, scale=0.8)
            if "dice" in self.bank.sounds:
                self.bank.play("dice")
            self._fx_pause_until = max(self._fx_pause_until, time.time() + 4.8)

        def apply():
            dv = result * 100 * (1 if up else -1)
            self.emit(type="info", text=f"{'天使' if up else '悪魔'}のサイコロ: {result} → 攻守 {dv:+d}")
            cams = [self.stage_cell(k) for k in tg]
            if test or cam is None:
                for k in cams:
                    self._special_fx("buff_up" if up else "buff_down", k, targets=[], label=f"{dv:+d}")
                return
            self.battle.dice_buff(cam, self.grid_det.names[cam] or fx, cams, dv)

        threading.Timer(th, throw).start()
        threading.Timer(th + 2.0, apply).start()

    def draw_fx(self, cell: int | None) -> None:
        """ドローの演出: デッキから光るカードが持ち主の手元へ飛び、「ドロー！」。音は draw。"""
        self.bank.play("draw")
        self.emit(type="stage", action="draw", cell=self.stage_cell(cell) if cell is not None else None)
        self._fx_pause_until = max(self._fx_pause_until, time.time() + 1.8)   # 演出の絵をカードと間違えない

    def pos_fx(self, cell: int, defense: bool) -> None:
        """表示形式を変えた（攻撃表示 ⇄ 守備表示）演出: 召喚より軽め。剣・盾と「攻撃表示へ」「守備表示へ」、短い音。"""
        self.bank.play("pos_def" if defense else "pos_atk")
        self.emit(type="stage", action="pos_change", cell=self.stage_cell(cell), pos="defense" if defense else "attack")
        self._fx_pause_until = max(self._fx_pause_until, time.time() + 2.3)   # 剣・盾の絵をカードと間違えない

    def grave_fx(self, cell: int | None) -> None:
        """カードが墓地へ送られた演出: 墓地のマスから魂が昇り、紫の炎・「墓地へ」、鐘と風の音。"""
        self.bank.play("grave")
        self.emit(type="stage", action="grave", cell=self.stage_cell(cell) if cell is not None else None)
        self._fx_pause_until = max(self._fx_pause_until, time.time() + 2.6)   # 演出の絵をカードと間違えない

    def is_summon_cell(self, cell: int) -> bool:
        """召喚の演出（効果音・エフェクト・読み上げ）を出すマスか。モンスターゾーン = 外周を除いた真ん中のマス
        （7×4 なら真ん中2列×5マスの10マス）。外周（魔法・罠、墓地、デッキなど）では演出しない。"""
        g = self.grid_det
        if g is None:
            return True
        R, C = g.model.rows, g.model.cols
        r, c = divmod(int(cell), C)
        if R < 3 or C < 3:
            return True
        return 0 < r < R - 1 and 0 < c < C - 1

    def teach_type(self, ctype: str) -> dict:
        """いま切り出したカードの枠の色を、その種類の見本として覚える（見分けを間違えた時に教える）。"""
        if ctype not in TYPE_LABELS:
            raise ValueError("種類が正しくありません")
        with self.lock:
            warp = self.last_warp
        if warp is None:
            raise ValueError("まだカードが切り出されていません。カードを置いてください")
        a, b = frame_color(warp)
        with self.lock:
            samples = list(self.config.get("type_samples") or [])
        samples.append([ctype, a, b])
        self.update_config({"type_samples": samples[-60:]})
        with self.lock:
            CardLibrary.type_samples = samples[-60:]
            self.library.reload()      # 登録カードの種類も見分け直す
        self.emit(type="info", text=f"この色を「{TYPE_LABELS[ctype]}」として覚えました（a={a}, b={b}）")
        return {"type": ctype, "ab": [a, b]}

    def zone_of(self, cell: int) -> str:
        """マスの役割（ステージ側の並びで決める。7×4 の遊戯王の盤面）:
        monster（真ん中の10マス）/ st（魔法・罠ゾーン）/ field（フィールドゾーン）/ gy（墓地）/ deck（デッキ）/ extra（融合デッキ）。
        プレイヤーは長い辺で向かい合い、それぞれから見てモンスターの列の左端がフィールド、右端が墓地。"""
        g = self.grid_det
        if g is None:
            return "monster"
        R, C = g.model.rows, g.model.cols
        r, c = divmod(int(self.stage_cell(cell)), C)
        inner_c = 0 < c < C - 1
        if R != 4 or C < 3:
            return "monster" if self.is_summon_cell(cell) else "other"
        if r in (1, 2):
            if inner_c:
                return "monster"
            return "gy" if (r, c) in ((1, 0), (2, C - 1)) else "field"
        if inner_c:
            return "st"
        return "extra" if (r, c) in ((0, C - 1), (R - 1, 0)) else "deck"

    def stage_cell(self, cell: int | None) -> int | None:
        """カメラ側のマス番号 → ステージ（プロジェクター）側のマス番号。カメラが向かい側から撮っていると逆さになる。"""
        g = self.grid_det
        if cell is None or g is None:
            return cell
        R, C = g.model.rows, g.model.cols
        r, c = divmod(int(cell), C)
        flip = self.config.get("grid_flip") or ""
        if flip in ("rot180", "flipV"):
            r = R - 1 - r
        if flip in ("rot180", "flipH"):
            c = C - 1 - c
        return r * C + c

    def _detect_flip(self) -> str | None:
        """ステージの左上のマスを黒く塗って、カメラ側のどのマスが暗くなったかで向きを調べる。"""
        det, H = self.grid_det, self.grid_H
        if det is None or H is None or self.clients("stage") == 0 or not self.config.get("proj_grid"):
            self.flip_note = "ステージが開いていないか、マス目を映していません"
            return None
        R, C = det.model.rows, det.model.cols
        self._grid_pause = True
        try:
            base = det.rectify(self.frame, H)
            self.emit(type="stage", action="grid_mark", cell=0)
            time.sleep(1.2)   # ステージが描き直して、カメラに写るまで
            marked = det.rectify(self.frame, H)
        finally:
            self.emit(type="stage", action="grid_mark", cell=None)
            time.sleep(0.8)
            det.last = None   # 目印の前後の画像で「置いた」と判定しないよう、比べ直しから始める
            self._grid_pause = False
        d = det._diff(marked, base)
        corners = {0: "", C - 1: "flipH", (R - 1) * C: "flipV", R * C - 1: "rot180"}
        fr = {k: det._frac(d, k) for k in range(R * C)}
        best = max(fr, key=fr.get)
        self.flip_note = f"いちばん変わったマス {det.model.name(best)}（{fr[best]:.2f}）"
        if best not in corners or fr[best] < 0.3:
            return None
        return corners[best]

    def test_summon(self, name: str | None = None, cell: int | None = None, ctype: str = MONSTER,
                    defense: bool | None = None) -> dict:
        """演出のテスト（カードを置かなくても、効果音・エフェクト・読み上げを試せる）。"""
        if cell is None:
            g = self.grid_det
            total = g.model.rows * g.model.cols if g else 28
            cell = random.choice([k for k in range(total) if self.is_summon_cell(k)] or [0])
        if name is None:
            cards = [c["name"] for c in self.cards() if c["name"] != "_back"]
            name = random.choice(cards) if cards else None
        if defense is None:
            defense = random.random() < 0.5
        mkind = None
        if ctype == "ritual":   # 儀式召喚を試す（ctype "ritual"）
            ctype, mkind = MONSTER, "儀式"
        fusion = ctype == "fusion"   # 融合召喚を試す（ctype "fusion"）
        if fusion:
            ctype = MONSTER
            if name is None or self.library.fusion_of(name) is False:
                fs = [c["name"] for c in self.cards() if self.library.fusion_of(c["name"])]
                name = random.choice(fs) if fs else name
        self.summon_fx(name, cell, play_sound=True, ctype=ctype, defense=defense, fusion=fusion,
                       mkind=mkind or ("融合" if fusion else None))
        return {"name": label(name) if name else "", "cell": cell}

    # ---- ライフポイント --------------------------------------------------------------------
    def lp_state(self) -> dict:
        with self.lock:
            return {"lp": list(self.lp), "names": list(self.config["player_names"]),
                    "start": int(self.config["lp_start"]), "can_undo": bool(self._lp_undo)}

    def _lp_emit(self, text: str, player: int | None = None, delta: int = 0) -> None:
        self.emit(type="lp", text=text, player=player, delta=delta, **self.lp_state())
        try:   # ライフで出す・消すボタン（デビル・フランケンの起動効果）を出し直す
            self.battle.refresh()
        except Exception:
            pass

    def lp_change(self, player: int, delta: int) -> None:
        if player not in (0, 1) or delta == 0:
            raise ValueError("bad lp change")
        with self.lock:
            self._lp_undo.append(list(self.lp))
            del self._lp_undo[:-50]
            before = self.lp[player]
            self.lp[player] = max(0, self.lp[player] + int(delta))
            name, now = self.config["player_names"][player], self.lp[player]
            winner = self.config["player_names"][1 - player]
        sign = "−" if delta < 0 else "＋"
        self._lp_emit(f"{name} {sign}{abs(delta)} → {now}", player, delta)
        # 効果音: assets/sounds/lp-down.*, lp-up.*, lp-zero.* があればそれ、無ければ組み込みの音を
        # カウントアニメーションと同じ長さで作って鳴らす（連打したら前の音は短く消して入れ替える）
        sound = "lp-zero" if now == 0 else "lp-down" if delta < 0 else "lp-up"
        if sound == "lp-zero" and sound not in self.bank.sounds and "lp-down" in self.bank.sounds:
            sound = "lp-down"   # 0 になる時の音を差し替えていなければ、差し替えた減る音を使う（組み込みの音に戻らない）
        loop = self._lp_loop(sound) if sound in self.bank.sounds else None
        if loop:
            # 差し替えた音に刻みの区間の指定（assets/sounds/<名前>.loop.json）があれば、刻みを繰り返して
            # 数字が動く時間（lp_count_duration）に合わせる。たくさん減る時も少し減る時も、締めの音と数字の止まりが揃う
            from .audio import fit_count_sound
            self.bank.play_data(sound, fit_count_sound(self.bank.sounds[sound], lp_count_duration(delta), *loop),
                                channel="lp")
        elif sound in self.bank.sounds:
            self.bank.play(sound, channel="lp", fade_ms=60)
        else:
            self.bank.play_data(sound, make_lp_sound(delta, zero=now == 0), channel="lp")
        if now == 0 and before > 0:
            self.pinch_stop()
            self.duel_end(winner, name, delay=lp_count_duration(delta) + 0.9)
        else:
            limit = int(self.config.get("pinch_lp") or 0)
            if limit and 0 < now <= limit < before and not self._pinch_on:
                self.pinch_start(name, delay=lp_count_duration(delta))

    def _play_place_sound(self, cell: int | None):
        """マスにカードを置いた瞬間の音。モンスターゾーンは召喚の音（assets/sounds/summon.*）、
        それ以外（魔法・罠・フィールド）と summon が無い時は短い検知音 detect。"""
        if cell is not None and self.zone_of(cell) == "monster" and "summon" in self.bank.sounds:
            return self.bank.play("summon", channel="summon")
        return self.bank.play("detect")

    def _lp_loop(self, sound: str) -> tuple[float, float, float] | None:
        """assets/sounds/<sound>.loop.json: {"start": 刻みの始まり秒, "end": 締めの始まり秒, "period": 刻み1つの秒}"""
        p = self.assets / "sounds" / f"{sound}.loop.json"
        try:
            d = json.loads(p.read_text())
            return float(d["start"]), float(d["end"]), float(d["period"])
        except Exception:
            return None

    @staticmethod
    def youtube_id(url: str) -> tuple[str, int]:
        """YouTube の URL → (動画 ID, 開始秒)。t=1356s / t=22m36s / start=… に対応。"""
        import re
        from urllib.parse import parse_qs, urlparse
        u = urlparse(url.strip())
        q = parse_qs(u.query)
        vid = (q.get("v") or [""])[0]
        if not vid and u.netloc.endswith("youtu.be"):
            vid = u.path.strip("/")
        t = (q.get("t") or q.get("start") or ["0"])[0]
        m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?", t)
        sec = sum(int(g or 0) * k for g, k in zip(m.groups(), (3600, 60, 1))) if m else 0
        return vid, sec

    def pinch_start(self, who: str = "", delay: float = 0.0) -> None:
        """ピンチの曲を流す。いま流れている BGM は止める。
        assets/sounds/pinch.*（自分で用意した音声ファイル）があればそれを再生し、無ければ pinch_url の YouTube を開く。"""
        pk = self.music_key("pinch")
        if pk:
            self._pinch_on = True
            if self.bank.playing(BGM) == pk:   # 同じ曲（切り札の曲など）が流れていればそのまま
                self.emit(type="info", text=f"ピンチ！ {who} のライフが {self.config.get('pinch_lp')} 以下")
                return
            def play_local():
                time.sleep(delay)
                if not self._pinch_on:
                    return
                if self.bank.playing(BGM) == pk:
                    return
                self.bank.stop(BGM)
                self._play_loop(pk)   # 前奏から流し、終わったら繰り返しの頭へ戻る
                self.emit(type="info", text=f"ピンチ！ {who} のライフが {self.config.get('pinch_lp')} 以下（曲を流します）")
            threading.Thread(target=play_local, daemon=True).start()
            return
        vid, start = self.youtube_id(str(self.config.get("pinch_url") or ""))
        if not vid:
            return
        self._pinch_on = True

        def run():
            time.sleep(delay)
            if not self._pinch_on:
                return
            self.bank.stop(BGM)
            self._close_pinch_window()
            # この動画は埋め込み再生が許可されていないので、YouTube のページそのものを専用の Chrome で開く
            # （メインの画面の左下に小さく。プロジェクターには出さない）
            profile = self.assets / ".cache" / "pinch-chrome"
            profile.mkdir(parents=True, exist_ok=True)
            url = f"https://www.youtube.com/watch?v={vid}&t={start}s"
            subprocess.Popen([str(self.CHROME), f"--user-data-dir={profile}", "--no-first-run",
                              "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required",
                              f"--app={url}", "--window-position=0,600", "--window-size=480,300"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self.emit(type="info", text=f"ピンチ！ {who} のライフが {self.config.get('pinch_lp')} 以下（曲を流します）")
        threading.Thread(target=run, daemon=True).start()

    def _close_pinch_window(self) -> None:
        subprocess.run(["pkill", "-f", f"user-data-dir={self.assets / '.cache' / 'pinch-chrome'}"], check=False)

    def pinch_stop(self) -> None:
        if self._pinch_on:
            self._pinch_on = False
            if self.bank.playing(BGM) == self.music_key("pinch"):
                self.bank.stop(BGM)
            threading.Thread(target=self._close_pinch_window, daemon=True).start()

    DUEL_SONG_AT = 1.6   # 決着の一撃の後、勝者の光と曲・映像が始まるまで（stage.html duelEnd の song_at）

    def duel_end(self, winner: str, loser: str, delay: float = 0.0) -> None:
        """ライフが 0 になって決着: ライフの音が終わってから、ステージに決着の演出・ファンファーレ・読み上げ。"""
        def run():
            time.sleep(delay)
            with self.lock:
                if 0 not in self.lp:      # 待っている間に「1つ戻す」「リセット」された
                    return
            self._duel_overlay = True
            self.duel_phase = "end"
            names = list(self.config["player_names"])
            wp = names.index(winner) if winner in names else None
            # 決着の一撃（閃光・稲妻・魔法陣、音 duel_hit）→ SONG_AT 秒で勝者の光と曲・映像（stage.html duelEnd）
            self.emit(type="stage", action="duel_end", winner=winner, loser=loser, wp=wp, song_at=self.DUEL_SONG_AT)
            self.emit(type="info", text=f"決着！ {winner} の勝利")
            if "duel_hit" in self.bank.sounds:
                self.bank.play("duel_hit", channel="duel_hit")
            time.sleep(self.DUEL_SONG_AT)
            if self.duel_phase != "end":
                return   # 待っている間に「1つ戻す」「リセット」された
            ek = self.music_key("end")
            if ek:   # 決着の曲（既定は assets/videos/duel_end.* の曲。映像はステージで流す）
                self.bank.play(ek, channel=BGM)
            elif "win" in self.bank.sounds:
                self.bank.play("win", channel="bgm")
            else:
                self.bank.play_data("win", make_win_sound(), channel="bgm")
            self.speak(f"決着！ {winner}の勝利！", delay=0.3)
        threading.Thread(target=run, daemon=True).start()

    def lp_undo(self) -> None:
        with self.lock:
            if not self._lp_undo:
                raise ValueError("戻せる操作がありません")
            self.lp = self._lp_undo.pop()
        self._lp_emit("ライフを1つ前に戻しました")
        if 0 not in self.lp:
            self._duel_clear()
            if self.duel_phase == "end":
                self.duel_phase = "play"

    def lp_reset(self) -> None:
        with self.lock:
            self._lp_undo.append(list(self.lp))
            self.lp = [int(self.config["lp_start"])] * 2
        self._lp_emit(f"ライフをリセット（{self.lp[0]}）")
        self.pinch_stop()
        self.tokens_clear()
        self.gy_clear()
        self._duel_clear()
        if self.config.get("start_screen", True) and self.duel_phase != "idle":
            self.duel_idle()   # リセットはいつでも初期画面（「デュエル開始」）に戻る

    # ---- デュエルの開始（初期画面 → 「デュエル開始」→ 開始の演出 → 先攻を決めるコイン）--------------------
    START_FX_T = 3.4    # 開始の演出（DUEL START）の長さ。この後にコインを投げる
    START_TOTAL = 10.2  # 先攻の表示が消えるまで（その間はカードの検知・ボタンの押し判定を止める）

    def duel_state_emit(self) -> None:
        self.emit(type="stage", action="duel_idle", on=self.duel_phase == "idle",
                  names=list(self.config["player_names"]))

    def _battle_off(self) -> None:
        for p in (0, 1):
            if self.battle.mode[p] is not None:
                self.battle.mode[p] = None
        self.battle.pending = None
        self.battle.refresh()

    def duel_idle(self) -> None:
        """初期画面に戻す（盤面に「デュエル開始」を待つ画面、帯には「デュエル開始」のボタンだけ）。"""
        self.duel_phase = "idle"
        self._idle_since = time.time()
        self.tokens_clear()
        self.gy_clear()
        self._battle_off()
        self.lp_pending = [0, 0]
        self.emit(type="stage", action="lp_pending", pending=[0, 0])
        self.duel_state_emit()
        self.emit(type="info", text="初期画面に戻りました。「デュエル開始」を長押しすると始まります")

    def _title_hide(self, wait: bool = True) -> None:
        """初期画面の幕を外す（校正・絵柄の見本を撮る間。幕がかかったまま撮ると見本が壊れる）。戻すのは _title_restore。"""
        self._title_restore_at = None
        if self.duel_phase != "idle" or getattr(self, "_title_hidden", False):
            return
        self._title_hidden = True
        self.emit(type="stage", action="title_hide", on=True)
        if wait:
            time.sleep(1.0)   # 幕が消える（0.8 秒）まで

    def _title_restore(self, after: float) -> None:
        if getattr(self, "_title_hidden", False):
            self._title_restore_at = time.time() + after

    def _title_tick(self, now: float) -> None:
        """撮り直し（_theme_step）が済んでから幕を戻す。"""
        at = getattr(self, "_title_restore_at", None)
        if at is None or now < at or self._theme_recap is not None or self._grid_pause:
            return
        self._title_restore_at, self._title_hidden = None, False
        self._idle_since = now
        if self.duel_phase == "idle":
            self.emit(type="stage", action="title_hide", on=False)

    def _idle_decks(self, gs: dict, gdet: GridDetector, H, frame, now: float) -> None:
        """初期画面の間、デッキのマス（幕に穴を開けて盤面が見えている所）だけを 0.2 秒ごとに見て、デッキが置かれたら
        演出（stage deck_set）と音。同じ様子が 3 回続いて（手が動いていない）、肌の色が少ない時だけ決める。
        初期画面に入って最初の見立ては演出なし（前からあるデッキで鳴らさない）。"""
        st = gs.setdefault("idle_deck", {"t": 0.0, "seen": {}, "run": {}, "thumb": {}})
        if now - st["t"] < 0.2:
            return
        st["t"] = now
        if gdet.empty is None or getattr(self, "_idle_since", 0) > now - 1.2:
            return   # 幕が出て（0.8 秒で表れる）カメラに写るまで待つ
        canon = gdet.rectify(frame, H)
        d0 = gdet._diff(canon, gdet.empty)
        for k in range(len(gdet.box)):
            if self.zone_of(k) != "deck":
                continue
            x0, y0, x1, y1 = gdet.box[k]
            sub = canon[y0:y1, x0:x1]
            th = cv2.resize(sub, (16, 16), interpolation=cv2.INTER_AREA).astype(np.int16)
            prev = st["thumb"].get(k)
            st["thumb"][k] = th
            still = prev is not None and float(np.abs(th - prev).mean()) < 5
            present = not gdet._is_empty(canon, d0, k)
            if present and self._skin_frac(sub) > self.SKIN_MAX:
                still = False   # 手が乗っている
            r = st["run"].get(k)
            r = (present, r[1] + 1) if r and r[0] == present and still else (present, 1 if still else 0)
            st["run"][k] = r
            if r[1] < 3 or st["seen"].get(k) == present:
                continue
            first = k not in st["seen"]
            st["seen"][k] = present
            sc = self.stage_cell(k)
            if present and not first:
                self._deck_fx(sc)
            self.emit(type="stage", action="deck_ready", cell=sc, on=present, quiet=first)

    def _deck_fx(self, stage_cell: int) -> None:
        rows = self.grid_det.model.rows if self.grid_det is not None else 4
        cols = self.grid_det.model.cols if self.grid_det is not None else 7
        player = 1 if stage_cell // cols < rows / 2 else 0
        name = self.config["player_names"][player]
        self.emit(type="stage", action="deck_set", cell=stage_cell, player=player)
        if "deck_set" in self.bank.sounds:
            self.bank.play("deck_set")
        self.emit(type="info", text=f"{name} のデッキをセットしました")

    def duel_start(self, player: int = 0) -> dict:
        """デュエル開始: ライフを最初に戻し、開始の演出と曲（assets/sounds/duel_start.*）、先攻を決めるコイン
        （表 = プレイヤー1（手前）、裏 = プレイヤー2（奥）の先攻）。"""
        if self.duel_phase == "start":
            raise ValueError("開始の演出中です")
        with self.lock:
            self._lp_undo.append(list(self.lp))
            self.lp = [int(self.config["lp_start"])] * 2
        self.lp_pending = [0, 0]
        self.emit(type="stage", action="lp_pending", pending=[0, 0])
        self.pinch_stop()
        self._duel_clear()
        self._battle_off()
        self.tokens_clear()
        self.gy_clear()
        result = self._rng.choice(["表", "裏"])
        first = 0 if result == "表" else 1
        names = list(self.config["player_names"])
        now = time.time()
        self.duel_phase = "start"
        self._duel_recap_at = now + self.START_TOTAL + 0.6   # 開始の演出が消えたら、空のマスの見本を撮り直す
        self._fx_pause_until = max(self._fx_pause_until, now + self.START_TOTAL)
        self._touch_pause_until = max(self._touch_pause_until, now + self.START_TOTAL)
        self._lp_emit(f"デュエル開始（ライフ {self.lp[0]}）")
        self.emit(type="stage", action="duel_start", result=result, first=first, names=names,
                  coin_at=self.START_FX_T, total=self.START_TOTAL)
        sk = self.music_key("start")
        if sk:
            self.bank.play(sk, channel=BGM)
        if "coin" in self.bank.sounds:
            threading.Timer(self.START_FX_T + 0.2, lambda: self.bank.play("coin")).start()
        text = f"デュエル開始！ {names[first]} の先攻"

        def done():
            if self.duel_phase == "start":
                self.duel_phase = "play"
                self.duel_state_emit()
                self.emit(type="info", text=f"{names[first]} の先攻です")
        threading.Timer(self.START_TOTAL, done).start()
        self.emit(type="info", text=text)
        return {"result": result, "first": first, "first_name": names[first]}

    def _duel_clear(self) -> None:
        self.emit(type="stage", action="duel_end_clear")
        self.bank.stop("duel_hit", fade_ms=200)
        if self.bank.playing(BGM) in ("duel_end", "win", self.music_key("end")):
            self.bank.stop(BGM)
        if self._duel_overlay:
            self._duel_overlay = False
            self._fx_pause_until = time.time() + 1.0   # 演出が消えて、カメラに写るまで待つ

    def lp_names(self, names: list[str]) -> None:
        names = [str(n).strip()[:20] or f"プレイヤー{i + 1}" for i, n in enumerate(names[:2])]
        if len(names) != 2:
            raise ValueError("名前は2人分")
        self.update_config({"player_names": names})
        self._lp_emit("プレイヤー名を変更しました")

    # ---- サイコロ・コイン --------------------------------------------------------------------
    _rng = random.SystemRandom()

    def roll(self, kind: str, player: int = 0) -> dict:
        """kind = "dice"（1〜6）または "coin"（表/裏）。結果はステージにも通知する。
        マス目を映している時は、ステージで机の上を転がる（その間 4.8 秒はカードの検知を止める。転がる絵をカードと間違えないため）。"""
        if kind == "dice":
            result = self._rng.randint(1, 6)
            text = f"サイコロ: {result}"
        elif kind == "coin":
            result = self._rng.choice(["表", "裏"])
            text = f"コイン: {result}"
        else:
            raise ValueError("unknown roll")
        if self.config.get("proj_grid") and self.config.get("grid_on"):
            self._fx_pause_until = time.time() + 4.8
        self.emit(type="roll", kind=kind, result=result, text=text, player=int(player))
        if kind in self.bank.sounds:   # assets/sounds/dice.*, coin.* があれば鳴らす
            self.bank.play(kind)
        return {"kind": kind, "result": result}

    # ---- カード登録 ------------------------------------------------------------------------
    def cards(self) -> list[dict]:
        with self.lock:
            files: dict[str, list[str]] = {}
            for path in sorted(self.library.cards_dir.glob("*.png")):
                files.setdefault(path.stem.split("@")[0], []).append(path.name)
        out = []
        for name, fs in sorted(files.items()):
            out.append({"name": name, "label": label(name), "files": fs, "effect": self.effect_for(name)})
        return out

    def register_last(self, name: str) -> str:
        name = name.strip()
        if not name or "/" in name or "@" in name or name.startswith("."):
            raise ValueError("カード名に / や @ は使えません")
        with self.lock:
            if self.last_warp is None:
                raise ValueError("まだカードが切り出されていません。カードを置いてください")
            path = self.library.save_sample(name, self.last_warp)
            self._learn_card_size(self.last_long_px)
        self.emit(type="register", name=name, file=path.name)
        threading.Thread(target=lambda: [self._make_voice(v) for v in self._voice_variants(name)],
                         daemon=True).start()
        return path.name

    def _learn_card_size(self, long_px: float) -> None:
        """登録したカードの大きさを覚える（以後、大きさが極端に違う変化はカードとみなさない）。"""
        if long_px <= 0:
            return
        old = float(self.config.get("card_long_px") or 0)
        new = long_px if old <= 0 else 0.7 * old + 0.3 * long_px
        self.update_config({"card_long_px": round(new, 1)})

    def delete_card(self, name: str, file: str | None = None) -> None:
        with self.lock:
            for path in list(self.library.cards_dir.glob("*.png")):
                if (file and path.name == file) or (not file and path.stem.split("@")[0] == name):
                    path.unlink()
            self.library.reload()
        self.emit(type="info", text=f"{label(name)} の登録を削除しました" if not file else f"{file} を削除しました")

    # ---- マス目 ------------------------------------------------------------------------------
    def _load_grid(self, fw: int, fh: int) -> None:
        """config のマス目から検知器を作る（カメラ画像の大きさが分かってから）。"""
        with self.lock:
            g = self.config.get("grid")
        self.grid_det, self.grid_H = None, None
        if g:
            model = GridModel.from_json(g["model"])
            empty = cv2.imread(str(self.grid_path)) if self.grid_path.exists() else None
            self.grid_det = GridDetector(model, empty)
            if self.grid_blank_path.exists():
                self.grid_det.set_blank_ref(cv2.imread(str(self.grid_blank_path)))
                self._refresh_blank_ref()
            self.grid_H = np.diag([fw, fh, 1.0]) @ np.float64(g["H"])
        self._build_touch()
        self._emit_blank()
        self._grid_dirty = False

    def grid_calibrate(self, corners: list, long: int, short: int) -> dict:
        """外枠の四隅（画像全体比）から、マス目の位置を合わせて空のマス目を覚える。"""
        forced = getattr(self, "_lines_forced", False)
        self._title_hide()   # 初期画面でも校正できる（その間は幕を外す）
        self._calib_lines(True)
        try:
            return self._grid_calibrate(corners, long, short)
        finally:
            if not forced:
                self._calib_lines(False)
            self._title_restore(2.2)

    def _grid_calibrate(self, corners: list, long: int, short: int) -> dict:
        self._show_all_backgrounds()
        frame = self.frame
        if frame is None:
            raise ValueError("カメラの映像がありません")
        fh, fw = frame.shape[:2]
        pts = np.float32(corners).reshape(4, 2) * np.float32([fw, fh])
        rows, cols = sorted([int(short), int(long)])
        if rows < 1 or cols < 1 or rows * cols > 200:
            raise ValueError("マスの数が正しくありません")
        model, H, res = calibrate(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), pts, rows, cols)
        total = rows * cols
        if res.H is None or res.inliers < max(4, 0.4 * total):
            raise ValueError(f"マスが見つかりません（{res.inliers}/{total}）。四隅の順番・マスの数を確かめ、"
                             "マス目の上に物がない状態でやり直してください")
        if self.config.get("proj_grid"):
            # プロジェクターで映したマス目は線が完全に等間隔なので、全体を1つの射影変換で当てはめる
            # （手描き用の「交点ごとに測る」をやめる。色付きのマスや木目で外れた交点は RANSAC で捨てる）
            cam = _project(H, model.verts.reshape(-1, 2))
            uni = GridModel.uniform(model.rows, model.cols, *model.size)
            H2, inl = cv2.findHomography(uni.verts.reshape(-1, 2), cam, cv2.RANSAC, 4.0)
            if H2 is not None and inl is not None and inl.sum() >= 0.5 * len(cam):
                model, H = uni, H2
        det = GridDetector(model)
        det.set_empty(det.rectify(frame, H))
        self.grid_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(self.grid_path), det.empty)
        for f in self.grid_path.parent.glob("grid_empty.theme-*.png"):
            f.unlink()   # 校正し直すと位置が変わるので、絵柄ごとに取っておいた見本は使えない
        self._label_stale, self._stale_due, self._theme_recap = set(), {}, None
        Hn = np.diag([1 / fw, 1 / fh, 1.0]) @ H
        self.update_config({"grid": {"model": model.to_json(), "H": Hn.tolist()}, "grid_on": True,
                            "grid_size": [cols, rows]})
        with self.lock:
            self.grid_det, self.grid_H, self._grid_dirty = det, H, False
        self._build_touch()
        self.emit(type="info", text=f"マス目を設定しました（{rows}×{cols}、線を確認できたマス {res.inliers}/{total}）")
        return self._after_calibrate({"found": res.inliers, "total": total})

    def grid_auto(self, long: int, short: int) -> dict:
        """カメラ映像からマス目を自動で探して設定する（四隅のクリック不要）。"""
        self._title_hide()
        self._show_all_backgrounds()
        self._calib_lines(True)
        try:
            return self._grid_auto(long, short)
        finally:
            self._calib_lines(False)
            self._title_restore(2.2)

    def _grid_auto(self, long: int, short: int) -> dict:
        frame = self.frame
        if frame is None:
            raise ValueError("カメラの映像がありません")
        rows, cols = sorted([int(short), int(long)])
        pts = auto_corners(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), rows, cols)
        if pts is None:
            raise ValueError("マス目が見つかりません。マス目全体がカメラに写っているか確かめてください"
                             "（見つからないときは四隅をクリックして設定できます）")
        fh, fw = frame.shape[:2]
        return self.grid_calibrate((pts / np.float32([fw, fh])).tolist(), long, short)

    def _show_all_backgrounds(self) -> None:
        """校正の前に、白くしているマスの背景を全部戻して、ステージが描き直すのを待つ（いつもの見本を撮るため）。"""
        g = self.grid_det
        if g is not None and g.blank:
            for k in list(g.blank):
                g.set_blank(k, False)
            self._emit_blank()
            time.sleep(1.2)

    def touch_buttons(self) -> list[dict]:
        g = self.grid_det
        c = self.config
        if g is None or not c.get("proj_grid") or not c.get("touch_buttons", True):
            return []
        return list(self._touch_btns)

    def set_touch_layout(self, buttons: list) -> None:
        btns = []
        for b in buttons or []:
            r = [float(v) for v in b["rect"]]
            if len(r) == 4 and int(b["player"]) in (0, 1, 2):   # 2 = 2人で使う（サイコロ・コイン）
                btns.append({"id": str(b["id"]), "player": int(b["player"]), "act": str(b["act"]),
                             "label": str(b.get("label", "")), "rect": r, "hold": float(b.get("hold") or 0),
                             "ng": str(b.get("ng") or "")})
        if btns != self._touch_btns:
            self._touch_btns = btns
            self._build_touch()
            # ボタンの並びが変わった（バトルの攻撃・攻撃先のボタンなど）: 押した指がどくまで待ってから見本を撮る
            # （指が乗ったまま見本にすると、指をどけた時に「押した」と間違える）
            self._touch_pause_until = max(self._touch_pause_until, time.time() + 1.2)

    def _build_touch(self) -> None:
        """映したボタン（ステージのマス目の単位）を、カメラ画像の四隅にして TouchPads を作る。"""
        g, H = self.grid_det, self.grid_H
        buttons = self.touch_buttons()
        if not buttons or H is None:
            self.touch = None
            return
        R, C = g.model.rows, g.model.cols
        sx, sy = g.model.size[0] / C, g.model.size[1] / R
        flip = str(self.config.get("grid_flip") or "")
        def cam(x, y):
            if flip in ("rot180", "flipH"):
                x = C - x
            if flip in ("rot180", "flipV"):
                y = R - y
            return [x * sx, y * sy]
        quads, guards = [], []
        to_cam = lambda x0, y0, x1, y1: _project(H, np.float32([cam(x0, y0), cam(x1, y0), cam(x1, y1), cam(x0, y1)]))
        for b in buttons:
            x0, y0, x1, y1 = b["rect"]
            quads.append(to_cam(x0, y0, x1, y1))
            # ガード: ボタンのすぐ盤面側（帯とマス目の間〜外側のマスの端）。腕が通るとここも隠れる
            if b.get("ng") == "far":   # 設定の画面の選ぶボタン: 押す人から見て奥側がガード（もっと奥のボタンへ伸ばした腕を無視）
                if b["player"] == 1:
                    guards.append(to_cam(x0, y1 + 0.05, x1, y1 + 0.25))
                else:
                    guards.append(to_cam(x0, y0 - 0.25, x1, y0 - 0.05))
            elif b.get("ng"):      # 設定の画面の奥の端（戻る・閉じる）: 腕のガードはなし（誰も触らない余白の隅を見る）
                guards.append(to_cam(-0.6, -0.4, -0.5, -0.3))
            elif x0 >= C - 0.01:     # マス目の右の余白（2人で使うボタン）: 盤面側は左
                guards.append(to_cam(x0 - 0.3, y0, x0 - 0.05, y1))
            elif x1 <= 0.01:       # 左の余白
                guards.append(to_cam(x1 + 0.05, y0, x1 + 0.3, y1))
            elif (y0 + y1) / 2 > R / 2:
                guards.append(to_cam(x0, y0 - 0.3, x1, y0 - 0.05))
            else:
                guards.append(to_cam(x0, y1 + 0.05, x1, y1 + 0.3))
        self.touch = TouchPads(buttons, quads, guards)

    LP_PENDING_TIMEOUT = 20.0

    def _on_touch(self, b: dict) -> None:
        p, act = b["player"], b["act"]
        self.bank.play("touch")
        self.emit(type="stage", action="touch", id=b["id"])
        if act == "duel_start":
            try:
                self.duel_start(p)
            except ValueError as e:
                self.emit(type="info", text=str(e))
            return
        if act == "settings":   # 帯の「設定」（歯車）: 盤面全体に設定の画面（背景・BGM。battle.py の setmode）
            act = "b:S"
        if act == "tools":      # 帯の「ツール」（道具箱）: ライフ増減・サイコロ・コイン（battle.py の toolmode）
            act = "b:T"
        if act == "life":   # 帯の「ライフ」: 数字・対象・− / ＋ の入力へ（battle.py の life モード）
            act = "b:L"
        if act == "battle" or act.startswith("b:"):
            try:
                self.battle.press(p, "start" if act == "battle" else act[2:])
            except ValueError as e:
                self.emit(type="info", text=str(e))
            return
        if act.startswith("+"):
            self.lp_pending[p] = min(99999, self.lp_pending[p] + int(act[1:]))
            self._lp_pend_t[p] = time.time()   # 最後に数字を足した時刻（20 秒 − / ＋ されなければ取り消す）
        elif act in ("minus", "plus"):
            amount, self.lp_pending[p] = self.lp_pending[p], 0
            if amount:
                self.lp_change(p, -amount if act == "minus" else amount)
        elif act == "clear":
            self.lp_pending[p] = 0
        elif act in ("dice", "coin"):
            self.roll(act, player=p)
            return
        elif act == "theme":
            self.set_board_theme(None)
            return
        elif act == "music_stop":   # ステージの左の余白のボタン: 流れている音楽（BGM・ピンチ・決着の曲と映像）を止める
            self.stop_effects()
            self.emit(type="info", text="音楽を止めました")
            return
        elif act == "reset":
            self.lp_pending = [0, 0]
            self.lp_reset()
        self.emit(type="stage", action="lp_pending", pending=list(self.lp_pending))

    def _blank_cells(self) -> list[int]:
        """カードを置いたら背景を消して白くするマス（カメラ側の番号）: すべてのマス。"""
        g = self.grid_det
        if g is None:
            return []
        return list(range(g.model.rows * g.model.cols))

    def _emit_blank(self) -> None:
        g = self.grid_det
        cells = sorted(self.stage_cell(k) for k in g.blank) if g is not None else []
        shapes = {str(self.stage_cell(k)): v for k, v in self._spot_shape.items() if g is not None and k in g.blank}
        self.emit(type="stage", action="cell_blank", cells=cells, shapes=shapes)

    def _diag(self, k: int | None, reset: bool = False, **kw) -> None:
        """マス k の判定結果を記録する（確かめる画面 /cells 用）。"""
        if k is None:
            return
        with self.lock:
            d = {} if reset else dict(self.cell_diag.get(k, {}))
            d.update(kw)
            d["t"] = time.strftime("%H:%M:%S")
            self.cell_diag[k] = d

    def cells(self) -> dict:
        """マスごとの今の状態と、最後の判定の途中経過。"""
        g = self.grid_det
        if g is None:
            return {"rows": 0, "cols": 0, "cells": []}
        m = g.model
        zl = {"monster": "モンスター", "st": "魔法・罠", "field": "フィールド", "gy": "墓地", "deck": "デッキ", "extra": "融合デッキ"}
        with self.lock:
            diag = {k: dict(v) for k, v in self.cell_diag.items()}
        out = []
        for k in range(len(g.occupied)):
            shot = self.cell_shots.get(k) if g.occupied[k] else None
            out.append({"cell": k, "name": m.name(k), "zone": zl.get(self.zone_of(k), self.zone_of(k)),
                        "occupied": bool(g.occupied[k]), "blank": k in g.blank,
                        "card": label(g.names[k]) if g.names[k] else None, "card_id": g.names[k],
                        "card_file": self.library.file_of(g.names[k]) if g.names[k] else None,
                        "shot": f"{self._boot}-{shot['seq']}" if shot else None,
                        "face_up": bool(shot) and g.names[k] != "_back", "diag": diag.get(k, {}),
                        "token": dict(self.tokens[k]) if k in self.tokens else None})
        return {"rows": m.rows, "cols": m.cols, "cells": out}

    def _probe(self, gs: dict, gdet, events, t: float) -> None:
        """背景の絵・色の上に置いたカードは、色が近いと形が崩れて「見送り」になる。
        静かなまま 2 回続けて見送ったマスは、試しに背景を消して（白くして）次の見直しで比べ直す。
        白い上でもカードの形でなければ背景を戻し、10 秒は試さない。"""
        probe = gs.setdefault("probe", {})       # マス → (状態, 時刻)。状態: 回数 / "on" / "off"
        ign = {e.cell for e in events if e.kind == "ignored"}
        for k, (st, t0) in list(probe.items()):
            if st == "on":
                if gdet.occupied[k]:
                    del probe[k]                 # カードだった（召喚・認識は placed の流れで済んでいる）
                elif t - t0 > 1.0:
                    self._set_blank(k, False)    # 白くしてもカードではなかった
                    probe[k] = ("off", t)
            elif st == "off" and t - t0 > 10:
                del probe[k]
        for k in ign:
            if gdet.occupied[k] or k in gdet.blank or self.zone_of(k) is None:
                continue
            st, t0 = probe.get(k, (0, t))
            if st in ("on", "off"):
                continue
            if st + 1 >= 2:
                self._set_blank(k, True)
                probe[k] = ("on", t)
            else:
                probe[k] = (st + 1, t)
        for k in [k for k, (st, _) in probe.items() if isinstance(st, int) and k not in ign]:
            del probe[k]

    def _set_blank(self, k: int, on: bool) -> None:
        if on and self.zone_of(k) == "extra":
            return   # 融合デッキのマスは検知しない（渦がいつも回っている）
        if on and self.zone_of(k) == "gy":
            return   # 墓地はカードがあっても背景（暗い色とお墓）を残す。白くすると明るすぎて墓地らしくない
        g = self.grid_det
        if not on and k in self._spot_shape:
            self._spot_shape.pop(k, None)   # 次に置いた時は十字から
            self._spot_cap.pop(k, None)
            self._spot_patch.pop(k, None)
            self._spot_cell_ref(k)
        ok = g is not None and self.config.get("proj_grid") and g.set_blank(k, on)
        if ok:
            self._emit_blank()

    def _capture_blank(self) -> bool:
        """カードを置くマスの文字・色を全部消して映し、その様子を「白くした時の空のマス目」として覚える。"""
        det, H = self.grid_det, self.grid_H
        if det is None or H is None or self.clients("stage") == 0 or not self.config.get("proj_grid"):
            return False
        cells = self._blank_cells()
        self._grid_pause = True
        try:
            self.emit(type="stage", action="cell_blank", cells=sorted(self.stage_cell(k) for k in cells), full=True)
            time.sleep(1.2)   # ステージが描き直して、カメラに写るまで
            img = det.rectify(self.frame, H)
        finally:
            self.emit(type="stage", action="cell_blank", cells=[])
            time.sleep(0.8)
            det.last = None
            self._grid_pause = False
        det.set_blank_ref(img)
        cv2.imwrite(str(self.grid_blank_path), img)
        self._refresh_blank_ref()
        return True

    SPOT_THEMES = {"spot"}   # カードを置いたマスを全部ではなく、置き場（モンスターは十字）だけ白くする絵柄

    @staticmethod
    def _spot_mask(h: int, w: int, zone: str, shape: str = "x") -> np.ndarray:
        """絵柄「スポット」で白くする範囲（マスの中、stage.html spotBlankPath と同じ形）。カードの大きさ（縦はマスの
        9 割ほど）より少し広い四角。モンスターは向きが決まるまで縦と横の十字（shape "x"）、攻撃表示は縦（"v"）だけ、
        守備表示は横（"h"）だけ。狭すぎるとカードの端が暗い所にかかって背景と見分けられず、切り出しが欠けた。"""
        m = np.zeros((h, w), bool)
        cx, cy = w / 2, h / 2
        def box(bw, bh):
            m[max(0, int(cy - bh)):int(cy + bh), max(0, int(cx - bw)):int(cx + bw)] = True
        if zone != "monster" or shape in ("x", "v"):
            box(w * 0.40, h * 0.485)
        if zone == "monster" and shape in ("x", "h"):
            box(w * 0.485, h * 0.40)
        return m

    def _spot_on(self) -> bool:
        return (self.config.get("board_theme") or "classic") in self.SPOT_THEMES

    def _spot_cell_ref(self, k: int) -> None:
        """マス k の白くした時の見本を、今の形（_spot_shape）で作り直す。白くしていれば比べる見本も。"""
        det = self.grid_det
        if det is None or det.white_ref is None or det.empty_label is None or det.empty_blank is None \
                or det.empty_blank is det.white_ref:
            return
        x0, y0, x1, y1 = det.box[k]
        m = self._spot_mask(y1 - y0, x1 - x0, self.zone_of(k), self._spot_shape.get(k, "x"))
        patch = self._spot_patch.get(k) if k in self._spot_shape else None
        sub = (patch if patch is not None and patch.shape[:2] == m.shape else det.empty_label[y0:y1, x0:x1]).copy()
        sub[m] = det.white_ref[y0:y1, x0:x1][m]
        det.empty_blank[y0:y1, x0:x1] = sub
        if k in det.blank:
            det.empty[y0:y1, x0:x1] = sub

    def _spot_set(self, k: int, shape: str) -> None:
        """スポットのモンスターのマスの明るい形を変える（"x" 十字 / "v" 縦 / "h" 横）。描き直す間はそのマスを見ない。"""
        if self._spot_shape.get(k, "x") == shape:
            return
        self._spot_patch.pop(k, None)
        if shape == "x":
            self._spot_shape.pop(k, None)
            self._spot_cap.pop(k, None)
        else:
            self._spot_shape[k] = shape
            # 縦・横だけにすると十字の腕が暗くなり、空の見本（十字）と違う。描き直した後に、明るい範囲の外を撮って見本にする
            self._spot_cap[k] = time.time() + 0.7
        if not self._spot_on():
            return
        self._spot_cell_ref(k)
        self._fx_cells[k] = max(self._fx_cells.get(k, 0), time.time() + (1.0 if shape != "x" else 0.6))
        self._emit_blank()

    def _spot_sync(self, gs: dict, gdet: GridDetector, canon: np.ndarray) -> None:
        """止まっている時: 向きの決まったモンスターは、攻撃表示なら縦・守備表示なら横の範囲だけ明るく残す。"""
        if not self._spot_on():
            return
        now = time.time()
        for k, due in list(self._spot_cap.items()):
            if now < due:
                continue
            x0, y0, x1, y1 = gdet.box[k]
            self._spot_patch[k] = canon[y0:y1, x0:x1].copy()   # 明るい範囲の中（カード）は白い見本を使う
            del self._spot_cap[k]
            self._spot_cell_ref(k)
            self._fx_cells[k] = max(self._fx_cells.get(k, 0), now + 0.2)
        # 安全策: 縦・横に絞ったマスで、暗くした腕（もう片方の向きの置き場）が撮った見本と大きく違う＝カードの向きが
        # 変わって端が暗い所にかかっている（手の動きを拾えなかった時）→ 十字に戻す（向きの見直しは十字で）
        if now >= getattr(self, "_spot_chk_t", 0):
            self._spot_chk_t = now + 0.5
            for k, shp in list(self._spot_shape.items()):
                patch = self._spot_patch.get(k)
                if shp not in ("v", "h") or patch is None or self._fx_cells.get(k, 0) > now:
                    continue
                x0, y0, x1, y1 = gdet.box[k]
                cur = canon[y0:y1, x0:x1]
                if cur.shape != patch.shape:
                    continue
                h, w = cur.shape[:2]
                arm = self._spot_mask(h, w, "monster", "h" if shp == "v" else "v") & ~self._spot_mask(h, w, "monster", shp)
                if arm.sum() < 50:
                    continue
                diff = np.abs(cur.astype(np.int16) - patch.astype(np.int16)).max(axis=2)[arm]
                frac = float((diff > 40).mean())
                if frac > 0.25:
                    self._spot_set(k, "x")
                    self._spot_hold[k] = now + 2.5
                    self._diag(k, s7=f"暗くした所にカードがかかった（{frac:.0%}）→ 十字に戻す")
        pend = {p["cell"] for p in gs.get("pend") or []}
        for k in range(len(gdet.box)):
            if self.zone_of(k) != "monster" or k not in gdet.blank or k in pend or k not in self._pos:
                continue
            if self._spot_shape.get(k) == "x" and now < self._spot_hold.get(k, 0):
                continue   # 安全策で十字に戻した直後は、向きを見直すまで少し待つ
            self._spot_set(k, "h" if self._pos[k] else "v")

    def _spot_motion(self, gdet: GridDetector, d: np.ndarray, sc: float, thr: int) -> None:
        """動いている時: 手が入ったモンスターのマスは十字に戻す（向きを変えたカードの端が暗い所にかからないように）。"""
        if not self._spot_shape or not self._spot_on():
            return
        for k in list(self._spot_shape):
            x0, y0, x1, y1 = (int(v * sc) for v in gdet.box[k])
            if x1 > x0 and y1 > y0 and float((d[max(0, y0):y1, max(0, x0):x1] > thr).mean()) > 0.04:
                self._spot_set(k, "x")

    def _refresh_blank_ref(self) -> None:
        """白くしたマスを比べる見本を、今の絵柄に合わせる。スポットは置き場だけ白いので、今の絵柄の空の見本（empty_label）に
        全部白い見本（white_ref）を置き場の形で重ねて作る（撮り直さないので、カードが載っていても作れる）。"""
        det = self.grid_det
        if det is None or det.white_ref is None or det.empty_label is None or det.white_ref.shape != det.empty_label.shape:
            return
        if self._spot_on():
            det.use_blank_ref(det.empty_label.copy())
            for k in range(len(det.box)):
                self._spot_cell_ref(k)
        else:
            det.use_blank_ref(det.white_ref)

    def _after_calibrate(self, res: dict) -> dict:
        self.flip_note = ""
        flip = self._detect_flip()
        res["flip_note"] = self.flip_note
        if flip is None and self.flip_note:
            self.emit(type="info", text=f"マスの向きは調べられませんでした（{self.flip_note}）。前の設定のままにします")
        if flip is not None:
            self.update_config({"grid_flip": flip})
            res["flip"] = flip
            names = {"": "そのまま", "rot180": "逆さ（180°）", "flipH": "左右反転", "flipV": "上下反転"}
            self.emit(type="info", text=f"プロジェクターとカメラのマスの向きを合わせました（{names[flip]}）")
        if not self._capture_blank() and self.grid_blank_path.exists():
            self.grid_blank_path.unlink()   # 古いマス目の白い見本は使えない
        return res

    BOARD_THEMES = {"classic": "クラシック", "modern": "モダン", "duel": "デュエルフィールド", "spot": "スポット"}
    NO_LINE_THEMES = {"duel", "spot"}   # マス目の黒い線を描かない絵柄（校正の間だけ線を出す）

    def _calib_lines(self, on: bool) -> None:
        """線のない絵柄でも、校正（マス目の線をカメラで探す）の間だけ線を映す。終わったら消して、空のマス目を撮り直す。"""
        if not self._no_line(self.config.get("board_theme") or "classic"):
            return
        if on == getattr(self, "_lines_forced", False):
            return
        self._lines_forced = on
        self.emit(type="stage", action="calib_lines", on=on)
        if on:
            time.sleep(1.0)
        else:
            self._theme_recap = time.time() + 1.5
            self._fx_pause_until = max(self._fx_pause_until, time.time() + 1.9)

    def _theme_path(self, name: str):
        return self.grid_path.with_name(f"grid_empty.theme-{name.replace(':', '_').replace('/', '_')}.png")

    BG_EXT = (".png", ".jpg", ".jpeg", ".webp")

    def _no_line(self, theme: str) -> bool:
        return theme in self.NO_LINE_THEMES or theme.startswith("img:")   # 背景の画像も線を描かない

    def themes(self) -> list[tuple[str, str]]:
        """選べる背景: 作り付けの絵柄と、assets/backgrounds の画像（"img:<ファイル名>"、ステージは /bg/<ファイル名>）。"""
        d = self.assets / "backgrounds"
        imgs = sorted(p.name for p in d.glob("*") if p.suffix.lower() in self.BG_EXT) if d.exists() else []
        return list(self.BOARD_THEMES.items()) + [(f"img:{n}", n) for n in imgs]

    def theme_label(self, name: str) -> str:
        return self.BOARD_THEMES.get(name) or (name[4:] if name.startswith("img:") else name)

    def set_board_theme(self, name: str | None = None) -> str:
        """盤面の絵柄を変える（name = None なら次の絵柄）。マスの絵が変わるとカメラの「空のマス目」の見本が合わなくなるので、
        今の見本を絵柄ごとに取っておき、前に使った絵柄なら戻す。ステージが描き直した後、カードのない所を撮り直す
        （_theme_step）。カードがあって白くしているマスは、カードがどいて絵が戻った時に、そのマスだけ撮る。"""
        names = [k for k, _ in self.themes()]
        old = self.config.get("board_theme") or "classic"
        if name is None:
            name = names[(names.index(old) + 1) % len(names)] if old in names else names[0]
        if name not in names:
            raise ValueError(f"盤面の絵柄がありません: {name}")
        if name == old:
            return name
        det = self.grid_det
        with self.lock:
            if det is not None and det.empty_label is not None:
                cv2.imwrite(str(self._theme_path(old)), det.empty_label)
                cached = cv2.imread(str(self._theme_path(name))) if self._theme_path(name).exists() else None
                n = len(det.box)
                if cached is not None and cached.shape == det.empty_label.shape:
                    det.empty_label[:] = cached
                    bm = det._blank_mask()
                    det.empty[~bm] = cached[~bm]
                    self._label_stale = set()
                else:
                    self._label_stale = {k for k in range(n) if k in det.blank or det.occupied[k]}
                self._stale_due = {}
                self._theme_recap = time.time() + 1.5
                self._fx_pause_until = max(self._fx_pause_until, time.time() + 1.9)
        c = self.update_config({"board_theme": name})
        with self.lock:
            self._refresh_blank_ref()
        self.emit(type="stage", action="grid", **self.grid_look(c))
        self.emit(type="info", text=f"盤面を「{self.theme_label(name)}」にしました")
        return name

    def _duel_recap_step(self, gdet: GridDetector, H, frame, n_stage) -> None:
        """デュエル開始の演出が終わったら、空のマスの見本（空のマス目）をその時の明るさで撮り直す。
        撮るのは、カードがない・白くしていない・トークン／融合デッキでない、かつ明るさ・コントラストを合わせれば見本と一致する
        （GridDetector._is_empty）マスだけ。手・見落としたカードが乗っているマスは見本を変えない。"""
        due = getattr(self, "_duel_recap_at", None)
        if due is None or time.time() < due:
            return
        if self.duel_phase not in ("start", "play"):
            self._duel_recap_at = None
            return
        if not n_stage or gdet.empty_label is None or getattr(self, "_theme_recap", None) is not None:
            return
        self._duel_recap_at = None
        canon = gdet.rectify(frame, H)
        d_empty = gdet._diff(canon, gdet.empty)
        took, skipped = 0, 0
        bm = gdet._blank_mask()
        for k in range(len(gdet.box)):
            if k in gdet.blank or gdet.occupied[k] or k in self.tokens or self.zone_of(k) == "extra":
                continue
            if not gdet._is_empty(canon, d_empty, k):
                skipped += 1
                continue
            x0, y0, x1, y1 = gdet.box[k]
            gdet.empty_label[y0:y1, x0:x1] = canon[y0:y1, x0:x1]
            sel = ~bm[y0:y1, x0:x1]
            gdet.empty[y0:y1, x0:x1][sel] = canon[y0:y1, x0:x1][sel]
            if gdet.last is not None:
                gdet.last[y0:y1, x0:x1] = canon[y0:y1, x0:x1]
            took += 1
        if took:
            self._refresh_blank_ref()
            self._save_refs(gdet)
            cv2.imwrite(str(self._theme_path(self.config.get("board_theme") or "classic")), gdet.empty_label)
        self.emit(type="info", text=f"空のマスの見本を撮り直しました（{took} マス" + (f"、{skipped} マスは何か乗っていたので見送り" if skipped else "") + "）")

    def _theme_step(self, gdet: GridDetector, H, frame, n_stage) -> None:
        """絵柄を変えた後の撮り直し。_grid_step から毎フレーム呼ぶ（止めている間も）。"""
        now = time.time()
        due = getattr(self, "_theme_recap", None)
        stale = getattr(self, "_label_stale", set())
        if (due is None or now < due) and not stale:
            return
        if not n_stage or gdet.empty_label is None:
            return
        if self.duel_phase == "idle" and not getattr(self, "_title_hidden", False):
            if due is not None:   # 初期画面の幕を外してから撮る（幕が消えるまで待つ）。カードのどいたマスだけの撮り直しは、
                self._title_hide(wait=False)   # 幕がある間はしない（デュエルが始まってから）
                self._theme_recap = max(due, now + 1.2)
            return
        if getattr(self, "_title_hidden", False) and getattr(self, "_title_restore_at", None) is None:
            self._title_restore(0.5)
        canon = None
        if due is not None and now >= due:
            canon = gdet.rectify(frame, H)
            keep = np.zeros(canon.shape[:2], bool)   # カードのあるマス・白くしているマスは撮らない
            for k in range(len(gdet.box)):
                if k in gdet.blank or gdet.occupied[k] or k in stale:
                    x0, y0, x1, y1 = gdet.box[k]
                    keep[y0:y1, x0:x1] = True
            gdet.empty_label[~keep] = canon[~keep]
            bm = gdet._blank_mask()
            gdet.empty[~keep & ~bm] = canon[~keep & ~bm]
            if gdet.last is not None:
                gdet.last[~keep] = canon[~keep]
            self._theme_recap = None
            self._refresh_blank_ref()
            self._save_refs(gdet)
            cv2.imwrite(str(self._theme_path(self.config.get("board_theme") or "classic")), gdet.empty_label)
            if self.touch is not None:
                self.touch.reset()
        for k in list(stale):
            if k in gdet.blank or gdet.occupied[k]:
                self._stale_due.pop(k, None)
                continue
            if k not in self._stale_due:
                self._stale_due[k] = now + 1.2   # 絵が戻ってステージが描き直すのを待つ（その間このマスは見ない）
            elif now >= self._stale_due[k]:
                if canon is None:
                    canon = gdet.rectify(frame, H)
                x0, y0, x1, y1 = gdet.box[k]
                for ref in (gdet.empty_label, gdet.empty, gdet.last):
                    if ref is not None:
                        ref[y0:y1, x0:x1] = canon[y0:y1, x0:x1]
                stale.discard(k)
                del self._stale_due[k]
                self._refresh_blank_ref()
                self._save_refs(gdet)
                cv2.imwrite(str(self._theme_path(self.config.get("board_theme") or "classic")), gdet.empty_label)

    def set_proj_grid(self, show: bool | None = None, long: int | None = None, short: int | None = None,
                      square: bool | None = None, dark: bool | None = None, extra: bool | None = None,
                      lp: bool | None = None) -> None:
        """ステージ（プロジェクター）にマス目を映す/消す、マスの形・墓地の色を変える。"""
        patch = {}
        if show is not None:
            patch["proj_grid"] = bool(show)
        if long and short:
            patch["grid_size"] = [int(long), int(short)]
        if square is not None:
            patch["grid_square"] = bool(square)
        if dark is not None:
            patch["grid_dark"] = bool(dark)
        if extra is not None:
            patch["grid_extra"] = bool(extra)
        if lp is not None:
            patch["grid_lp"] = bool(lp)
        c = self.update_config(patch)
        self.emit(type="stage", action="grid", **self.grid_look(c))

    @staticmethod
    def grid_look(c: dict) -> dict:
        return {"show": c["proj_grid"], "size": c["grid_size"], "square": bool(c.get("grid_square")),
                "dark": bool(c.get("grid_dark", True)), "extra": bool(c.get("grid_extra", True)),
                "lp": bool(c.get("grid_lp", True)), "theme": c.get("board_theme") or "classic"}

    def grid_reset_empty(self) -> None:
        """今の様子を「空のマス目」として覚え直す（カードを全部どけてから）。"""
        self._show_all_backgrounds()
        frame, det, H = self.frame, self.grid_det, self.grid_H
        if frame is None or det is None:
            raise ValueError("先にマス目を設定してください")
        det.set_empty(det.rectify(frame, H))
        cv2.imwrite(str(self.grid_path), det.empty)
        self._emit_blank()
        if not self._capture_blank() and self.grid_blank_path.exists():
            self.grid_blank_path.unlink()
        self.emit(type="info", text="空のマス目を覚え直しました")

    def grid_clear(self) -> None:
        self.update_config({"grid": None, "grid_on": False})
        with self.lock:
            self.grid_det, self.grid_H = None, None
        self.emit(type="info", text="マス目を消しました")

    def grid_view(self) -> dict | None:
        """操作パネルの重ね描き用: 各マスの四隅（画像全体比）と、置かれているカード。"""
        det, H, frame = self.grid_det, self.grid_H, self.frame
        if det is None or H is None or frame is None:
            return None
        fh, fw = frame.shape[:2]
        m = det.model
        cells = _project(H, m.cells.reshape(-1, 2)).reshape(-1, 4, 2) / np.float32([fw, fh])
        return {"on": bool(self.config.get("grid_on")), "rows": m.rows, "cols": m.cols,
                "cells": cells.round(4).tolist(),
                "occupied": list(det.occupied), "names": [label(n) if n else "" for n in det.names]}

    # ---- メインループ -----------------------------------------------------------------------
    def _open_camera(self) -> Camera | None:
        c = self.config
        try:
            cam = Camera(int(c["device"]), int(c["width"]), int(c["height"]), int(c["fps"]))
        except RuntimeError as e:
            self.status.update(camera="error", error=str(e))
            self.emit(type="error", text=str(e))
            return None
        # 起動直後は露出が合わず真っ黒なので、1秒ほど読み捨てる
        seq, frame, t_end = 0, None, time.perf_counter() + 1.0
        while time.perf_counter() < t_end:
            frame, _, seq = cam.read(seq, timeout=3.0)
        if frame is None:
            cam.release()
            msg = f"カメラ {c['device']} から映像が来ません"
            self.status.update(camera="error", error=msg)
            self.emit(type="error", text=msg)
            return None
        self.status.update(camera="ok", error="", resolution=f"{frame.shape[1]}x{frame.shape[0]}")
        self.emit(type="info", text=f"カメラ {c['device']} を開きました（{frame.shape[1]}x{frame.shape[0]}）")
        return cam

    def _run(self) -> None:
        cam: Camera | None = None
        det: PlacementDetector | None = None
        seq = 0
        last_fire = -1e9
        pending: list = []        # 検知音の DAC 時刻待ち
        pending_bgm: list = []    # 認識ログのうち BGM の DAC 時刻待ち
        fps_t, fps_n = time.perf_counter(), 0
        retry_at = 0.0
        open_fails = 0
        last_new = time.perf_counter()   # 最後に新しいフレームが届いた時刻（カメラが止まったのを検知する）
        gstate = {"prev": None, "state": "IDLE", "still": 0, "moving": 0, "t_motion": 0.0, "t_last": 0.0}
        while self._running:
            if self._restart_camera:
                if cam:
                    cam.release()
                    cam = None
                if time.perf_counter() < retry_at:
                    time.sleep(0.1)
                    continue
                self._restart_camera = False
                self.status["camera"] = "starting"
                cam = self._open_camera()
                if cam is None:
                    self._restart_camera, retry_at = True, time.perf_counter() + 3.0
                    open_fails += 1
                    # スリープ明けなどで macOS のカメラがこのプロセスからだけ開けなくなることがある。
                    # 新しいプロセスなら開けるので、何度も失敗したらアプリごと起動し直す（1分に1回まで）
                    last_auto = float(os.environ.get("CARD_FX_AUTORESTART", "0") or 0)
                    if open_fails >= 3 and time.time() - last_auto > 60:
                        os.environ["CARD_FX_AUTORESTART"] = str(time.time())
                        self.emit(type="error", text="カメラを開けないので、アプリを再起動します…")
                        self.restart_requested.set()
                    continue
                open_fails = 0
                self._rebuild_detector = self._grid_dirty = True   # 解像度が変わってもマス目の位置を合わせ直す
                seq, last_new = 0, time.perf_counter()
            if self._rebuild_detector:
                with self.lock:
                    c = dict(self.config)
                min_area = float(c["min_area"])
                card_px = float(c.get("card_long_px") or 0)
                if card_px > 0:
                    # カードの大きさが分かっていれば、カード半枚分を「小さすぎ」の境目にする
                    fw, fh = (self.frame.shape[1], self.frame.shape[0]) if self.frame is not None \
                        else (int(c["width"]), int(c["height"]))
                    roi_area = c["roi"][2] * fw * c["roi"][3] * fh
                    min_area = 0.5 * card_px * card_px / 1.458 / max(1.0, roi_area)
                det = PlacementDetector(DetectorConfig(
                    settle_frames=int(c["settle_frames"]), pixel_thresh=int(c["pixel_thresh"]),
                    motion_ratio=float(c["motion_ratio"]), min_area_ratio=min_area,
                    max_area_ratio=float(c["max_area"])))
                self._rebuild_detector = False

            frame, t_frame, new_seq = cam.read(seq, timeout=1.0)
            if frame is None or new_seq == seq:
                if time.perf_counter() - last_new > 3.0:
                    # USB カメラが固まった・抜けた。表示を変えて、開き直す
                    msg = "カメラの映像が止まりました。つなぎ直しています…"
                    self.status.update(camera="error", error=msg, fps=0.0)
                    self.emit(type="error", text=msg)
                    self._restart_camera = True
                    # USB が一瞬切れてつながり直すと、このプロセスの中ではカメラの番号が入れ替わって
                    # Mac 内蔵カメラを開いてしまうことがある。新しいプロセスなら番号が元どおりなので、
                    # アプリごと起動し直す（1分に1回まで。それ以内ならこのまま開き直す）
                    last_auto = float(os.environ.get("CARD_FX_AUTORESTART", "0") or 0)
                    if time.time() - last_auto > 60:
                        os.environ["CARD_FX_AUTORESTART"] = str(time.time())
                        self.emit(type="error", text="カメラをつなぎ直すため、アプリを再起動します…")
                        self.restart_requested.set()
                continue
            seq, last_new = new_seq, time.perf_counter()
            self.frame, self.frame_seq = frame, self.frame_seq + 1
            fh, fw = frame.shape[:2]
            with self.lock:
                x, y, w, h = self.config["roi"]
                cooldown = float(self.config["cooldown"])
            rx, ry = int(x * fw), int(y * fh)
            rw, rh = max(8, int(w * fw)), max(8, int(h * fh))
            roi_img = frame[ry:ry + rh, rx:rx + rw]
            with self.lock:
                grid_on = bool(self.config.get("grid_on")) and self.config.get("grid") is not None
                if grid_on and self._grid_dirty:
                    self._load_grid(fw, fh)
                gdet, gH = self.grid_det, self.grid_H
            if grid_on and gdet is not None:
                last_fire = self._grid_step(gstate, gdet, gH, frame, t_frame, last_fire, cooldown, pending, pending_bgm)
                ev = None
                if self.touch is not None and not self._grid_pause and time.time() >= self._touch_pause_until:
                    for b in self.touch.step(frame, t_frame):
                        self._on_touch(b)
                    self.battle.tick()
                    for p_ in (0, 1):   # 入力した数値は、20 秒 − / ＋ されなければ自動で取り消す
                        if self.lp_pending[p_] and time.time() - self._lp_pend_t[p_] > self.LP_PENDING_TIMEOUT:
                            self.lp_pending[p_] = 0
                            self.emit(type="stage", action="lp_pending", pending=list(self.lp_pending))
                            self.battle.refresh()   # ライフの入力の − / ＋ を隠す
                    # 長押しのメーター: 変わった時だけステージへ（少しずつ溜まる様子）
                    for bid, v in self.touch.progress(t_frame).items():
                        pv = self._hold_shown.get(bid, 0.0)
                        if (v == 0) != (pv == 0) or abs(v - pv) >= 0.07 or (v >= 1 and pv < 1):
                            self._hold_shown[bid] = v
                            self.emit(type="stage", action="touch_hold", id=bid, p=round(v, 2))
            else:
                ev = det.update(roi_img, t_frame)

            if ev:
                quad = self._examine(ev, roi_img, det)
                if quad is not None and t_frame - last_fire >= cooldown:
                    rec = self.bank.play("detect")   # カードと確かめたら何より先に鳴らす
                    last_fire = t_frame
                    pending.append((ev, rec))
                    off, size = np.float32([rx, ry]), np.float32([fw, fh])
                    to_frame = lambda pts: (pts + off) / size
                    c = to_frame(quad.corners).mean(axis=0)
                    self._on_placed(ev, quad, roi_img, to_frame, self._zone_of(float(c[0]), float(c[1])), pending_bgm)

            for item in [p for p in pending if p[1].done.is_set()]:
                pending.remove(item)
                self._log_latency(*item)
            for item in [p for p in pending_bgm if p[1].done.is_set()]:
                pending_bgm.remove(item)
                ev_, rec, row = item
                row[10] = f"{(rec.t_dac - ev_.t_settle) * 1000:.1f}"
                self.rlog.writerow(row)
                self.rlog_file.flush()

            fps_n += 1
            if t_frame - fps_t >= 1.0:
                self.status["fps"] = round(fps_n / (t_frame - fps_t), 1)
                fps_t, fps_n = t_frame, 0
            if grid_on and gdet is not None:
                self.status.update(state=gstate["state"], motion=round(gstate.get("motion", 0.0) * 100, 2),
                                   change=0.0, reject="")
            else:
                self.status.update(state=det.state, motion=round(det.motion_value * 100, 2),
                                   change=round(det.change_value * 100, 2), reject=det.last_reject)
        if cam:
            cam.release()

    BACK_MIN = 0.07   # デッキのマスの外に出た「暗い塊」の大きさ（マスの面積比）。手だけは 0.05 以下、引いたカードは 0.09〜0.18

    def _back_region(self, gdet: GridDetector, k: int, shape):
        """デッキのマス k の周り（0.7 マス。ライフの帯・余白も含む: 引いたカードは手前の帯の方へ出ていく）。"""
        x0, y0, x1, y1 = gdet.box[k]
        m = int(gdet.model.cell_side * 0.7)
        return (max(0, x0 - m), max(0, y0 - m), min(shape[1], x1 + m), min(shape[0], y1 + m))

    def _watch_back(self, gs: dict, gdet: GridDetector, canon: np.ndarray, decks: list, moving: bool, t: float) -> None:
        """ドローの判定用: デッキのマスの外（周り）に、静かな時より急に暗くなった幅のある塊（カードの裏面）が出たか。
        引いたカードの裏面は、下の盤面の色を受けて青にも茶色にも写るので、色ではなく暗さで見る。
        手は映像をそのまま映して明るく、指のすき間の細い影しか出ないので、幅の細い塊は数えない。"""
        if not moving and gs["state"] == "IDLE":
            if t - self._back_base_t >= 0.5:   # 静かな時の明るさを見本にする
                self._back_base_t = t
                for k in decks:
                    reg = self._back_region(gdet, k, canon.shape)
                    rx0, ry0, rx1, ry1 = reg
                    v = cv2.cvtColor(canon[ry0:ry1, rx0:rx1], cv2.COLOR_BGR2HSV)[..., 2].astype(np.float32)
                    self._back_base[k] = (reg, v)
            return
        side = gdet.model.cell_side
        for k in decks:
            base = self._back_base.get(k)
            if base is None:
                continue
            (rx0, ry0, rx1, ry1), bv = base
            v = cv2.cvtColor(canon[ry0:ry1, rx0:rx1], cv2.COLOR_BGR2HSV)[..., 2].astype(np.float32)
            if v.shape != bv.shape:
                continue
            m = ((v < bv * 0.6) & (v < 110)).astype(np.uint8) * 255
            m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
            x0, y0, x1, y1 = gdet.box[k]
            m[max(0, y0 - ry0):max(0, y1 - ry0), max(0, x0 - rx0):max(0, x1 - rx0)] = 0   # デッキのマスの中は見ない
            n, _, st, _ = cv2.connectedComponentsWithStats(m)
            big = 0
            for j in range(1, n):
                if min(st[j, cv2.CC_STAT_WIDTH], st[j, cv2.CC_STAT_HEIGHT]) >= 0.15 * side:   # 細い影は数えない
                    big = max(big, int(st[j, cv2.CC_STAT_AREA]))
            frac = big / float((x1 - x0) * (y1 - y0))
            bs = gs.setdefault("back", {})
            bs[k] = max(bs.get(k, 0.0), frac)
            gs.setdefault("back_last", {})[k] = frac   # いちばん新しい様子（止まった時に暗い塊が残っているか）

    def _check_draw(self, gs: dict, gdet: GridDetector, had: list, canon: np.ndarray, t: float, events=None) -> None:
        """デッキのマスに手が入り、手がなくなった時にドローとみなして効果音。
        止まった時にデッキのマスが前の様子（gdet.last）と大きく違う = まだ手が乗っている → 鳴らさずに待つ。
        前の様子に戻っていて（一番上の1枚が減っただけ）、その前に手が動いていた → ドロー。"""
        moved = {k for k, v in (gs.get("deck") or {}).items() if v >= 0.12}
        spans = gs.get("deck_t") or {}
        backs = gs.get("back") or {}
        back_last = gs.get("back_last") or {}
        gs["deck"], gs["deck_t"], gs["back"], gs["back_last"] = {}, {}, {}, {}
        # デッキが置かれてからの時刻（置いた直後・置き直した直後の手の動きはドローにしない）
        for k in range(len(gdet.box)):
            if self.zone_of(k) == "deck":
                if not gdet.occupied[k]:
                    self._deck_since.pop(k, None)
                elif not had[k] or k not in self._deck_since:
                    self._deck_since[k] = t
        if not moved and not self._hand_on_deck:
            return
        d_last = gdet._diff(canon, gdet.last) if gdet.last is not None else None
        for k in range(len(gdet.box)):
            if self.zone_of(k) != "deck" or not had[k]:
                continue
            if k not in moved and k not in self._hand_on_deck:
                continue
            if d_last is not None and gdet._frac(d_last, k) >= gdet.CHANGED:
                # 手が乗ったまま止まった（手を置いた・山を動かした）。手がどいてもドローにはしない
                self._hand_on_deck.add(k)
                continue
            if k in self._hand_on_deck:
                self._hand_on_deck.discard(k)
                continue
            # ドローはデッキの上をさっと取る動き: 手がデッキのマスにいたのが短く（1.5 秒以内）、
            # デッキが 3 秒以上前から置いてある時だけ
            first, last = spans.get(k, (t, t))
            if last - first > 1.5 or t - self._deck_since.get(k, t) < 3.0:
                continue
            if not gdet.occupied[k] or t - self._last_draw.get(k, -1e9) < 1.0:
                continue
            # 手がデッキから離れる時に、カードの裏面（デッキのマスの外に出た暗い幅のある塊、マスの 7% 以上）が見えた時だけ
            if backs.get(k, 0.0) < self.BACK_MIN:
                self.emit(type="info", text=f"ドローではない: 裏面が見えなかった（マス {gdet.model.name(k)}、{backs.get(k, 0.0):.2f}）")
                continue
            # 引いたカードは手元へ持っていくので、止まった時にはデッキの周りに残らない。残っている暗い塊は
            # 隣のマスに置いたカード・手札を持った手など（ドローではないのに「ドロー」が出ていた）
            if back_last.get(k, 0.0) >= self.BACK_MIN * 0.6:
                self.emit(type="info", text=f"ドローではない: 暗い塊がデッキの周りに残った（マス {gdet.model.name(k)}、"
                                            f"{back_last.get(k, 0.0):.2f}）")
                continue
            # 同じ動きの間にデッキの周りのマスでカードを置いた・取った: その手の動き（ドローではない）
            rx0, ry0, rx1, ry1 = self._back_region(gdet, k, canon.shape)
            near = [e.cell for e in (events or []) if e.cell != k and e.kind in ("placed", "removed")
                    and gdet.box[e.cell][0] < rx1 and gdet.box[e.cell][2] > rx0
                    and gdet.box[e.cell][1] < ry1 and gdet.box[e.cell][3] > ry0]
            if near:
                self.emit(type="info", text=f"ドローではない: 同じ時に隣のマス {gdet.model.name(near[0])} でカードが動いた")
                continue
            self._last_draw[k] = t
            self.draw_fx(k)
            self.emit(type="info", text=f"ドロー（マス {gdet.model.name(k)}）")

    def _identify(self, gdet: GridDetector, canon, k: int) -> str | None:
        """マス k に元からあるカードが何か（裏向きなら "_back"）。演出・記録はしない。"""
        d0 = gdet._diff(canon, gdet.empty)
        q, _ = gdet._card_in(d0, k, gdet.model.cell_side)
        if q is None:
            q = gdet._fit_card(canon, d0, k)
        if q is None:
            return None
        q = self._fix_orient(gdet, canon, k, q, d0)
        if self.zone_of(k) == "monster":
            self._pos[k] = bool(q.horizontal)   # 元からあるモンスターの向きも覚える（表示形式の変更を見るため）
        warp = warp_card(canon, q)
        light = gdet.light_gain(q)
        if light is not None:
            warp = np.clip(warp.astype(np.float32) * light, 0, 255).astype(np.uint8)
        self._shoot(k, canon, warp)
        with self.lock:
            samples = list(self.config.get("type_samples") or [])
            pre = classify(warp, samples)[0]
        # _on_placed と同じく、種類を先に決めてその中で照合する
        z, allowed, back = self.zone_of(k), None, False
        if z == "st" and k in gdet.blank and canon.shape == gdet.empty.shape:
            abst = self._frame_ab(gdet, canon, q)   # 魔法・罠ゾーン: 色の薄い枠 = 裏向き
            back = self._st_is_back(abst, warp)
            if back:
                allowed = {"back"}
            elif abst is not None:
                allowed = {SPELL, TRAP} if np.hypot(*abst) < 15.0 else {SPELL if abst[0] < 0 else TRAP}
        if allowed is None:
            allowed = {"st": {SPELL, TRAP, "back"}, "monster": {MONSTER, "back"}, "field": {SPELL, "back"}}.get(z)
        with self.lock:
            m = Match("_back", 1.0, 0.0, "_back", False) if back else self.library.match(warp, pre, allowed=allowed, upright=not q.horizontal)
        name = "_back" if m.name is None and m.candidate == "_back" and m.score >= BACK_MIN else m.name
        self._diag(k, reset=True, s1="あり", o="横" if q.horizontal else "縦", s2="起動時に元からあった",
                   s3=TYPE_LABELS.get(pre, pre), s4=f"{label(name) if name else '不明'}（{m.score:.2f}）",
                   s5=None, s6="（起動時は演出しない）")
        return name

    def _save_refs(self, gdet: GridDetector) -> None:
        cv2.imwrite(str(self.grid_path), gdet.empty_label if gdet.empty_label is not None else gdet.empty)
        if gdet.white_ref is not None:   # 全部白い見本（スポットの合成した見本は書かない）
            cv2.imwrite(str(self.grid_blank_path), gdet.white_ref)

    def _frame_ab(self, gdet: GridDetector, canon, quad: CardQuad):
        """カードそのものの枠の色（Lab の a, b − 128）: 切り出したカードを、校正の時に全部白くして撮った見本
        （grid_empty_blank.png、白い紙をその場所の光で照らした色）を同じ四隅で切り出したもので割ってから測る。
        プロジェクターの白はカメラには青っぽく写り場所でも違うので、そのままの色では黄土の枠が灰色・青に寄っていた。
        （カードの形の輪郭で測る方法は、薄い色の枠が白と見分けられず、絵の周りを測ってしまったのでやめた）"""
        ref = gdet.white_ref if gdet.white_ref is not None else gdet.empty_blank
        if ref is None or ref.shape != canon.shape:
            return None
        w = warp_card(canon, quad).astype(np.float32)
        r = warp_card(ref, quad).astype(np.float32)
        ratio = np.clip(w / np.maximum(r, 30.0) * 235.0, 0, 255).astype(np.uint8)
        self._ring_vis = ratio
        return frame_color_plain(ratio)

    @staticmethod
    def _strip_orient(cell_img, ref_img=None) -> tuple[bool | None, np.ndarray | None]:
        """マスの端の帯が背景（白くしたマスの色）のままかで、カードの向きを見る。True = 横、False = 縦、None = 分からない。
        縦に置いたカード（幅はマスの 6 割強、高さはほぼいっぱい）は左右の帯が空き、上下の帯がふさがる。横はその逆。
        背景の色はマスの四隅（どちらの向きでもカードが来ない）から取る。2 つめの戻り値は背景でない画素（カードの範囲）。"""
        lab = cv2.cvtColor(cv2.GaussianBlur(cell_img, (3, 3), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
        h, w = lab.shape[:2]
        if h < 20 or w < 20:
            return None, None
        p = lambda y0, y1, x0, x1: lab[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)].reshape(-1, 3)
        if ref_img is not None and ref_img.shape == cell_img.shape:
            # 背景が一色でない絵柄（スポット: 置き場だけ白く、周りは暗い）: 白くしたマスの見本との違いがカード
            lr_ = cv2.cvtColor(cv2.GaussianBlur(ref_img, (3, 3), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
            card = np.linalg.norm(lab - lr_, axis=2) >= 12
        else:
            bg = np.median(np.vstack([p(.04, .1, .04, .1), p(.04, .1, .9, .96), p(.9, .96, .04, .1), p(.9, .96, .9, .96)]), axis=0)
            card = np.linalg.norm(lab - bg, axis=2) >= 12
        free = lambda y0, y1, x0, x1: 1.0 - float(card[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)].mean())
        lr = free(.2, .8, .04, .14) + free(.2, .8, .86, .96)
        tb = free(.04, .14, .2, .8) + free(.86, .96, .2, .8)
        d = lr - tb
        return (False if d > 0.5 else True if d < -0.5 else None), card

    def _strip_ref(self, gdet: GridDetector, k: int):
        """_strip_orient に渡す見本（スポットの絵柄で白くしたマスだけ。ほかの絵柄はマスの四隅の色を背景にする）。"""
        if (self.config.get("board_theme") or "classic") not in self.SPOT_THEMES or k not in gdet.blank \
                or gdet.empty_blank is None:
            return None
        x0, y0, x1, y1 = gdet.box[k]
        return gdet.empty_blank[y0:y1, x0:x1]

    def _fix_orient(self, gdet: GridDetector, canon, k: int, quad: CardQuad | None, d0=None) -> CardQuad | None:
        """縦横を確かめて（_fix_orient_hv）、縦のカードは持ち主から見て上向きに切り出す（_owner_up）。"""
        return self._owner_up(gdet, k, self._fix_orient_hv(gdet, canon, k, quad, d0))

    def _owner_up(self, gdet: GridDetector, k: int, quad: CardQuad | None) -> CardQuad | None:
        """縦に置いたカードの上辺を、持ち主から見て向こう側（相手側）にそろえる。切り出しの上下はカメラの画像の
        上を上としていたので、カメラから見て逆さに座るプレイヤーのカードは上下逆に切り出し、照合で 180° も試して
        いた（逆さの方が近い別のカードと間違える・プレイ画面の画像が逆さ）。横（守備表示）は左右どちらもあるのでそのまま。"""
        if quad is None or quad.horizontal:
            return quad
        try:
            R, C = gdet.model.rows, gdet.model.cols
            sr, sc = divmod(int(self.stage_cell(k)), C)
            ctr = lambda cam: np.array([(gdet.box[cam][0] + gdet.box[cam][2]) / 2, (gdet.box[cam][1] + gdet.box[cam][3]) / 2])
            top, bot = ctr(self.stage_cell(sc)), ctr(self.stage_cell((R - 1) * C + sc))   # ステージの上端・下端の行
            # ステージの下半分 = プレイヤー1（下に座る）は上が前、上半分 = プレイヤー2 は下が前
            fwd = (top - bot) if sr >= R / 2 else (bot - top)
            c = quad.corners
            up = (c[0] + c[1]) / 2 - (c[2] + c[3]) / 2
            if float(np.dot(up, fwd)) < 0:
                return dataclasses.replace(quad, corners=np.roll(c, 2, axis=0).astype(np.float32))
        except Exception as e:
            print(f"[owner_up] {e}", flush=True)
        return quad

    def _fix_orient_hv(self, gdet: GridDetector, canon, k: int, quad: CardQuad | None, d0=None) -> CardQuad | None:
        """切り出した四角の向きを、マスの端の帯の空き方（_strip_orient）で確かめる。枠の色が薄いカードは白い背景に
        溶けて、横長の四角（カードの下半分と背景）を拾い「守備表示」と間違えた。食い違ったら、縁から当てはめ直した
        四角（向きが合えば）、だめならカードの範囲の真ん中に覚えたカードの大きさの四角を置く。"""
        z = self.zone_of(k)
        if quad is None or z not in ("monster", "st", "field"):
            return quad
        try:
            x0, y0, x1, y1 = gdet.box[k]
            if z != "monster":
                # 魔法・罠・フィールドゾーンのカードは（表でも裏でも）縦に置く。横に切り出したら縦で切り出し直す。
                # 枠の色が薄い・裏面が暗いと背景や隣と混ざり、横長に切り出して照合を外していた
                if not quad.horizontal:
                    return quad
                want, card = False, self._strip_orient(canon[y0:y1, x0:x1], self._strip_ref(gdet, k))[1]
            else:
                want, card = self._strip_orient(canon[y0:y1, x0:x1], self._strip_ref(gdet, k))
                if want is None or bool(quad.horizontal) == want:
                    return quad
            if d0 is None:
                d0 = gdet._diff(canon, gdet.empty)
            q3 = gdet._fit_card(canon, d0, k, horiz=want)
            if q3 is not None and q3.aspect_ok and bool(q3.horizontal) == want:
                fixed = q3
            elif card is None or not card.any():
                return quad
            else:
                ys, xs = np.nonzero(card)
                cx = x0 + (np.percentile(xs, 3) + np.percentile(xs, 97)) / 2
                cy = y0 + (np.percentile(ys, 3) + np.percentile(ys, 97)) / 2
                L = float(self.config.get("card_long_px") or quad.long_px or (y1 - y0) * 0.9)
                w, h = (L, L / 1.46) if want else (L / 1.46, L)
                from .recognizer import _order_portrait
                pts = np.float32([[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2],
                                  [cx + w / 2, cy + h / 2], [cx - w / 2, cy + h / 2]])
                fixed = CardQuad(_order_portrait(pts), want, True, 1.0, L)
            self._diag(k, o="横" if want else "縦")
            print(f"[orient] {gdet.model.name(k)}: 切り出しは{'横' if quad.horizontal else '縦'}、"
                  f"{'端の帯では' + ('横' if want else '縦') if z == 'monster' else '魔法・罠・フィールドは縦'}"
                  f" → 直した（{'縁から当てはめ' if fixed is not quad and fixed.fill != 1.0 else '真ん中に置いた'}）", flush=True)
            return fixed
        except Exception as e:
            print(f"[orient] {e}", flush=True)
        return quad

    def _st_back(self, gdet: GridDetector, canon, k: int, quad: CardQuad) -> bool:
        """魔法・罠ゾーンの裏向き（裏面の模様）。見た目ですぐ分かるので、手がまだ近くにあっても待たずにセットにする。"""
        if self.zone_of(k) != "st" or canon.shape != gdet.empty.shape:
            return False
        ab = self._frame_ab(gdet, canon, quad)
        warp = warp_card(canon, quad)
        light = gdet.light_gain(quad)
        if light is not None:
            warp = np.clip(warp.astype(np.float32) * light, 0, 255).astype(np.uint8)
        return self._st_is_back(ab, warp)

    def _st_is_back(self, ab, warp) -> bool:
        """魔法・罠ゾーンの裏向き: まず裏面の模様（登録した _back に近い）で決める。色は見ない（裏面は盤面の光で
        茶色・赤みに写り、色で先に決めると「罠」としていた。暗い表のカードは色が薄く測れて裏向きと間違えていた）。
        裏面を登録していなければ色だけ（枠の色が薄い = 彩度 15 未満）。"""
        with self.lock:
            pat = self.library.is_back(warp)
        if pat is None:
            return ab is not None and float(np.hypot(*ab)) < 15.0
        return pat

    # ---- 墓地へ送られた時に発動するモンスター（クリッター・黒き森のウィッチなど）-----------------------------------
    # 墓地のカードは名前を照合しないので、少し前（GY_LINK_T 秒以内）に同じ持ち主のモンスターゾーンから取られた、名前の
    # 分かっているモンスターが墓地の一番上に来たとみなす。そのカードの演出（cardfx.json）は召喚の時ではなく、墓地の演出の後に出す
    GY_LINK_T = 20.0   # モンスターゾーンから取って墓地に置くまで（バトルの後に「墓地へ」と言われてから置くと 12 秒では足りなかった）

    @classmethod
    def summon_special(cls, name: str | None) -> str | None:
        """召喚・発動した時に出すカード別の演出。墓地へ送られた時の効果のモンスターは、その効果の演出ではなく召喚用の
        <id>_summon（あれば）。起動効果のモンスター（デビル・フランケン）は召喚では出さない。"""
        if not name or name == "_back":
            return None
        sp = special_of(name)
        if sp and (cls.gy_trigger(name) or cls.on_activate(name)):   # 効果の演出は別の時に出すので、召喚用（あれば）
            from . import cardfx
            return sp + "_summon" if sp + "_summon" in cardfx.table() else None
        return sp

    @staticmethod
    def on_activate(name: str | None) -> bool:
        """起動効果のモンスター（デビル・フランケン）: 演出は召喚ではなく、帯のボタンで効果を使った時に出す。"""
        from . import carddb
        d = carddb.get(name) if name else None
        return bool(d) and "activate" in d.get("rules", {})

    @staticmethod
    def gy_trigger(name: str | None) -> bool:
        from . import carddb
        d = carddb.get(name) if name else None
        return bool(d) and d.get("kind") == "monster" and "墓地へ送られた時" in (d.get("summary") or "")

    def _gy_trigger_fx(self, gs: dict, gy: int, t: float) -> None:
        me = self._owner(gy)
        left = [x for x in gs.get("left", []) if t - x[0] < self.GY_LINK_T]
        for i in range(len(left) - 1, -1, -1):
            lt, own, name = left[i]
            if own != me:
                continue
            del left[i]   # 墓地へ来たカードとして使った（次に重ねたカードとは結び付けない）
            gs["left"] = left
            self.gy_add(me, name)
            sp = special_of(name)
            if self.gy_trigger(name) and sp:
                self.emit(type="info", text=f"{name} が墓地へ送られたので、効果が発動")
                self._diag(gy, s6=f"墓地へ送る演出 → {name} の効果")
                if not self.battle.gy_equip(gy, name, me, 2.2):   # 装備するカード（ギルファー・デーモン）は対象を選んでから
                    self._special_fx(sp, gy, delay=2.2)   # 墓地の演出（魂が昇る）の後
            return
        gs["left"] = left

    # 墓地にあるカードの記録（持ち主 1/2 → 名前の並び）。墓地のカードは照合しないので、場から墓地へ送ったと結び付けた
    # モンスターだけ（_gy_trigger_fx）。ブラック・マジシャン・ガールの攻撃力など、墓地を数える効果が使う（battle.stats）。
    # 墓地のマスが空になったら、その持ち主の記録を消す。蘇生のカード（REVIVE）の後に同じ名前のモンスターが出たら 1 枚減らす
    REVIVE = ("死者蘇生", "リビングデッドの呼び声", "早すぎた埋葬")

    def gy_add(self, side: int, name: str) -> None:
        self.gy_cards.setdefault(side, []).append(name)
        self.emit(type="info", text=f"墓地の記録: {name}（プレイヤー{side}）")
        self.battle.on_gy_change()

    def gy_clear(self, side: int | None = None) -> None:
        if side is None:
            self.gy_cards = {1: [], 2: []}
        elif self.gy_cards.get(side):
            self.gy_cards[side] = []
            self.battle.on_gy_change()

    GY_SAME = 0.5   # 墓地の一番上の絵の似ている度合いがこれ以上なら同じカード（登録カードの別のカードどうし 99.9% 点 0.43・最大 0.47）

    def _gy_sig(self, gdet: GridDetector, canon, k: int):
        """墓地のマス k の一番上のカードの絵の特徴（recognizer._features）。カードが見つからなければ None。"""
        from .recognizer import _features
        try:
            d0 = gdet._diff(canon, gdet.empty)
            q, _ = gdet._card_in(d0, k, gdet.model.cell_side)
            if q is None:
                q = gdet._fit_card(canon, d0, k)
            if q is None:
                return None
            warp = warp_card(canon, q)
            return _features(warp), _features(cv2.rotate(warp, cv2.ROTATE_180))
        except Exception:
            return None

    @staticmethod
    def _sig_sim(a, b) -> float | None:
        """2 つの墓地の絵の特徴の似ている度合い（照合と同じ重み。上下逆も比べて近い方）。"""
        if a is None or b is None:
            return None
        from .recognizer import WEIGHTS
        return float(max(sum(w * float(x @ y) for w, x, y in zip(WEIGHTS, a[0], bb)) for bb in b))

    ST_FLASH_T = 1.5      # 魔法・罠ゾーンのセットの演出（stage drawSet の前半、0.95 秒。マスの中に描く）が消えてから認識する。カメラ・プロジェクターの遅れ（0.2〜0.3 秒）があるので余裕を取る（1.0 だと回路が写った画像で照合して名前が分からなかった）
    ST_HAND_WAIT = 15.0   # 魔法・罠・フィールドゾーンで手がどくのを待つ長さ（4 秒では手が写ったまま「罠」と判定していた）
    SKIN_MAX = 0.12   # 切り出したカードの肌の色の割合がこれ以上なら手が乗っている（魔法・罠・フィールドゾーン）

    @staticmethod
    def _skin_frac(warp) -> float:
        """切り出したカードのうち肌の色（明るい桃・橙で彩度が中くらい）の割合。2026-12-18 の記録で、魔法・罠ゾーンの
        表のカード・裏面は 0.11 以下（ほとんど 0.05 以下）、手が乗ったまま「罠・不明」になったものの半分以上は 0.12 以上。
        モンスターは橙・黄土の枠が肌の色に近いので使わない。"""
        hsv = cv2.cvtColor(warp, cv2.COLOR_BGR2HSV)
        ycc = cv2.cvtColor(warp, cv2.COLOR_BGR2YCrCb)
        h, s_, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        cr, cb = ycc[..., 1], ycc[..., 2]
        m = (((h <= 22) | (h >= 168)) & (s_ >= 25) & (s_ <= 150) & (v >= 120)
             & (cr >= 138) & (cr <= 175) & (cb >= 95) & (cb <= 128)).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        return float(m.mean())

    def _hand_on_card(self, gdet: GridDetector, canon, k: int, quad: CardQuad) -> bool:
        """魔法・罠・フィールドゾーン: カードの上に手・指が乗っているか（肌の色）。この列はライフの帯の隣で、
        手は帯の側（_hand_over が見ないマス目の外）から伸びてくるので、外だけでは見逃していた。"""
        if quad is None or self.zone_of(k) not in ("st", "field"):
            return False
        try:
            return self._skin_frac(warp_card(canon, quad)) >= self.SKIN_MAX
        except Exception:
            return False

    POS_AT = 1.78   # 召喚の音（assets/sounds/summon.wav）の「ジューン」が始まる少し前（剣の斬撃が 0.1 秒後に走る）

    def _hand_in_cell(self, gdet: GridDetector, canon, k: int, quad: CardQuad) -> bool:
        """マスの中の白い縁（マスの端からカードまで）に手・指がかかっているか。手はマスの外から伸びてくるので、
        カードに指が乗っていれば、マスの縁のどこかを横切っている。召喚の光（マスのすぐ外）がある間に使う。"""
        x0, y0, x1, y1 = gdet.box[k]
        w, h = x1 - x0, y1 - y0
        band = np.zeros((h, w), np.uint8)
        bw = max(4, int(min(w, h) * 0.09))
        o = max(2, int(bw * 0.45))   # 外側はマスの線と、すぐ外の光のにじみ（カメラとプロジェクターのずれ）なので見ない
        band[:bw, :] = 1; band[-bw:, :] = 1; band[:, :bw] = 1; band[:, -bw:] = 1
        band[:o, :] = 0; band[-o:, :] = 0; band[:, :o] = 0; band[:, -o:] = 0
        if quad is not None:
            card = np.zeros((h, w), np.uint8)
            cv2.fillConvexPoly(card, (np.float32(quad.corners) - np.float32([x0, y0])).astype(np.int32), 1)
            card = cv2.dilate(card, np.ones((5, 5), np.uint8))
            band[card > 0] = 0
        if band.sum() < 30:
            return False
        d = gdet._diff(canon[y0:y1, x0:x1], gdet.empty[y0:y1, x0:x1])
        return float((d[band > 0] > gdet.PIX).mean()) >= 0.06

    def _hand_over(self, gdet: GridDetector, canon, k: int, quad: CardQuad) -> bool:
        """カードの周り（マスの外 0.35 マスまで。カードのある他のマスは除く）が空の盤面と違う = 手・腕がまだある。
        手はカードの外から伸びてくるので、カードに指が乗っていれば、周りのどこかが変わっている。"""
        side = gdet.model.cell_side
        x0, y0, x1, y1 = gdet.box[k]
        m = int(side * 0.35)
        H_, W_ = canon.shape[:2]
        rx0, ry0, rx1, ry1 = max(0, x0 - m), max(0, y0 - m), min(W_, x1 + m), min(H_, y1 + m)
        ring = np.ones((ry1 - ry0, rx1 - rx0), np.uint8)
        # カードのマスそのものは見ない（マスの外だけ）。カードの形（quad）で抜いていた時は、横向き（守備表示）の
        # カードの切り出しがずれると、はみ出したカードの端を「手」として 4 秒待ち、召喚の音から演出が遅れた。
        # 手はマスの外から伸びてくるので、マスの外を見れば足りる
        pad = int(side * 0.06)   # カードの影・マスの線のにじみ
        ring[max(0, y0 - pad - ry0):max(0, y1 + pad - ry0), max(0, x0 - pad - rx0):max(0, x1 + pad - rx0)] = 0
        for j, occ in enumerate(gdet.occupied):
            if occ and j != k:   # 隣のカードは見ない
                bx0, by0, bx1, by1 = gdet.box[j]
                ring[max(0, by0 - ry0):max(0, by1 - ry0), max(0, bx0 - rx0):max(0, bx1 - rx0)] = 0
        # マス目の外（ライフの帯・ボタン・机）は見ない: 帯の数字・ボタンの並びが空のマス目を撮った時と違うと、
        # 魔法・罠・デッキの列（帯の隣）ではいつも「手がある」となり、4 秒待ってから演出していた
        gx0 = min(b[0] for b in gdet.box); gy0 = min(b[1] for b in gdet.box)
        gx1 = max(b[2] for b in gdet.box); gy1 = max(b[3] for b in gdet.box)
        ring[:max(0, gy0 - ry0), :] = 0
        ring[max(0, gy1 - ry0):, :] = 0
        ring[:, :max(0, gx0 - rx0)] = 0
        ring[:, max(0, gx1 - rx0):] = 0
        n = int(ring.sum())
        if n < 50:
            return False
        d = gdet._diff(canon[ry0:ry1, rx0:rx1], gdet.empty[ry0:ry1, rx0:rx1])
        frac = float((d[ring > 0] > gdet.PIX).mean())
        return frac >= 0.12

    def _st_flash(self, k: int) -> None:
        """魔法・罠ゾーンに置いたカードの演出: セットの回路の前半（stage summon kind "flash"）と音の前半。"""
        self.emit(type="stage", action="summon", cell=self.stage_cell(k), kind="flash", name="", sub="")
        self.bank.play("set", channel="st_set")   # セットの音も前半だけ（演出に合わせて 0.75 秒で消す）
        threading.Timer(0.75, lambda: self.bank.stop("st_set", fade_ms=150)).start()
        self._st_flash_t[k] = time.time()
        self._fx_cells[k] = time.time() + 1.5

    def _recognize_pending(self, gs: dict, gdet: GridDetector, canon, t, to_frame, pending_bgm) -> None:
        """白くしたマスのカードを、白くなった後の画像で認識する（プロジェクターの文字・色がカードに乗らない）。"""
        rest = []
        for p in gs.get("pend", []):
            if t < p["due"] or (gs["state"] != "IDLE" and t < p["due"] + 1.0):
                rest.append(p)
                continue
            k = p["cell"]
            st_zone = self.zone_of(k) in ("st", "field")
            hand_wait = self.ST_HAND_WAIT if st_zone else 4.0
            if gs["state"] != "IDLE" and st_zone and not p.get("verify") \
                    and t < p.setdefault("t0", t) + hand_wait:
                # 魔法・罠・フィールドゾーン: 手が動いている間は、置いた時の（手が写った）画像では認識しない
                p["due"] = t + 0.25
                rest.append(p)
                continue
            if not gdet.occupied[k]:
                continue   # 認識する前に取られた
            if p.get("flash_wait"):
                # 魔法・罠ゾーン: 白くしたマスにカードがあると確かめてから、セットの演出（回路の前半）と音
                x0, y0, x1, y1 = gdet.box[k]
                waited = t - p.get("t_placed", t)
                if not gdet._is_empty(canon, gdet._diff(canon, gdet.empty), k):
                    hand = gs["state"] != "IDLE" or self._skin_frac(canon[y0:y1, x0:x1]) > self.SKIN_MAX
                    if not hand:
                        p["flash_wait"] = False
                        self._st_flash(k)
                        p["due"] = t + self.ST_FLASH_T
                        rest.append(p)
                        continue
                    if waited < 4.0:   # 手がまだある: 待つ（どいて空なら下でカードではなかったとする）
                        p["due"] = t + 0.15
                        rest.append(p)
                        continue
                p["flash_wait"] = False   # 空だった（手が通っただけ）・4 秒たっても手がある: 演出なしでいつもの流れへ
            if gdet._is_empty(canon, gdet._diff(canon, gdet.empty), k):
                # 白くしたら空のマス目と一致した: カードではなかった（照明・映像の変化）。召喚せず、背景を戻し、
                # しばらくはこのマスの「置いた」を信じない（戻した背景でまた同じ間違いをして繰り返さないため）
                gdet.occupied[k], gdet.names[k] = False, None
                self._set_blank(k, False)
                gs.setdefault("distrust", {})[k] = t + 10.0
                self._diag(k, reset=True, s1="なし（白くしたら空だった）")
                continue
            if p.get("verify"):
                continue
            if p.get("quiet"):
                gdet.names[k] = self._identify(gdet, canon, k)
                if gdet.names[k] and self.zone_of(k) == "monster":
                    threading.Timer(0.05, self.battle.refresh).start()
                continue
            # モンスターの召喚の演出・音は認識（枠の色）の後に出すので、手を待つのは 1.2 秒まで。手はマスの中の白い縁で見る
            # （_hand_over はカードの外を広く見て、切り出しのずれ・隣の変化を手と間違えて 4 秒待つことがあった）
            burst = bool(p.get("phased"))
            late = p.get("phased") and t >= p.get("t_placed", t) + 1.2
            if not p.get("st_up") and self.zone_of(k) != "monster":
                p["quad"], p["st_up"] = self._fix_orient(gdet, canon, k, p["quad"]), True   # 魔法・罠は縦（1 回だけ）
            if gs["state"] == "IDLE" and not late and not self._st_back(gdet, canon, k, p["quad"]) \
                    and (self._hand_in_cell(gdet, canon, k, p["quad"]) if burst else
                         (self._hand_over(gdet, canon, k, p["quad"]) or self._hand_on_card(gdet, canon, k, p["quad"]))) \
                    and t < p.setdefault("t0", t) + hand_wait:
                # （召喚の光はマスのすぐ外に映っているので、その間はマスの中の白い縁だけで手を見る）
                # 指・手がまだカードに乗っている（枠の色に肌の色が混ざって種類を間違える）。どくまで待つ（4 秒まで）
                p["due"] = t + 0.25
                self._diag(k, s3="（手が乗っているので待っている）")
                rest.append(p)
                continue
            if k in gdet.blank and t < p.get("t_placed", t) + 1.5:
                # マスがまだ白くなっていない（ステージが描き直す前）: 四隅（カードが来ない所）が、白い見本より
                # いつもの見本（文字・色の入ったマス）に近い間だけ待つ。白い見本との差だけで見ていた時は、
                # 白くなっていても明るさの違いで「違う」となり、毎回 1.5 秒待っていた（伏せカードの演出が遅れた）
                x0, y0, x1, y1 = gdet.box[k]
                cw_, chh_ = int((x1 - x0) * 0.1), int((y1 - y0) * 0.08)
                def _corners(ref):
                    dd = gdet._diff(canon[y0:y1, x0:x1], ref[y0:y1, x0:x1])
                    c_ = np.concatenate([dd[:chh_, :cw_].ravel(), dd[:chh_, -cw_:].ravel(),
                                         dd[-chh_:, :cw_].ravel(), dd[-chh_:, -cw_:].ravel()])
                    return float((c_ > gdet.PIX).mean()) if c_.size else 0.0
                spot_wait = False
                if (self.config.get("board_theme") or "classic") in self.SPOT_THEMES and gdet.empty_label is not None:
                    # スポット: 四隅は白くしても暗いままなので、白い見本と空の見本が違う所（置き場）で、どちらに近いかを見る
                    cur = canon[y0:y1, x0:x1].astype(np.int16)
                    rb, rl = gdet.empty[y0:y1, x0:x1].astype(np.int16), gdet.empty_label[y0:y1, x0:x1].astype(np.int16)
                    sel = np.abs(rb - rl).max(axis=2) > 40
                    if sel.sum() > 50:
                        spot_wait = float(np.abs(cur - rb).max(axis=2)[sel].mean()) > float(np.abs(cur - rl).max(axis=2)[sel].mean())
                if spot_wait or (gdet.empty_label is not None and
                                 (self.config.get("board_theme") or "classic") not in self.SPOT_THEMES and
                                 _corners(gdet.empty) > _corners(gdet.empty_label)):
                    p["due"] = t + 0.05
                    p["w_white"] = p.get("w_white", 0.0) + 0.05
                    rest.append(p)
                    continue
            img = canon if gs["state"] == "IDLE" else p["canon"]   # 手が来ていたら、置いた時の画像で
            quad = p["quad"]
            if img is canon:
                # カードの位置は、いまの（手がどいた、白くなった）画像で測り直す。置いた瞬間に手と一緒に測った位置は
                # ずれていることがあり、カードの一部と背景を切り出して枠の色を間違えた
                d0 = gdet._diff(canon, gdet.empty)
                bh = gdet.box[k][3] - gdet.box[k][1]
                ok = lambda q_: q_ is not None and q_.aspect_ok and q_.long_px >= 0.75 * bh   # カードらしい大きさ・形
                q2, _ = gdet._card_in(d0, k, gdet.model.cell_side)
                if not ok(q2):
                    # 変化の塊がカードらしくない: 枠の色が薄く白と見分けられないと、絵の所だけを「カード」としていた。
                    # 縁の直線から当てはめ直す
                    q3 = gdet._fit_card(canon, d0, k)
                    q2 = q3 if ok(q3) else (q2 if q2 is not None else q3)
                if ok(q2) or (q2 is not None and not ok(quad)):
                    quad = q2
                quad = self._fix_orient(gdet, canon, k, quad, d0)
            else:
                quad = self._owner_up(gdet, k, quad)
            if p.get("phased") and quad is not None:
                # 演出は認識（枠の色・名前・向き）の後に summon_fx → _summon_phased で順に出す
                self._phased_cell = k
            try:
                name = self._on_placed(p["ev"], quad, img, to_frame, p["zone"], pending_bgm, cell=k,
                                       light=gdet.light_gain(quad))
            finally:
                self._phased_cell = None
            if "t_placed" in p:   # 遅れを調べる用: 手が止まってから・「あり」と決めてから演出まで
                waited = t - p["t0"] if "t0" in p else 0.0
                self._diag(k, s7=f"動きが止まって{p['t_placed'] - p['t_motion']:.1f}秒で「あり」→ 演出まで"
                                 f"{t - p['t_placed']:.1f}秒（うち手が乗っていて待った{waited:.1f}秒）")
                print(f"[timing] {gdet.model.name(k)} 止まって→あり {p['t_placed'] - p['t_motion']:.2f}s, "
                      f"あり→演出 {t - p['t_placed']:.2f}s (手待ち {waited:.2f}s, 白待ち {p.get('w_white', 0):.2f}s)", flush=True)
            gdet.names[k] = name
            if name and self.zone_of(k) == "monster":
                # 帯のボタン（起動効果など）を出し直す。summon_fx → battle.on_named の時はまだ名前を覚えていないので、
                # ここで（前は一度バトルをするまでデビル・フランケンのボタンが出なかった）
                try:
                    self.battle.refresh()
                except Exception as e:
                    print(f"[battle] {e}", flush=True)
            if gdet.last is not None and img is canon:
                gdet._accept(canon, k)
        gs["pend"] = rest

    def _grid_step(self, gs: dict, gdet: GridDetector, H, frame, t, last_fire, cooldown, pending, pending_bgm) -> float:
        """マス目モード: 正規化画像で動きを見て、止まったらマスごとに調べる。"""
        n_stage = self.clients("stage") if self.config.get("proj_grid") else 1
        now = time.time()
        if any(getattr(self.battle, "setmode", [None, None])):
            # 設定の画面（盤面全体に映す）を開いている間はカードの検知をしない（閉じて 1.5 秒後から）
            self._fx_pause_until = max(self._fx_pause_until, now + 1.5)
        if n_stage and not gs.get("stage_on", False):
            # 起動直後・ステージが開き直した: 描き終わるのを待ってから、背景を全部戻して盤面を見直す
            gs["resync"] = (1, now + 3.0)
        if not n_stage or (n_stage and not gs.get("stage_on", False)):
            # ステージが閉じている・開き直した直後は、映したボタンの押し判定もしない（ボタンの絵が消えると全部「隠れた」に
            # 見えて、閉じて開き直す 2 秒の間に「デュエル開始」「音楽を止める」を押したことになった）。見本も撮り直す
            self._touch_pause_until = max(self._touch_pause_until, now + 4.0)
            if self.touch is not None:
                self.touch.reset()
        gs["stage_on"] = bool(n_stage)
        self._theme_step(gdet, H, frame, n_stage)
        self._duel_recap_step(gdet, H, frame, n_stage)
        if self._resync_req:
            # ステージを開き直した（前のステージの Chrome がつながったまま開き直すと、描き直しの間の変化を
            # 「置いた」としていた）: 起動直後と同じく 3 秒待ってから背景を戻して見直す
            self._resync_req = False
            gs["resync"] = (1, now + 4.0)
            self._touch_pause_until = max(self._touch_pause_until, now + 5.0)
            if self.touch is not None:
                self.touch.reset()
            gs["pend"] = []
        step = gs.get("resync")
        if step and n_stage and now >= step[1]:
            if step[0] == 1:
                for k in list(gdet.blank):
                    gdet.set_blank(k, False)
                self._emit_blank()
                gs["resync"] = (2, now + 1.5)
            else:
                gdet.last = None   # 次の静止で、空のマス目と比べてカードのあるマスを決め直す
                gs["resync"] = None
        self._title_tick(now)
        if self.duel_phase == "idle" and n_stage and not gs.get("resync") and not self._grid_pause \
                and not getattr(self, "_title_hidden", False):
            self._idle_decks(gs, gdet, H, frame, now)
        if not n_stage or gs.get("resync") or self._grid_pause or self._duel_overlay or now < self._fx_pause_until \
                or self.duel_phase == "idle":   # 初期画面が盤面を覆っている間も比べない
            # マス目を映しているはずのステージが閉じている間は何も映っていないので、比べない
            gs["prev"], gs["state"] = None, "IDLE"
            if n_stage and not gs.get("resync") and not self._grid_pause and gs.get("pend") \
                    and any(p.get("phased") for p in gs["pend"]):
                # 召喚の光（3 段の①）で止めている間も、置いたカードの認識は進める（②・③を待たせない）。
                # 光はカードのマスとその周り（手を見る所）には描かないので、そこだけで手の動きを見て、
                # 手が動いている間は認識を待つ（指が乗ったまま・マスを白くする前の画像で認識していた）
                canon = gdet.rectify(frame, H)
                hp = gs.setdefault("hole_prev", {})
                side = gdet.model.cell_side
                for p in gs["pend"]:
                    if not p.get("phased"):
                        continue
                    k = p["cell"]
                    x0, y0, x1, y1 = gdet.box[k]
                    m = 0   # 光はマスのすぐ外に描くので、マスの中だけで見る
                    sub = cv2.resize(canon[max(0, y0 - m):y1 + m, max(0, x0 - m):x1 + m], (48, 48),
                                     interpolation=cv2.INTER_AREA).astype(np.int16)
                    prev = hp.get(k)
                    hp[k] = sub
                    if prev is not None and prev.shape == sub.shape and \
                            float((np.abs(sub - prev).max(axis=2) > 25).mean()) > 0.02:
                        p["due"] = max(p["due"], t + 0.15)   # 手が動いている
                Mi0 = H @ np.linalg.inv(gdet.T)
                fh0, fw0 = frame.shape[:2]
                self._recognize_pending(gs, gdet, canon, t, lambda pts: _project(Mi0, pts) / np.float32([fw0, fh0]),
                                        pending_bgm)
            return last_fire
        canon = gdet.rectify(frame, H)
        if gs.get("pend"):
            Mi0 = H @ np.linalg.inv(gdet.T)
            fh0, fw0 = frame.shape[:2]
            self._recognize_pending(gs, gdet, canon, t, lambda pts: _project(Mi0, pts) / np.float32([fw0, fh0]),
                                    pending_bgm)
        small = cv2.GaussianBlur(cv2.resize(canon, (240, max(1, int(240 * canon.shape[0] / canon.shape[1]))),
                                            interpolation=cv2.INTER_AREA), (5, 5), 0).astype(np.int16)
        prev, gs["prev"] = gs["prev"], small
        if prev is None or prev.shape != small.shape:
            return last_fire
        with self.lock:
            thr, ratio, settle = (int(self.config["pixel_thresh"]), float(self.config["motion_ratio"]),
                                  int(self.config["settle_frames"]))
        d = np.abs(small - prev)
        d = np.abs(d - np.median(d.reshape(-1, 3)[::7], axis=0)).max(axis=2)
        sc0 = small.shape[1] / canon.shape[1]
        for k in range(len(gdet.box)):
            if self.zone_of(k) == "extra" or self._fx_cells.get(k, 0) > time.time() or k in self._stale_due or k in self.tokens:
                # 融合デッキのマスは渦がいつも回っているので、動きに数えない。セットの演出中のマスも
                x0, y0, x1, y1 = (int(v * sc0) for v in gdet.box[k])
                d[max(0, y0):y1, max(0, x0):x1] = 0
        gs["motion"] = float((d > thr).mean())
        moving = gs["motion"] > ratio
        # デッキのマスの中で手が動いたか（ドローの判定用）
        sc = small.shape[1] / canon.shape[1]
        if moving:
            self._spot_motion(gdet, d, sc, thr)
            for k in self._spot_cap:   # 動いている間は撮らない（そのマスはまだ見ない）
                self._spot_cap[k] = max(self._spot_cap[k], time.time() + 0.3)
                self._fx_cells[k] = max(self._fx_cells.get(k, 0), time.time() + 0.6)
        elif gs["state"] == "IDLE":
            self._spot_sync(gs, gdet, canon)
            if self._token_cap:
                self._token_tick(gdet, canon)
            self._seal_sync(gdet, canon)
        decks = [k for k in range(len(gdet.box)) if self.zone_of(k) == "deck"]
        self._watch_back(gs, gdet, canon, decks, moving, t)
        deck_move = {}
        for k in decks:
            x0, y0, x1, y1 = (int(v * sc) for v in gdet.box[k])
            if x1 > x0 and y1 > y0:
                deck_move[k] = float((d[y0:y1, x0:x1] > thr).mean())
        recheck = False
        if gs["state"] == "IDLE":
            if moving:
                gs.update(state="MOVING", still=0, moving=1, t_motion=t, t_last=t, deck={}, deck_t={},
                          back={k: v for k, v in (gs.get("back") or {}).items()})
            elif gs.get("recheck") and t >= gs["recheck"][0]:
                # 静かなままでも 1.5 秒ごとに、全部のマスを空のマス目と比べて見直す。
                # 手が小さく動いてどいた時・腕と見送った時は動きとして拾えず、覚えている有無が実際とずれたままになるため
                recheck = True
                gs.update(still=settle, moving=2, t_motion=t, t_last=t, deck={}, deck_t={})
            elif gdet.last is None:
                gdet.check(canon)          # 起動直後: 今の様子を覚える
                for k, occ in enumerate(gdet.occupied):   # 元から置いてあるカードのマスも背景を消す
                    if occ and self.zone_of(k) == "gy":   # 墓地の一番上のカードの絵を覚える（替わった時だけ演出）
                        sig = self._gy_sig(gdet, canon, k)
                        if sig is not None:
                            gs.setdefault("gy_sig", {})[k] = sig
                    if occ and k not in gdet.blank:
                        self._set_blank(k, True)
                        if self.zone_of(k) in ("monster", "st", "field"):
                            # 裏向きかどうかを覚える（演出はしない）。背景が消えて白くなってから見る
                            gs.setdefault("pend", []).append({"cell": k, "quiet": True, "due": t + 0.6})
            if not recheck:
                return last_fire
        for k, v in deck_move.items():
            gs.setdefault("deck", {})[k] = max(gs["deck"].get(k, 0.0), v)
            if v >= 0.12:   # デッキのマスで手が動いていた時間（最初と最後）
                dt = gs.setdefault("deck_t", {}).setdefault(k, [t, t])
                dt[1] = t
        if moving:
            gs["still"], gs["t_last"] = 0, t
            gs["moving"] += 1
            return last_fire
        gs["still"] += 1
        if gs["still"] < settle:
            return last_fire
        gs["state"] = "IDLE"
        if gs["moving"] < 2:               # ちらつき
            return last_fire
        had = list(gdet.occupied)
        names0 = list(gdet.names)   # check() で取られたマスの名前は消えるので、先に覚えておく（墓地へ送られた時の効果）
        now_ = time.time()
        events = [e for e in gdet.check(canon, full=recheck) if self.zone_of(e.cell) != "extra"   # 融合デッキは見ない
                  and not (self._fx_cells.get(e.cell, 0) > now_ and gdet.occupied[e.cell])       # セットの演出中のマス
                  and e.cell not in self._stale_due
                  and e.cell not in self.tokens]   # トークンのマスは羊・クリボーが動いているので見ない（融合デッキと同じ）   # 絵柄を変えた後、絵が戻るのを待っているマス
        gs["recheck"] = (t + 1.5, 0)
        for e in events:
            if e.kind == "removed":
                self._diag(e.cell, reset=True, s1="なし", s2="取られた")
            elif e.kind == "ignored":
                self._diag(e.cell, s1=f"見送り（{e.reason}）")
            elif e.kind == "placed":
                fresh = not had[e.cell]
                kw = dict(s1="あり", o="横" if e.quad.horizontal else "縦",
                          s2="前からあり" if had[e.cell] else "新しく置いた")
                if fresh:
                    kw.update(s3=None, s4=None, s5=None, s6=None, s7=None)
                self._diag(e.cell, **kw)
        if recheck:
            self._probe(gs, gdet, events, t)
            events = [e for e in events if e.kind != "ignored"]   # 見直しで同じ見送りを何度も出さない
        if getattr(gdet, "relit", 0):
            # 撮り直した見本はファイルには書かない（間違えて撮り直しても、起動し直せば校正した時の見本に戻る）
            self.emit(type="info", text=f"部屋の明るさが変わったので、空のマス {gdet.relit} 個の見本を撮り直しました")
        m = gdet.model
        self._check_draw(gs, gdet, had, canon, t, events)
        Mi = H @ np.linalg.inv(gdet.T)     # 余白込みの正規化画像 → カメラ画像
        fh, fw = frame.shape[:2]
        to_frame = lambda pts: _project(Mi, pts) / np.float32([fw, fh])
        fired = False
        for e in events:
            zone = f"マス {m.name(e.cell)}"
            if e.kind == "placed" and e.cell in self.tokens:
                self.token_remove([e.cell])   # トークンのマスに本物のカードを置いた: トークンの絵は消す
            if e.kind == "removed":
                if self.zone_of(e.cell) == "monster" and names0[e.cell] and names0[e.cell] != "_back":
                    left = [x for x in gs.get("left", []) if t - x[0] < self.GY_LINK_T]
                    left.append((t, self._owner(e.cell), names0[e.cell]))
                    gs["left"] = left[-6:]
                if self.zone_of(e.cell) == "monster" and names0[e.cell]:
                    threading.Timer(0.1, self.battle.refresh).start()   # そのモンスターのボタン（起動効果）を消す
                if self.zone_of(e.cell) == "gy":
                    self.gy_clear(self._owner(e.cell))   # 墓地が空になった
                self._pos.pop(e.cell, None)
                gs.setdefault("gy_sig", {}).pop(e.cell, None)
                self.emit(type="removed", area=0, zone=zone)
                if e.cell in gdet.blank:
                    self._set_blank(e.cell, False)
            elif e.kind == "ignored":
                self.emit(type="ignored", text=f"{zone}: カードではない変化を見送り（{e.reason}。手・影など）", area=0)
            elif self.zone_of(e.cell) == "gy":
                # 墓地: 置かれた・上に重ねられた（一番上の絵が変わる）→ 墓地へ送る演出。名前は見ない
                # 有無の変化だけでは演出しない: 一番上のカードの絵を覚えておき、別のカードに替わった時だけ
                # （手が通った・山をそろえた・ずらしただけで「墓地へ」が出ていた）
                if e.cell not in gdet.blank:
                    self._set_blank(e.cell, True)
                if not had[e.cell]:
                    gdet.names[e.cell] = None
                    gs.setdefault("pend", []).append({"cell": e.cell, "verify": True, "due": t + 0.6})
                sigs = gs.setdefault("gy_sig", {})
                old_sig, new_sig = sigs.get(e.cell), self._gy_sig(gdet, canon, e.cell)
                if new_sig is not None:
                    sigs[e.cell] = new_sig
                if had[e.cell]:
                    sim = self._sig_sim(old_sig, new_sig)
                    # 前の一番上の絵が分かっていなかった（手が重なって撮れなかった）時は、新しい絵が撮れたら替わったとする
                    changed = (sim < self.GY_SAME) if sim is not None else (old_sig is None and new_sig is not None)
                    gs.setdefault("gy_cand", {}).pop(e.cell, None)
                    self._diag(e.cell, s5=f"墓地の一番上: {'別のカード' if changed else '同じカード'}"
                                         f"（似ている度合い {sim:.2f}）" if sim is not None else "墓地の一番上: 比べられない")
                else:
                    changed = True   # 空の墓地に置いた
                if changed and t - gs.setdefault("grave_t", {}).get(e.cell, -99) > 3.0:
                    gs["grave_t"][e.cell] = t
                    self.grave_fx(e.cell)
                    self._diag(e.cell, s6="墓地へ送る演出")
                    self._gy_trigger_fx(gs, e.cell, t)
            elif not had[e.cell] and t < gs.get("distrust", {}).get(e.cell, 0):
                gdet.occupied[e.cell] = False   # 少し前に白くしたら空だったマス: まだ信じない
            elif had[e.cell] and gdet.names[e.cell] == "_back" and self.zone_of(e.cell) in ("monster", "st", "field"):
                # 裏向きだったカードのマスが変わった: 表にした（罠・魔法の発動、反転召喚）かもしれないので見直す。
                # まだ裏向きなら（ずらしただけ）何もしない
                if e.cell not in gdet.blank:
                    self._set_blank(e.cell, True)
                qf = self._fix_orient(gdet, canon, e.cell, e.quad)
                name = self._on_placed(Placement("placed", gs["t_motion"], gs["t_last"], t, 0.0, (0, 0, 0, 0), None),
                                       qf, canon, to_frame, zone, pending_bgm, cell=e.cell,
                                       light=gdet.light_gain(qf), flip_only=True)
                gdet.names[e.cell] = name
                if name and self.zone_of(e.cell) == "monster":
                    threading.Timer(0.05, self.battle.refresh).start()   # 反転召喚: 帯のボタン（起動効果）を出し直す
            elif had[e.cell]:
                # 前からカードがあるマス: ずらした・置き直した・手で遮っただけ。召喚し直さない
                # （一度カードがなくなったのを見てから、新しく置かれた時だけ召喚にする）
                if e.cell not in gdet.blank:
                    self._set_blank(e.cell, True)
                # ただしモンスターの向き（縦 = 攻撃表示、横 = 守備表示）が変わったら、表示形式の変更の演出
                old = self._pos.get(e.cell)
                if self.zone_of(e.cell) == "monster" and e.quad is not None and old is not None \
                        and self._fx_on.get(e.cell, 0) < time.time() \
                        and bool(e.quad.horizontal) != old and not self._hand_over(gdet, canon, e.cell, e.quad) \
                        and bool(self._fix_orient(gdet, canon, e.cell, e.quad).horizontal) != old:
                    # （切り出しの並びで確かめた向きでも変わっていること。枠の色が薄いカードは白い背景と見分けにくく、
                    #  切り出しの枠だけ横長になって「守備表示に変更」と間違えた）
                    self._pos[e.cell] = bool(e.quad.horizontal)
                    self.pos_fx(e.cell, bool(e.quad.horizontal))
                    self._diag(e.cell, o="横" if e.quad.horizontal else "縦",
                               s6="守備表示に変更" if e.quad.horizontal else "攻撃表示に変更")
                    self.emit(type="info", text=f"マス {m.name(e.cell)}: {'守備' if e.quad.horizontal else '攻撃'}表示に変更")
            elif self.zone_of(e.cell) not in ("monster", "st", "field"):
                # 墓地・融合デッキ・デッキは色付きで見え方が変わるうえ、演出もしないので、認識しない
                # （「最後に置いたカード」も変えない）
                gdet.names[e.cell] = None
                self._set_blank(e.cell, True)   # 認識はしないが、背景は消す
                gs.setdefault("pend", []).append({"cell": e.cell, "verify": True, "due": t + 0.6})   # 白くしても空でないか確かめる
            else:
                ev = Placement("placed", gs["t_motion"], gs["t_last"], t, 0.0, (0, 0, 0, 0), None)
                will_blank = gdet.empty_blank is not None and self.config.get("proj_grid") and self.clients("stage") > 0
                if not fired and t - last_fire >= cooldown and self.zone_of(e.cell) in ("monster", "st", "field"):
                    if self.zone_of(e.cell) == "monster" and not will_blank:
                        # モンスターゾーン（マスを白くしない時だけ）は置いた瞬間に召喚の音。白くする時は、枠の色で種類が
                    # 決まってから summon_fx が演出と同時に鳴らす（融合・儀式は先にその演出と音）
                        rec = self._play_place_sound(e.cell)
                        pending.append((ev, rec))
                    # 魔法・罠・フィールドゾーンは置いた瞬間には鳴らさない: 魔法・罠・セットの音は演出と同時に summon_fx で
                    fired, last_fire = True, t
                if gdet.empty_blank is not None and self.config.get("proj_grid") and self.clients("stage") > 0:
                    # マスの文字・色を消して白くしてから、白くなった画像で認識する（0.35 秒後）
                    self._set_blank(e.cell, True)
                    phased = self.zone_of(e.cell) == "monster"
                    if self.zone_of(e.cell) == "st":
                        # 魔法・罠ゾーン: 「あり」と決めた瞬間にセットの演出（回路、前半だけ）と音。伏せたカードの演出は
                        # これだけ（認識を待つと遅い）。表なら、認識の後に魔法・罠の発動の演出を重ねる。認識は演出が消えてから
                        # 演出はマスを白くした後に、本当にカードがあるか（白い見本と違う・手の肌の色がない）を確かめてから
                        # （_recognize_pending の flash_wait）。手が通っただけで「あり」になって演出が出てうるさかった
                        gs.setdefault("pend", []).append({"cell": e.cell, "quad": e.quad, "ev": ev, "zone": zone,
                                                          "canon": canon, "due": t + 0.35, "t_placed": t,
                                                          "t_motion": gs.get("t_last", t), "phased": False,
                                                          "flash_wait": True})
                        continue
                    gs.setdefault("pend", []).append({"cell": e.cell, "quad": e.quad, "ev": ev, "zone": zone,
                                                      "canon": canon, "due": t + 0.35, "t_placed": t,
                                                      "t_motion": gs.get("t_last", t), "phased": phased})
                    continue
                qf = self._fix_orient(gdet, canon, e.cell, e.quad)
                name = self._on_placed(ev, qf, canon, to_frame, zone, pending_bgm, cell=e.cell,
                                       light=gdet.light_gain(qf))
                gdet.names[e.cell] = name
        if recheck:
            self._gy_watch(gs, gdet, canon, t, {e.cell for e in events})
        return last_fire

    def _gy_watch(self, gs: dict, gdet: GridDetector, canon, t: float, done: set[int]) -> None:
        """静かな時の見直し（1.5 秒ごと）で、墓地の一番上の絵が替わっていないかも見る。山の上にそっと重ねた時は
        有無が変わらないので、動きを拾えないと「置いた」にならず、墓地へ送る演出・効果（ギルファー・デーモン、
        ブラック・マジシャン・ガールの数）が出ていなかった。2 回続けて同じ新しい絵なら替わったとする。"""
        sigs, cand = gs.setdefault("gy_sig", {}), gs.setdefault("gy_cand", {})
        for k in range(len(gdet.box)):
            if self.zone_of(k) != "gy" or not gdet.occupied[k] or k in done:
                continue
            sig = self._gy_sig(gdet, canon, k)
            if sig is None:
                continue
            old = sigs.get(k)
            if old is None:
                sigs[k] = sig
                continue
            sim = self._sig_sim(old, sig)
            if sim is None or sim >= self.GY_SAME:
                cand.pop(k, None)
                continue
            c = cand.get(k)
            if c is None or (self._sig_sim(c, sig) or 0) < 0.6:
                cand[k] = sig   # 新しい絵: 次の見直しでも同じなら替わったとする（手が通っただけを除く）
                continue
            cand.pop(k, None)
            sigs[k] = sig
            self._diag(k, s5=f"墓地の一番上: 別のカード（見直しで、似ている度合い {sim:.2f}）")
            if t - gs.setdefault("grave_t", {}).get(k, -99) > 3.0:
                gs["grave_t"][k] = t
                self.grave_fx(k)
                self._diag(k, s6="墓地へ送る演出")
                self._gy_trigger_fx(gs, k, t)

    def _zone_of(self, cx: float, cy: float) -> str:
        with self.lock:
            for z in self.config["zones"]:
                x, y, w, h = z["rect"]
                if x <= cx <= x + w and y <= cy <= y + h:
                    return z["name"]
        return ""

    def _examine(self, ev, roi_img, det: PlacementDetector) -> CardQuad | None:
        """変化した塊の中から「新しく置かれたカード」を探す。無ければ None。
        カードの形でない変化（手・腕・影）だけなら、背景を戻して手がどくのを待つ。"""
        if ev.before is None or ev.before.shape != roi_img.shape:
            return None
        with self.lock:
            card_px = float(self.config.get("card_long_px") or 0)
        quads = find_cards(ev.before, roi_img)
        cards = [q for q in quads if not card_like(q, card_px)]
        # 置かれたか取り除かれたか: その場所がいま机の色に見えるなら「取り除かれた跡」
        # （起動時の机と比べると、デュエル途中で起動した時に元からあったカードを取ると誤判定する）
        color = table_color(roi_img)
        placed = [q for q in cards if table_fraction(roi_img, q, color) < 0.5]
        if placed:
            if card_px > 0:   # 複数あれば、覚えた大きさに一番近いもの
                return min(placed, key=lambda q: abs(q.long_px - card_px))
            return placed[0]
        if cards or ev.kind == "removed":
            self.emit(type="removed", area=round(ev.area_ratio * 100, 2))
            return None
        det.reject()
        reason = card_like(quads[0], card_px) if quads else "変化が小さい"
        self.emit(type="ignored", text=f"カードではない変化を見送り（{reason}。手・腕・影など）",
                  area=round(ev.area_ratio * 100, 2))
        return None

    def _on_placed(self, ev, quad: CardQuad, img, to_frame, zone: str, pending_bgm, cell: int | None = None,
                   light: np.ndarray | None = None, flip_only: bool = False) -> str | None:
        """切り出して照合し、演出を流す。認識したカード名（不明なら None）を返す。
        img は quad の座標系の画像、to_frame はその座標 → 画像全体比 0〜1 の変換。"""
        if cell is not None:
            self._card_t[cell] = time.time()   # 置いた順（カード別の演出の対象: 「直前に出したモンスター」など）
        t0 = time.perf_counter()
        warp = warp_card(img, quad)
        if light is not None:
            # 場所ごとの光の違いを補正（マス目全体の平均的な光で見た色・明るさに揃える）
            warp = np.clip(warp.astype(np.float32) * light, 0, 255).astype(np.uint8)
        corners = to_frame(quad.corners)
        with self.lock:
            samples = list(self.config.get("type_samples") or [])
        # まず枠の色で種類（モンスター・魔法・罠）を見分け、同じ種類の登録カードの中で絵柄を比べる
        pre_type, ab, _ = classify(warp, samples)
        self._shoot(cell, img, warp)
        # 種類を先に決めて、その種類の登録カードの中だけで名前を照合する（マス目の時）:
        #   魔法・罠ゾーン: 白で割った枠の色で 裏向き / 魔法 / 罠。裏向きなら名前は照合しない
        #   モンスターゾーン: モンスター（と裏面。裏守備で置くことがある）
        #   フィールドゾーン: 魔法（と裏面）
        role0 = self.zone_of(cell) if cell is not None and self.grid_det is not None else None
        st_type, allowed, st_bs = None, None, None
        if role0 == "st" and cell in self.grid_det.blank and img.shape == self.grid_det.empty.shape:
            # 色が薄い（彩度 15 未満）= 裏面（茶・黒の渦）、緑み（a < 0）= 魔法、赤紫（a ≥ 0）= 罠。
            # 測った値: 裏 (6, 0)、罠 (27, −30)、魔法 (−30, −18)
            abst = self._frame_ab(self.grid_det, img, quad)
            with self.lock:
                pat_back = self.library.is_back(warp)
                st_bs = self.library.back_scores(warp)   # (裏面にいちばん近い, 表の登録にいちばん近い)
            if pat_back:
                # まず表か裏かを模様で決める（裏面の登録に近く、表の登録より 0.05 以上近い）。裏面は盤面の光で茶色・赤みに
                # 写り、色だけだと「罠」としていた（2026-12-18 の記録: 裏面の模様 0.49 以上、表のカード 0.28 以下）
                st_type = "裏向き"
                self._diag(cell, s3="裏向き（裏面の模様）")
                allowed = {"back"}
            elif abst is not None:
                pale = bool(np.hypot(*abst) < 15.0)
                if pale and not self._st_is_back(abst, warp):
                    # 色は薄いが、裏面の模様ではない（暗い表のカード）: 魔法・罠の中で照合して決める
                    st_type = None
                    self._diag(cell, s3="魔法か罠（枠の色は薄いが、裏面の模様ではない）")
                    allowed = {SPELL, TRAP}
                else:
                    st_type = "裏向き" if pale else (SPELL if abst[0] < 0 else TRAP)
                    cw = "色が薄く、裏面の模様" if st_type == "裏向き" else ("緑" if st_type == SPELL else "赤紫")
                    self._diag(cell, s3=f"{'裏向き' if st_type == '裏向き' else TYPE_LABELS[st_type]}（枠の色は{cw}）")
                    allowed = {"back"} if st_type == "裏向き" else {st_type}
        elif role0 == "st":
            allowed = {SPELL, TRAP, "back"}
        elif role0 == "monster":
            allowed = {MONSTER, "back"}
        kinds, ab_mon = None, None
        if role0 == "monster" and cell in self.grid_det.blank and img.shape == self.grid_det.empty.shape:
            # モンスターゾーン: 白で割った枠の色で種類（通常・効果・融合・儀式）を見て、その種類のカードの中で先に照合する
            # （決まらなければモンスター全部で比べ直す。library.match の kinds）
            ab_mon = self._frame_ab(self.grid_det, img, quad)
            if ab_mon is not None:
                kinds = {monster_kind_wb(ab_mon)}
        elif role0 == "field":
            allowed = {SPELL, "back"}
        with self.lock:
            self.last_warp, self.last_warp_seq = warp, self.last_warp_seq + 1
            self.last_long_px = quad.long_px
            self.last_quad = corners.round(4).tolist()
            auto = self.auto_register
            if not auto:
                if st_type == "裏向き":   # 裏向きと色で分かった: 名前は照合しない
                    m = Match("_back", 1.0, 0.0, "_back", False)
                else:
                    m = self.library.match(warp, pre_type, allowed=allowed, kinds=kinds,
                                           upright=cell is not None and self.grid_det is not None and not quad.horizontal)
                    if role0 == "st" and m.name is None and st_bs is not None and st_bs[0] >= 0.25 and st_bs[0] >= st_bs[1]:
                        # 名前が分からず、表のどの登録カードよりも裏面に近い: 影・切り出しのずれで模様の点数が足りない裏面
                        # （2026-12-18 の記録: 裏面なのに「罠」になったもの 裏面 0.30〜0.34・表 0.21〜0.22）
                        st_type = "裏向き"
                        m = Match("_back", st_bs[0], st_bs[1], "_back", False)
                        self._diag(cell, s3=f"裏向き（表のどのカードより裏面に近い {st_bs[0]:.2f} ≥ {st_bs[1]:.2f}）")
        if auto:
            with self.lock:
                path = self.library.save_sample(auto, warp)
                self._learn_card_size(quad.long_px)
                self.last_text = f"登録: {path.stem}"
            self.emit(type="register", name=auto, file=path.name, aspect_ok=bool(quad.aspect_ok))
            return auto
        recog_ms = (time.perf_counter() - t0) * 1000
        if not auto:
            rng = ("" if allowed is None else
                   "（" + "・".join({"back": "裏面", MONSTER: "モンスター", SPELL: "魔法", TRAP: "罠"}[t_]
                                    for t_ in (MONSTER, SPELL, TRAP, "back") if t_ in allowed) + "の中で）")
            if kinds and m.name and m.name != "_back" and self.library.kinds.get(m.name) in kinds:
                rng = f"（{next(iter(kinds))}モンスターの中で）"
            if st_type is None:
                self._diag(cell, s3=f"{TYPE_LABELS.get(pre_type, pre_type)}（枠の色は{color_word(ab)}っぽい）")
            self._diag(cell, s4=("裏向き（色で判定。名前は照合しない）" if st_type == "裏向き" else
                                 f"{label(m.name)}（{m.score:.2f}）{rng}" if m.name else
                                 f"不明（近いのは {label(m.candidate)} {m.score:.2f}）{rng}" if m.candidate else f"不明{rng}"))
        if m.name is None and m.candidate == "_back" and m.score >= BACK_MIN:
            m = dataclasses.replace(m, name="_back")   # 裏向きは少し低いスコアでも裏向きとする（表にした時の発動に使う）
        if flip_only and m.name == "_back":
            self._diag(cell, s4="裏向き（まだ表になっていない）", s5="—", s6="（ずらしただけ。何もしない）")
            return "_back"   # 裏向きのまま（ずらしただけ）
        if flip_only and (cell is None or self.zone_of(cell) == "monster"):
            self._play_place_sound(cell)   # 表にした: 置いた時と同じ音から（魔法・罠ゾーンは summon_fx が演出と同時に鳴らす）
        # 種類: 認識できたカードは登録画像の種類（置いた時の枠の色はプロジェクターの光で外れることがある）。
        # 登録画像の種類が分からない・カードが不明なら、最初に枠の色で見分けた種類で言う
        ctype = MONSTER if m.name == "_back" else (self.library.type_of(m.name) or pre_type)
        role = self.zone_of(cell) if cell is not None else "monster"
        ab_wb = None
        if role == "monster" and cell is not None and self.grid_det is not None and cell in self.grid_det.blank:
            # モンスターゾーン: 枠の色はカードの輪郭の内側で測り直す（横向きなどで切り出しがずれると、木目や絵の色を測っていた）
            ab2 = ab_mon if ab_mon is not None else \
                (self._frame_ab(self.grid_det, img, quad) if img.shape == self.grid_det.empty.shape else None)
            if ab2 is not None:
                ab_wb = ab2
                self._diag(cell, s3=f"モンスター（枠の色は{ {'通常': '黄土', '効果': '橙', '融合': '紫', '儀式': '青'}[monster_kind_wb(ab2)] }っぽい）")
        # 融合モンスター（枠が紫）: 登録画像があればその枠の色、なければ置いた時の枠の色で見分ける
        # カード名が決まらなくても、いちばん近い候補が融合モンスターで、2位よりはっきり近ければ融合とする
        # （プロジェクターの光で照合のスコアが 0.75 に届かないことが多く、枠の色だけでは光の加減で外れたため）
        mk_color = monster_kind_wb(ab_wb) if ab_wb is not None else monster_kind(ab)   # 枠の色から見たモンスターの種類
        cand_fusion = m.name is None and bool(self.library.fusion_of(m.candidate)) and \
            m.score >= 0.4 and m.score - m.second >= 0.08 and mk_color in ("融合", "効果")   # 色がはっきり別（通常・儀式）なら色を信じる
        if role == "st" and m.name != "_back":
            # 魔法・罠ゾーンに置かれるのは魔法・罠だけ。上で白で割った枠の色から決めた種類を使う。測れなければ
            # 枠の色をモンスターと見間違えた時だけ、魔法（緑）・罠（赤紫）の見本の近い方
            if st_type in (SPELL, TRAP):
                ctype = st_type
            elif ctype == MONSTER and not (m.name and self.library.type_of(m.name) == MONSTER):
                from .card_type import DEFAULT_SAMPLES
                ctype = min((t_ for t_ in DEFAULT_SAMPLES if t_[0] in (SPELL, TRAP)),
                            key=lambda t_: (ab[0] - t_[1]) ** 2 + (ab[1] - t_[2]) ** 2)[0]
        if role == "monster" and m.name != "_back" and not (m.name and self.library.type_of(m.name) in (SPELL, TRAP)):
            # モンスターゾーンに置かれるのはモンスターだけ。枠の色を魔法・罠と見間違えてもモンスターとして扱う
            ctype = MONSTER
        fusion = m.name != "_back" and ctype == MONSTER and (
            cand_fusion or (self.library.fusion_of(m.name) if m.name and self.library.fusion_of(m.name) is not None
                            else mk_color == "融合"))
        try:   # 調べる用: 置いた時の切り出し画像を残す（最新 40 枚）
            dd = self.assets / ".cache" / "warps"
            dd.mkdir(parents=True, exist_ok=True)
            tag = f"{time.strftime('%H%M%S')}_{cell}_a{ab[0]:.0f}_b{ab[1]:.0f}" + \
                (f"_wa{ab_wb[0]:.0f}_wb{ab_wb[1]:.0f}" if ab_wb is not None else "") + f"_{mk_color}_{'F' if fusion else 'n'}"
            cv2.imwrite(str(dd / f"{tag}.png"), warp)
            if ab_wb is not None and getattr(self, "_ring_vis", None) is not None:
                cv2.imwrite(str(dd / f"{tag}_wb.png"), self._ring_vis)
            for old in sorted(dd.glob("*.png"))[:-60]:
                old.unlink()
        except Exception:
            pass
        if role == "field" and m.name != "_back":
            ctype = FIELD   # フィールドゾーンに表向きで出たカードはフィールドカード
        # 演出するのは: モンスター → モンスターゾーン、魔法・罠 → モンスター/魔法・罠/フィールドゾーン、
        # 裏向き（セット）→ モンスター/魔法・罠ゾーン。墓地・デッキでは何もしない
        fx = cell is None or (role == "monster") or (role in ("st", "field") and ctype in (SPELL, TRAP, FIELD)) \
            or (role in ("st", "field") and m.name == "_back")
        src = ("裏向き" if m.name == "_back" else "フィールドゾーン" if role == "field"
               else "登録画像" if m.name and self.library.type_of(m.name) else "枠の色")
        kind5 = TYPE_LABELS.get(ctype, 'フィールド') if m.name != '_back' else 'セット'
        if ctype == MONSTER and m.name != "_back":
            # どの種類のモンスターか（通常・効果・融合・儀式）。融合の判定（fusion）と食い違わないようにする
            reg_ab = self.library.frame_of(m.name) if m.name else None
            mk = monster_kind(reg_ab) if reg_ab is not None else mk_color
            if fusion:
                mk, how = "融合", ("登録画像" if m.name else f"候補 {label(m.candidate)}" if cand_fusion else "枠の色")
            else:
                if mk == "融合":
                    mk = "効果"
                how = "登録画像" if reg_ab is not None else "枠の色"
            kind5 = f"{mk}モンスター"
            src = how
        self._diag(cell, s4=("裏向き" if m.name == "_back" else self.cell_diag.get(cell, {}).get("s4")) if cell is not None else None,
                   s5=f"{kind5}（{src}から）",
                   s6=(self.voice_line(m.name, bool(quad.horizontal), ctype, fusion) if fx else "（このゾーンでは何も言わない）")
                   + ("　※表にした" if flip_only else ""))
        if cell is not None and role == "monster":
            self._pos[cell] = bool(quad.horizontal)   # 向きを覚える（後で縦⇄横にしたら表示形式の変更）
        if fx:
            # 魔法・罠ゾーンは 魔法・罠・セット の3つだけ。裏向きを横に置いても守備表示（モンスター）にしない
            self.summon_fx(m.name, cell, defense=bool(quad.horizontal) and role == "monster", ctype=ctype, fusion=fusion,
                           mkind=kind5[:-5] if kind5.endswith("モンスター") else None)
        pose = ("横" if quad.horizontal else "縦") + ("・上下逆" if m.flipped else "") \
            + (f"・{TYPE_LABELS.get(ctype, 'フィールド')}" if m.name != "_back" else "")
        result, sound, video = ("unknown" if m.name is None else "card"), None, None
        if m.name is not None:
            eff = self.effect_for(m.name)
            if eff["sound"] and self.bank.playing(BGM) == eff["sound"]:
                result = "same-bgm"   # 同じカードを置き直しただけなら最初から流し直さない
            else:
                if eff["sound"] and not self._pinch_on and not self.ace_key_of(m.name):   # ピンチ・切り札の曲の間は流さない
                    rec = self.bank.play(eff["sound"], channel=BGM, gain=eff["gain"])
                    sound = eff["sound"]
                else:
                    rec = None
                if eff["video"]:
                    video = eff["video"]
                    self.emit(type="stage", action="play", video=video)
        else:
            rec = None
        with self.lock:
            self.last_text = (f"{label(m.name)} {m.score:.2f}" if m.name
                              else f"不明（{label(m.candidate)} {m.score:.2f}）") \
                + (f"・{TYPE_LABELS.get(ctype, 'フィールド')}" if m.name != "_back" else "")
        self.emit(type="card", result=result, name=m.name, label=label(m.name) if m.name else "不明",
                  candidate=label(m.candidate), score=round(m.score, 3), second=round(m.second, 3),
                  pose=pose, zone=zone, recog_ms=round(recog_ms, 1), sound=sound, video=video,
                  aspect_ok=bool(quad.aspect_ok))
        self._inbox_placed(cell=cell, zone=zone, warp=warp, m=m, kind5=kind5, st_type=st_type,
                           flip_only=flip_only, recog_ms=recog_ms)   # 登録の受け箱・認識の履歴（/admin）
        row = [time.strftime("%Y-%m-%d %H:%M:%S"), result, m.name or "", m.candidate, f"{m.score:.3f}",
               f"{m.second:.3f}", int(m.flipped), int(quad.horizontal), int(quad.aspect_ok),
               f"{recog_ms:.2f}", "", video or "", zone]
        if rec is not None:
            pending_bgm.append((ev, rec, row))
        else:
            self.rlog.writerow(row)
            self.rlog_file.flush()
        return m.name

    def _log_latency(self, ev, rec) -> None:
        motion = (ev.t_last_motion - ev.t_motion) * 1000
        settle_wait = (ev.t_settle - ev.t_last_motion) * 1000
        to_play = (rec.t_request - ev.t_settle) * 1000
        to_dac = (rec.t_dac - rec.t_request) * 1000
        system = (rec.t_dac - ev.t_last_motion) * 1000
        self.log.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), ev.kind, rec.name, f"{motion:.1f}",
                           f"{settle_wait:.1f}", f"{to_play:.2f}", f"{to_dac:.1f}", f"{system:.1f}",
                           f"{ev.area_ratio * 100:.2f}"])
        self.log_file.flush()
        self.emit(type="placed", system_ms=round(system, 1), area=round(ev.area_ratio * 100, 2))

    # ---- Web 画面向けのスナップショット ---------------------------------------------------------
    def state(self) -> dict:
        with self.lock:
            return {
                "config": dict(self.config),
                "status": dict(self.status),
                "last_quad": self.last_quad,
                "last_text": self.last_text,
                "last_warp_seq": self.last_warp_seq,
                "auto_register": self.auto_register,
                "lp": self.lp_state(),
                "media_port": getattr(self, "media_port", 0),
                "grid": self.grid_view(),
                "boot": self.boot,
                "touch_buttons": self.touch_buttons(),
                "touch_cover": [round(c, 2) for c in self.touch.cover] if self.touch else [],
                "touch_guard": [round(c, 2) for c in self.touch.guards.cover] if self.touch else [],
                "touch_spoiled": list(self.touch.spoiled) if self.touch else [],
                "lp_pending": list(self.lp_pending),
                "duel_phase": self.duel_phase,
                "stage_clients": self.clients("stage"),
                "blank_ref": bool(self.grid_det is not None and self.grid_det.empty_blank is not None),
                "blank_cells": sorted(self.stage_cell(k) for k in self.grid_det.blank) if self.grid_det else [],
            }

    def _shoot(self, cell: int | None, canon, warp) -> None:
        """認識した時の画像を覚える: マス（周りを少し含む）・切り出したカード・絵の部分（表向きの時に /cells で出す）。"""
        g = self.grid_det
        if cell is None or g is None or canon is None or canon.shape[:2] != g.empty.shape[:2]:
            return
        x0, y0, x1, y1 = g.box[cell]
        m = int(g.model.cell_side * 0.12)
        H_, W_ = canon.shape[:2]
        area = canon[max(0, y0 - m):min(H_, y1 + m), max(0, x0 - m):min(W_, x1 + m)].copy()
        from .recognizer import ART_BOX, CARD_W, CARD_H
        ax0, ay0, ax1, ay1 = ART_BOX
        art = warp[int(ay0 * CARD_H):int(ay1 * CARD_H), int(ax0 * CARD_W):int(ax1 * CARD_W)].copy()
        with self.lock:
            self.cell_shots[cell] = {"area": area, "card": warp.copy(), "art": art,
                                     "seq": self.cell_shots.get(cell, {}).get("seq", 0) + 1}

    def cell_shot_png(self, cell: int, kind: str) -> bytes | None:
        with self.lock:
            img = (self.cell_shots.get(cell) or {}).get(kind)
        if img is None or not isinstance(img, np.ndarray) or img.size == 0:
            return None
        ok, buf = cv2.imencode(".png", img)
        return buf.tobytes() if ok else None

    def last_warp_png(self) -> bytes | None:
        with self.lock:
            warp = self.last_warp
        if warp is None:
            return None
        ok, buf = cv2.imencode(".png", warp)
        return buf.tobytes() if ok else None

    # ---- 登録の受け箱・認識の履歴（inbox.py、/admin）。失敗しても検知は止めない ----
    def _inbox_placed(self, **kw) -> None:
        try:
            from . import inbox
            inbox.on_placed(self, **kw)
        except Exception as e:
            print(f"[inbox] {e}", flush=True)

    def _inbox_event(self, event: dict) -> None:
        try:
            from . import inbox
            inbox.on_event(self, event)
        except Exception as e:
            print(f"[inbox] {e}", flush=True)
