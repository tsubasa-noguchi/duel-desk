"""フレーム差分による「何か置かれた」検知。

縮小したカラー画像で軽く処理する（グレーだと、マットと明るさが同じで色だけ違うカードを見落とすため）。状態は2つ:
  IDLE   : 静止中。前フレームとの差分（動き）が出たら MOVING へ
  MOVING : 手などが動いている。動きが settle_frames フレーム続けて止まったら、
           「動き出す前の背景」と比べて変化した塊を調べる
変化した塊を「空の机」（起動時/背景リセット時の画像）と比べ、
  空の机と違う → 何かが置かれた (PLACED)
  空の机に戻った → 何かが取られた (REMOVED)
と区別する。手が入って何も置かずに出ていった場合は変化が無いので何も返さない。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class DetectorConfig:
    proc_width: int = 320          # 処理用に縮小する幅(px)
    pixel_thresh: int = 25         # 画素の色差（BGR の最大）がこれ以上なら「変化あり」
    motion_ratio: float = 0.004    # 前フレーム比で変化画素がこの割合を超えたら「動いている」
    min_motion_frames: int = 2     # これ未満しか動かなかったらノイズ（ちらつき・影）とみなす
    settle_frames: int = 2         # 動きがこのフレーム数止まったら判定する
    min_area_ratio: float = 0.01   # 変化領域（最大の塊）がこの割合未満なら無視（ROI 比）
    max_area_ratio: float = 0.3    # これを超える変化はカードではない（腕・体・照明）として無視
    occupied_ratio: float = 0.5    # 塊の中で空の机と違う画素がこの割合以上なら「置かれた」
    bg_alpha: float = 0.05         # 静止中に背景を現在フレームへ寄せる速さ（照明の緩い変化に追従）
    hold_frames: int = 150         # reject() 後、この間は「置く前の画像」を固定する（手がどくのを待つ, 30fps で5秒）
    warmup_frames: int = 30        # 起動/リセット直後、机が静止してからこのフレーム数は背景を取り直し続ける（自動露出の安定待ち）


@dataclass
class Placement:
    kind: str             # "placed" / "removed"
    t_motion: float       # 動きが始まったフレームの取得時刻
    t_last_motion: float  # 最後に動いていたフレームの取得時刻（≒ 手が止まった/離れた瞬間）
    t_settle: float       # 静止と判定したフレームの取得時刻
    area_ratio: float
    bbox: tuple[int, int, int, int]  # ROI 内の元解像度座標 (x, y, w, h)
    before: np.ndarray    # 動き出す直前の ROI（元解像度・カラー）。カードの切り出しに使う


class PlacementDetector:
    def __init__(self, cfg: DetectorConfig):
        self.cfg = cfg
        self.state = "IDLE"
        self.bg: np.ndarray | None = None
        self.empty: np.ndarray | None = None  # 何も置かれていない机
        self.prev: np.ndarray | None = None
        self.still_roi: np.ndarray | None = None  # 最後に静止していたフレームの ROI（元解像度）
        self._bg_prev: np.ndarray | None = None   # reject() で戻すための、直前の判定前の背景
        self._still_prev: np.ndarray | None = None
        self.last_cur: np.ndarray | None = None   # 直前の判定に使った縮小画像
        self.hold = 0
        self.still = 0
        self.motion_frames = 0
        self.t_motion = 0.0
        self.t_last_motion = 0.0
        self.scale = 1.0
        self.warmup = cfg.warmup_frames
        # デバッグ表示用
        self.motion_value = 0.0
        self.change_value = 0.0
        self.last_reject = ""

    def reset(self) -> None:
        """背景と「空の机」を取り直す。机に何も置いていない状態で呼ぶ。"""
        self.bg = None

    def reject(self) -> None:
        """直前の PLACED/REMOVED はカードではなかった（手・影など）。背景を動く前に戻し、
        手がどいた時に「手と一緒に置かれたカード」を見つけられるようにする。"""
        if self._bg_prev is not None:
            self.bg, self.still_roi = self._bg_prev, self._still_prev
            self.hold = self.cfg.hold_frames

    def _prep(self, roi: np.ndarray) -> np.ndarray:
        self.scale = self.cfg.proc_width / roi.shape[1]
        h = max(1, int(roi.shape[0] * self.scale))
        small = cv2.resize(roi, (self.cfg.proc_width, h), interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(small, (5, 5), 0).astype(np.float32)

    def _diff_mask(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        # 自動露出・ホワイトバランスで全体が変わった分はチャンネルごとに差し引く（カードがあっても崩れにくい中央値で）
        d = a - b
        d = np.abs(d - np.median(d.reshape(-1, 3)[::7], axis=0)).max(axis=2)
        return (d > self.cfg.pixel_thresh).astype(np.uint8)

    def update(self, roi: np.ndarray, t: float) -> Placement | None:
        cur = self._prep(roi)
        if self.bg is None or self.bg.shape != cur.shape:
            self.warmup = self.cfg.warmup_frames
        if self.warmup > 0:
            # 手などが動いている間は「空の机」を確定させない（写り込んだ手を机として覚えないように）
            if self.prev is not None and self.prev.shape == cur.shape:
                self.motion_value = float(self._diff_mask(cur, self.prev).mean())
                if self.motion_value > self.cfg.motion_ratio:
                    self.warmup = self.cfg.warmup_frames
            self.warmup -= 1
            self.bg, self.empty, self.prev = cur.copy(), cur.copy(), cur
            self.still_roi = roi
            self.state = "WARMUP" if self.warmup else "IDLE"
            return None

        self.motion_value = float(self._diff_mask(cur, self.prev).mean())
        self.prev = cur
        moving = self.motion_value > self.cfg.motion_ratio

        if self.state == "IDLE":
            if moving:
                self.state, self.still, self.motion_frames = "MOVING", 0, 1
                self.t_motion = self.t_last_motion = t
            else:
                if self.hold > 0:
                    self.hold -= 1      # 手の下にカードがあるかもしれないので、置く前の画像は固定したまま
                else:
                    self.still_roi = roi
                cv2.accumulateWeighted(cur, self.bg, self.cfg.bg_alpha)
                # 空の机も、何も置かれていない画素だけ照明変化に追従させる
                same = 1 - self._diff_mask(cur, self.empty)
                cv2.accumulateWeighted(cur, self.empty, self.cfg.bg_alpha, mask=same)
            return None

        # MOVING
        if moving:
            self.still, self.t_last_motion = 0, t
            self.motion_frames += 1
        else:
            self.still += 1
        if self.still < self.cfg.settle_frames:
            return None

        self.state = "IDLE"
        mask = cv2.morphologyEx(self._diff_mask(cur, self.bg), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        self._bg_prev, self._still_prev, self.last_cur = self.bg, self.still_roi, cur
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        if n <= 1:
            self.bg = cur.copy()
            self.change_value, self.last_reject = 0.0, "no change"
            return None
        i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        self.change_value = stats[i, cv2.CC_STAT_AREA] / mask.size
        if self.change_value > self.cfg.max_area_ratio:
            # 腕・体が入ったまま止まった。背景は更新せず、腕が出ていった時に前の机と比べられるようにする
            # （静止中は背景がゆっくり現在に寄るので、居座った物はいずれ背景になる）
            self.last_reject = "too large"
            return None
        self.bg = cur.copy()
        if self.motion_frames < self.cfg.min_motion_frames:
            self.last_reject = "flicker"
            return None
        if self.change_value < self.cfg.min_area_ratio:
            self.last_reject = "too small"
            return None
        self.last_reject = ""

        blob = labels == i
        occupied = float(self._diff_mask(cur, self.empty)[blob].mean())
        kind = "placed" if occupied >= self.cfg.occupied_ratio else "removed"
        x, y, w, h = (int(v / self.scale) for v in stats[i, :4])
        before = self.still_roi
        self.still_roi = roi
        self.hold = 0
        return Placement(kind, self.t_motion, self.t_last_motion, t, self.change_value, (x, y, w, h), before)
