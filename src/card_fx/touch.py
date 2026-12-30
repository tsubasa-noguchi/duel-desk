"""プロジェクターで机に映したボタンを、指で押したことをカメラで見分ける。

ボタンはステージのライフの帯の中。位置はステージがマス目の単位（左上のマスの角が 0,0、1マス＝1）で知らせてくる。
カメラ画像のボタンの場所を小さく切り出し、指のない時の様子（ゆっくり追従する見本）と比べる。
- 押した: ボタンの3割以上が変わった状態が 0.2 秒続いた（離すまで次は押せない）
- 腕が通っただけ: ボタンのすぐ盤面側（ガード）も隠れていたら押したことにしない。
  指は帯の外（プレイヤーの側）から来てボタンで止まるが、盤面に手を伸ばす腕はボタンを越えて盤面側まで続くため
- 指を何本か乗せた: 同じプレイヤーのボタンが同時にいくつか隠れたら、いちばん隠れているものだけ
"""
from __future__ import annotations

import cv2
import numpy as np

PATCH = 24          # 切り出す大きさ（px）
PIX = 35            # 色の差がこれ以上の画素を「変わった」とする
COVER = 0.3         # ボタンのこれだけが変わったら「指が乗っている」
GUARD = 0.3         # ガードのこれだけが変わったら「腕が通っている」
COVER_LONG = 0.18   # 長押しのボタン: 指をぴったり付けると映像が指にそのまま映って変化が小さいので、低めでよい
                    # （長押しなので、腕が一瞬通るくらいでは出ない）
HOLD = 0.2          # 指を乗せてからこの秒数で「押した」
COVER_NUM = 0.2     # 点数のボタン（1000・500・100・C）: 小さい丸なので指先の一部しか乗らない。反応しやすく
HOLD_NUM = 0.12
HOLD_LONG = 1.0     # リセットは間違えて触っても押さないよう長めに
STALE = 4.0         # これだけ隠れたままなら（手を置いたまま・物）、その様子を新しい見本にする


class _Pads:
    """四角い場所ごとに、見本との違い（隠れている割合）を測る。"""

    def __init__(self, quads, covers=None):
        self.thr = list(covers) if covers else [COVER] * len(quads)
        dst = np.float32([[0, 0], [PATCH, 0], [PATCH, PATCH], [0, PATCH]])
        self.M = [cv2.getPerspectiveTransform(np.float32(q), dst) for q in quads]
        self.ref = [None] * len(quads)
        self.t_on = [None] * len(quads)
        self.cover = [0.0] * len(quads)

    def measure(self, frame, t):
        for i, M in enumerate(self.M):
            p = cv2.warpPerspective(frame, M, (PATCH, PATCH), flags=cv2.INTER_AREA).astype(np.float32)
            if self.ref[i] is None:
                self.ref[i] = p
            self.cover[i] = float((np.abs(p - self.ref[i]).max(axis=2) > PIX).mean())
            if self.cover[i] >= self.thr[i]:
                if self.t_on[i] is None:
                    self.t_on[i] = t
                elif t - self.t_on[i] > STALE:
                    self.ref[i], self.t_on[i] = p, None
            else:
                self.t_on[i] = None
                self.ref[i] = 0.9 * self.ref[i] + 0.1 * p   # 明るさの変化にゆっくり追いつく

    def reset(self):
        self.ref = [None] * len(self.M)
        self.t_on = [None] * len(self.M)


class TouchPads:
    def __init__(self, buttons: list[dict], quads: list[np.ndarray], guards: list[np.ndarray]):
        """quads: 各ボタンのカメラ画像での四隅、guards: 各ボタンのすぐ盤面側の四隅（左上→右上→右下→左下、px）。"""
        self.buttons = buttons
        self.pads = _Pads(quads, [COVER_LONG if float(b.get("hold") or 0) >= 0.5 else
                                  COVER_NUM if self._is_num(b) else COVER for b in buttons])
        self.guards = _Pads(guards)
        self.spoiled = [False] * len(buttons)
        self.fired = [False] * len(buttons)

    @property
    def cover(self):
        return self.pads.cover

    def reset(self) -> None:
        self.pads.reset()
        self.guards.reset()

    def hold(self, i: int) -> float:
        """押し続ける秒数。ステージが hold を決めたボタン（サイコロ・コイン）はそれ、リセットは長め。"""
        b = self.buttons[i]
        if b.get("hold"):
            return float(b["hold"])
        if b.get("act") == "reset":
            return HOLD_LONG
        return HOLD_NUM if self._is_num(b) else HOLD

    @staticmethod
    def _is_num(b: dict) -> bool:
        a = str(b.get("act", ""))
        return a.startswith("+") or a == "clear" or a.startswith("b:Ln") or a == "b:Lc"   # ライフの入力の数字・C も

    def progress(self, t: float) -> dict[str, float]:
        """長押しのボタン（0.5 秒以上）の、押し続けた割合 0〜1（ステージでメーターを出す）。"""
        out = {}
        for i, b in enumerate(self.buttons):
            h = self.hold(i)
            if h < 0.5:
                continue
            t_on = self.pads.t_on[i]
            ok = t_on is not None and self.pads.cover[i] >= self.pads.thr[i] and not self.spoiled[i]
            out[b["id"]] = 1.0 if ok and self.fired[i] else (min(1.0, (t - t_on) / h) if ok else 0.0)
        return out

    def step(self, frame: np.ndarray, t: float) -> list[dict]:
        """押されたボタンを返す。"""
        was = list(self.pads.t_on)
        self.pads.measure(frame, t)
        self.guards.measure(frame, t)
        pressed = []
        ready = []
        for i, b in enumerate(self.buttons):
            on = self.pads.cover[i] >= self.pads.thr[i]
            if not on:
                self.spoiled[i] = self.fired[i] = False
                continue
            if was[i] is None:
                self.spoiled[i], self.fired[i] = False, False
            if self.guards.cover[i] >= GUARD:
                self.spoiled[i] = True   # 腕が盤面まで続いている
            hold = self.hold(i)
            t_on = self.pads.t_on[i]
            if t_on is not None and not self.spoiled[i] and not self.fired[i] and t - t_on >= hold:
                ready.append(i)
        # 同じプレイヤーで同時にいくつか: いちばん隠れているものだけ（ほかの指が乗っていただけ）
        for p in sorted({b["player"] for b in self.buttons}):
            group = [i for i in ready if self.buttons[i]["player"] == p]
            if group:
                best = max(group, key=lambda i: self.pads.cover[i])
                pressed.append(self.buttons[best])
                for i, b in enumerate(self.buttons):
                    if b["player"] == p and self.pads.cover[i] >= self.pads.thr[i]:
                        self.fired[i] = True
        return pressed
