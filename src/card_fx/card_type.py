"""カードの種類（モンスター・魔法・罠）を枠の色で見分ける。

切り出したカード画像（warp_card の結果、縦長）の枠の部分（名前の帯・絵の左右）の色を Lab の a, b で取り、
見本の色のうちいちばん近いものの種類にする。プロジェクターの光で色が変わるので、見本は実際にカメラで
撮ったカードから取っている。操作パネルで「このカードは魔法」などと教えると、その色も見本に加わる。

  モンスター: 通常（黄）・効果（橙）・融合（紫）・儀式（青）など
  魔法: 緑
  罠: 赤紫
"""
from __future__ import annotations

import cv2
import numpy as np

MONSTER, SPELL, TRAP = "monster", "spell", "trap"
TYPE_LABELS = {MONSTER: "モンスター", SPELL: "魔法", TRAP: "罠"}

# 見本の色（Lab の a, b から 128 を引いたもの）。プロジェクターの白い光の下でカメラで撮った値
DEFAULT_SAMPLES: list[tuple[str, float, float]] = [
    (MONSTER, -9.0, 10.0),    # 通常モンスター（アックスレイダー）
    (MONSTER, 4.0, 2.0),      # 効果モンスター（デビルフランケン）
    (MONSTER, 14.0, -38.0),   # 融合モンスター（紫）
    (MONSTER, 4.0, -16.0),    # 融合モンスター（登録画像のサウザンドドラゴン）
    (SPELL, -23.0, -15.0),    # 魔法（強欲な壺）
    (TRAP, 28.0, -8.0),       # 罠（赤紫。実物を教えてもらうまでの見込みの値）
]


def is_fusion(ab: tuple[float, float]) -> bool:
    """モンスターの枠の色が融合モンスターの紫か。モンスターゾーンに置かれるのはモンスターだけなので、
    通常（黄: b がプラス）・効果（橙: b がプラス寄り）・融合（紫）・儀式（青）の中で見分ければよい（魔法・罠は考えない）。
    紫・青は b がマイナス（青み）。紫は青みに対して赤みもある（a が |b| の 2 割以上）、儀式の青は赤みが少ない。
    プロジェクターの光の下で測った値: 融合 a/|b| = 0.26〜0.32、儀式 −0.28〜0.13（a だけで分けると重なった）。"""
    return ab[1] <= -12.0 and ab[0] >= max(3.0, 0.2 * -ab[1])


def color_word(ab: tuple[float, float]) -> str:
    """枠の色を、人が読める色の名前にする（/cells の表示用）。見分けの基準（is_fusion・monster_kind）と同じ境目。"""
    a, b = ab
    if is_fusion(ab):
        return "紫"
    if b <= -12.0:
        return "緑" if a <= -12.0 else "青"
    if a <= -12.0:
        return "緑"
    return "橙" if a >= 2.0 else "黄"


def monster_kind(ab: tuple[float, float]) -> str:
    """モンスターの種類（枠の色）: 通常（黄）・効果（橙）・融合（紫）・儀式（青）。
    紫・青は b がマイナス（青み）で、赤み（a）があれば紫。黄・橙は赤み（a）で分ける（黄は a が 0 前後かマイナス）。"""
    if is_fusion(ab):
        return "融合"
    if ab[1] <= -12.0:
        return "儀式"
    return "効果" if ab[0] >= 2.0 else "通常"


def monster_kind_wb(ab: tuple[float, float]) -> str:
    """白い見本との比で測った枠の色（engine._frame_ab）から、モンスターの種類を決める。
    - 色が薄い（彩度 6 未満）: 通常（黄土は写ると薄くなりやすい）
    - 青み（b < 0）で彩度 18 以上: 紫・青。赤みが青みの 7% 以上なら融合（紫）、それ未満なら儀式（青）
      （白で割って4か所の中央値で測った値: 融合 a/|b| = 0.22、儀式 −0.09）
    - 青みでも彩度 18 未満: 光で色の飛んだ黄土・橙（薄い青灰色に写る）→ 赤みがあれば効果、なければ通常
    - 黄み（b ≥ 0）: 色相が橙（57°）寄りなら効果、黄土（82°）寄りなら通常"""
    import math
    a, b = ab
    c = math.hypot(a, b)
    if c < 6.0:
        return "通常"
    if b < 0:
        if c >= 18.0 and -b >= 15.0 and -b >= 0.8 * abs(a):
            return "融合" if a >= max(1.0, 0.07 * -b) else "儀式"
        if a <= -15.0:
            return "通常"   # 青緑・緑: 枠ではなく絵を測っている（切り出しが絵の所だけになった）。いちばん多い通常にしておく
        return "効果" if a >= 2.0 else "通常"
    h = math.degrees(math.atan2(b, a))
    return "効果" if h < 69.5 else "通常"


def frame_color_plain(warp: np.ndarray) -> tuple[float, float]:
    """枠の色（白で割った画像用）。枠の4か所（左右の縁のごく外側・上下の帯）をそれぞれ測り、色の薄い方から2か所の平均。
    切り出しが少しずれると絵（色の濃い青緑など）が縁に入るので、いちばん色の薄い所＝本当の枠とみる。
    融合の紫・儀式の青は枠の全部がその色なので、薄い方を取っても紫・青のまま。"""
    w = cv2.resize(warp, (118, 172), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(w, cv2.COLOR_BGR2LAB)
    h, wd = lab.shape[:2]
    parts = [
        lab[int(h * .15):int(h * .85), int(wd * .03):int(wd * .07)],   # 左の縁
        lab[int(h * .15):int(h * .85), int(wd * .93):int(wd * .97)],   # 右の縁
        lab[int(h * .03):int(h * .10), int(wd * .10):int(wd * .85)],   # 上の帯（名前）
        lab[int(h * .91):int(h * .97), int(wd * .15):int(wd * .90)],   # 下の帯
    ]
    abs_ = []
    for p in parts:
        px = p.reshape(-1, 3).astype(np.float32)
        px = px[(px[:, 0] > 40) & (px[:, 0] < 245)]
        if len(px):
            abs_.append((float(np.median(px[:, 1]) - 128), float(np.median(px[:, 2]) - 128)))
    if not abs_:
        return 0.0, 0.0
    abs_.sort(key=lambda v: np.hypot(*v))
    a, b = np.mean(abs_[:2], axis=0)
    if b < 0 and np.hypot(a, b) >= 18.0 and len(abs_) >= 3:
        # 枠全体がはっきりした紫・青（融合・儀式）: 紫か青かは4か所の中央値で見る（薄い方だけだと赤みが減って
        # 融合の紫を儀式の青としていた）
        a, b = np.median(np.array(abs_), axis=0)
    return round(float(a), 1), round(float(b), 1)


def frame_color(warp: np.ndarray) -> tuple[float, float]:
    """カードの枠の色（Lab の a, b − 128）。上下逆さに置かれても同じになるよう、上下の帯と左右の縁を使う。"""
    w = cv2.resize(warp, (118, 172), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(w, cv2.COLOR_BGR2LAB)
    h, wd = lab.shape[:2]
    parts = [
        lab[int(h * .15):int(h * .85), int(wd * .05):int(wd * .10)],   # 左の縁
        lab[int(h * .15):int(h * .85), int(wd * .90):int(wd * .95)],   # 右の縁
        lab[int(h * .04):int(h * .11), int(wd * .10):int(wd * .85)],   # 名前の帯（上）
        lab[int(h * .89):int(h * .96), int(wd * .15):int(wd * .90)],   # 上下逆なら名前の帯はこちら
    ]
    px = np.concatenate([p.reshape(-1, 3) for p in parts]).astype(np.float32)
    px = px[(px[:, 0] > 40) & (px[:, 0] < 245)]          # 真っ暗・白飛びは除く（影・光の反射）
    if len(px) == 0:
        return 0.0, 0.0
    a, b = np.median(px[:, 1]) - 128, np.median(px[:, 2]) - 128
    return round(float(a), 1), round(float(b), 1)


def classify(warp: np.ndarray, samples: list | None = None) -> tuple[str, tuple[float, float], float]:
    """(種類, 枠の色, いちばん近い見本までの距離) を返す。samples は教えてもらった見本 [[種類, a, b], ...]。"""
    ab = frame_color(warp)
    best, dist = MONSTER, 1e9
    for t, a, b in list(DEFAULT_SAMPLES) + [tuple(s) for s in (samples or [])]:
        d = float(np.hypot(ab[0] - a, ab[1] - b))
        if d < dist:
            best, dist = t, d
    return best, ab, round(dist, 1)
