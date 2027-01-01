"""カメラ取り込み。

別スレッドで読み続けて「最新の1フレーム」だけを保持する。
メイン側の処理が遅れても古いフレームが溜まらないので、遅延が積み上がらない。
"""

from __future__ import annotations

import threading
import time

import cv2
import numpy as np

from .osdep import camera_backends


class Camera:
    def __init__(self, device: int, width: int, height: int, fps: int):
        for backend in camera_backends():
            self.cap = cv2.VideoCapture(device, backend)
            if self.cap.isOpened():
                break
        if not self.cap.isOpened():
            raise RuntimeError(f"デバイス {device} を開けませんでした（接続 / カメラの使用の許可を確認）")
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, fps)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self._cond = threading.Condition()
        self._frame: np.ndarray | None = None
        self._t = 0.0
        self._seq = 0
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while self._running:
            try:
                ok, frame = self.cap.read()
            except cv2.error:
                ok, frame = False, None
            t = time.perf_counter()  # read() が返った時刻 ≒ フレームが手元に届いた時刻
            if not ok:
                time.sleep(0.005)
                continue
            with self._cond:
                self._frame, self._t = frame, t
                self._seq += 1
                self._cond.notify_all()

    def read(self, last_seq: int, timeout: float = 1.0) -> tuple[np.ndarray | None, float, int]:
        """last_seq より新しいフレームを待って (frame, 取得時刻, seq) を返す。"""
        with self._cond:
            self._cond.wait_for(lambda: self._seq != last_seq or not self._running, timeout)
            return self._frame, self._t, self._seq

    def release(self) -> None:
        self._running = False
        self._thread.join(timeout=1.0)
        if self._thread.is_alive():
            return   # read() が固まったまま。ここで release すると落ちることがあるので、開き直しは新しい cap で行う
        self.cap.release()
