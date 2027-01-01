"""カメラ確認スクリプト。

使い方:
  # 1. 接続中のカメラを列挙（名前 + OpenCVで開けるインデックス + スナップショット）
  python scripts/camera_check.py --list

  # 2. 指定デバイスでプレビュー（fps を画面に表示）
  python scripts/camera_check.py --device 1 --width 1280 --height 720 --fps 60

  # 3. 解像度/fps の組み合わせを自動で実測（表示なし）
  python scripts/camera_check.py --device 1 --bench

  # ffmpeg 経由で取り込む（OpenCV で 60fps が出ないときの比較用）
  python scripts/camera_check.py --device 1 --backend ffmpeg --width 1280 --height 720 --fps 60

プレビュー中のキー: q / ESC = 終了
"""

from __future__ import annotations

import argparse
import re
import shutil
import statistics
import subprocess
import sys
import time

import cv2
import numpy as np

BENCH_MODES = [
    (1280, 720, 60),
    (1920, 1080, 30),
    (1280, 720, 30),
    (640, 480, 60),
    (640, 480, 30),
]


# ---------------------------------------------------------------------------
# デバイス列挙
# ---------------------------------------------------------------------------

def list_avfoundation_names() -> list[tuple[int, str]]:
    """ffmpeg で AVFoundation のビデオデバイス名を取得する（画面キャプチャは除外）。"""
    if not shutil.which("ffmpeg"):
        return []
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
        capture_output=True, text=True,
    )
    names = []
    in_video = False
    for line in proc.stderr.splitlines():
        if "AVFoundation video devices" in line:
            in_video = True
            continue
        if "AVFoundation audio devices" in line:
            break
        m = re.search(r"\[(\d+)\] (.+)$", line)
        if in_video and m and "Capture screen" not in m.group(2):
            names.append((int(m.group(1)), m.group(2).strip()))
    return names


def probe_opencv_indices(max_index: int = 5) -> list[tuple[int, np.ndarray]]:
    found = []
    for idx in range(max_index + 1):
        cap = cv2.VideoCapture(idx, (cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_DSHOW))
        if not cap.isOpened():
            # AVFoundation のインデックスは 0 から連番なので、開けなければ以降も存在しない
            cap.release()
            break
        frame = None
        # 起動直後は露出が安定せず黒いことがあるので数フレーム捨てる
        for _ in range(10):
            ok, f = cap.read()
            if ok:
                frame = f
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        cap.release()
        print(f"  OpenCV index {idx}: opened  default={w}x{h} reported_fps={fps:.1f}")
        if frame is not None:
            found.append((idx, frame))
    return found


def cmd_list() -> None:
    print("== AVFoundation ビデオデバイス（ffmpeg 調べ）==")
    names = list_avfoundation_names()
    if names:
        for idx, name in names:
            print(f"  [{idx}] {name}")
    else:
        print("  (ffmpeg が無いか、デバイスが見つかりません)")
    print("※ OpenCV のインデックスは通常この順番と一致しますが、保証はありません。")
    print("  下のスナップショットで目視確認してください。\n")

    print("== OpenCV で開けるインデックス ==")
    found = probe_opencv_indices()
    if not found:
        print("  開けるカメラがありません。カメラの接続と、ターミナルのカメラ権限を確認してください。")
        print("  （システム設定 > プライバシーとセキュリティ > カメラ）")
        return

    tiles = []
    for idx, frame in found:
        tile = cv2.resize(frame, (480, int(480 * frame.shape[0] / frame.shape[1])))
        cv2.putText(tile, f"index {idx}", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 5)
        cv2.putText(tile, f"index {idx}", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 255), 2)
        tiles.append(tile)
    h = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, h - t.shape[0], 0, 4, cv2.BORDER_CONSTANT) for t in tiles]
    cv2.imshow("camera_check --list (press any key)", np.hstack(tiles))
    cv2.waitKey(0)
    cv2.destroyAllWindows()


# ---------------------------------------------------------------------------
# キャプチャ（OpenCV / ffmpeg）
# ---------------------------------------------------------------------------

class OpenCVSource:
    def __init__(self, device: int, width: int, height: int, fps: int):
        self.cap = cv2.VideoCapture(device, (cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_DSHOW))
        if not self.cap.isOpened():
            raise RuntimeError(f"OpenCV でデバイス {device} を開けませんでした"
                               "（接続 / ターミナルのカメラ権限を確認）")
        # UVC カメラは高解像度/高fpsを MJPG でしか出さないことが多い（AVFoundation では無視される場合あり）
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, fps)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def describe(self) -> str:
        w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        return f"opencv reported={w}x{h}@{fps:.1f}"

    def read(self):
        ok, frame = self.cap.read()
        return frame if ok else None

    def release(self):
        self.cap.release()


class FFmpegSource:
    """ffmpeg -f avfoundation の生フレームをパイプで受け取る。"""

    def __init__(self, device: int, width: int, height: int, fps: int):
        if not shutil.which("ffmpeg"):
            raise RuntimeError("ffmpeg が見つかりません（brew install ffmpeg）")
        self.width, self.height, self.fps = width, height, fps
        self.frame_bytes = width * height * 3
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-f", "avfoundation", "-framerate", str(fps), "-video_size", f"{width}x{height}",
            # 既定の yuv420p は多くの Mac カメラで非対応。uyvy422 は内蔵/UVC とも対応が多い
            "-pixel_format", "uyvy422",
            "-i", f"{device}:none",
            # 出力側でフレームを複製/間引きさせない（実 fps と遅延を正しく測るため）
            "-fps_mode", "passthrough",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
        ]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=self.frame_bytes)

    def describe(self) -> str:
        return f"ffmpeg requested={self.width}x{self.height}@{self.fps}"

    def read(self):
        buf = self.proc.stdout.read(self.frame_bytes)
        if len(buf) < self.frame_bytes:
            return None
        return np.frombuffer(buf, np.uint8).reshape(self.height, self.width, 3)

    def release(self):
        self.proc.kill()
        self.proc.wait()


def open_source(backend: str, device: int, width: int, height: int, fps: int):
    if backend == "ffmpeg":
        return FFmpegSource(device, width, height, fps)
    return OpenCVSource(device, width, height, fps)


# ---------------------------------------------------------------------------
# 計測
# ---------------------------------------------------------------------------

def summarize(intervals_ms: list[float]) -> str:
    if len(intervals_ms) < 2:
        return "フレームが取得できませんでした"
    s = sorted(intervals_ms)
    mean = statistics.fmean(s)
    p95 = s[int(len(s) * 0.95) - 1]
    return (f"measured_fps={1000 / mean:5.1f}  interval mean={mean:5.1f}ms "
            f"p95={p95:5.1f}ms max={s[-1]:5.1f}ms  (n={len(s)})")


def cmd_preview(args) -> None:
    src = open_source(args.backend, args.device, args.width, args.height, args.fps)
    print(src.describe())
    intervals: list[float] = []
    recent: list[float] = []
    last = None
    first_frame_shape = None
    try:
        while True:
            frame = src.read()
            now = time.perf_counter()
            if frame is None:
                print("フレーム取得に失敗しました")
                break
            if first_frame_shape is None:
                first_frame_shape = frame.shape
                print(f"actual frame size={frame.shape[1]}x{frame.shape[0]}")
            if last is not None:
                dt = (now - last) * 1000
                intervals.append(dt)
                recent.append(dt)
                recent = recent[-30:]
            last = now

            view = frame.copy()
            if recent:
                fps = 1000 / statistics.fmean(recent)
                text = f"{fps:5.1f} fps  {frame.shape[1]}x{frame.shape[0]}  [{args.backend}]"
                cv2.putText(view, text, (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 6)
                cv2.putText(view, text, (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 2)
            cv2.imshow("camera_check (q to quit)", view)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
    finally:
        src.release()
        cv2.destroyAllWindows()
    # 表示処理込みの値。立ち上がりの不安定な区間は除外する
    print("[preview, imshow込み] " + summarize(intervals[30:]))


def measure(backend: str, device: int, width: int, height: int, fps: int, seconds: float) -> None:
    try:
        src = open_source(backend, device, width, height, fps)
    except RuntimeError as e:
        print(f"{width}x{height}@{fps}: {e}")
        return
    try:
        # ウォームアップ（露出調整・ネゴシエーション）
        frame = None
        t_end = time.perf_counter() + 1.0
        while time.perf_counter() < t_end:
            frame = src.read()
            if frame is None:
                break
        if frame is None:
            print(f"req {width}x{height}@{fps:<2}: フレーム取得失敗")
            return
        intervals = []
        last = time.perf_counter()
        t_end = last + seconds
        while last < t_end:
            if src.read() is None:
                break
            now = time.perf_counter()
            intervals.append((now - last) * 1000)
            last = now
        print(f"req {width}x{height}@{fps:<2} -> got {frame.shape[1]}x{frame.shape[0]}  "
              f"{src.describe()}  {summarize(intervals)}")
    finally:
        src.release()


def main() -> None:
    p = argparse.ArgumentParser(description="card-fx カメラ確認")
    p.add_argument("--list", action="store_true", help="カメラを列挙してスナップショット表示")
    p.add_argument("--device", type=int, default=0, help="デバイス番号（--list で確認）")
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--backend", choices=["opencv", "ffmpeg"], default="opencv")
    p.add_argument("--bench", action="store_true", help="複数モードを表示なしで実測")
    p.add_argument("--seconds", type=float, default=5.0, help="--bench の1モードあたり計測秒数")
    args = p.parse_args()

    if args.list:
        cmd_list()
    elif args.bench:
        print(f"== bench device={args.device} backend={args.backend} ({args.seconds}s/モード) ==")
        for w, h, f in BENCH_MODES:
            measure(args.backend, args.device, w, h, f, args.seconds)
            time.sleep(0.5)  # 直前のセッション解放を待たないと次の open が失敗することがある
    else:
        cmd_preview(args)


if __name__ == "__main__":
    sys.exit(main())
