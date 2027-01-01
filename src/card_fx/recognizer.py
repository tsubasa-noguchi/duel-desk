"""置かれたカードの切り出しと、登録カードとの照合（ステップ4）。

盤面全体を写すとカードは横幅 100px 前後しか写らないため、特徴点(ORB)ではなく
「同じカメラで撮って登録した画像」との全体比較で照合する（数十枚規模を想定）:
  1. 置く前/後の差分からカードの塊を取り、最小外接矩形で四隅を求める
  2. 縦長・正面向きに射影変換（CARD_W x CARD_H）
  3. 登録画像と、カード全体・絵柄部分の「輪郭の向き」（HOG: 小さな区画ごとの明暗の境目の向きの分布を、
     となりの区画とまとめて正規化）の相関で比べる（上下逆の置き方もあるので 0°/180° の両方を試す）。
     ウルトラレアなどの反射で色や明るさが場所ごとに変わっても、絵の線の向きは変わらない。
     登録カード（1 枚抜き 114 枚）で比べ、明暗の模様＋色ヒストグラム（前の方法）の 1 位正解 92%・
     誤りなしで決められる 55% から、99%・99% になった

登録画像は assets/cards/<カード名>.png。同じカードの別サンプルは <カード名>@2.png のように @ で区切る。
裏側（裏守備・セット）も _back.png として登録しておけば「裏向きで置かれた」として認識できる。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import osdep

CARD_W, CARD_H = 160, 233            # 59mm x 86mm の比率
ART_BOX = (0.12, 0.185, 0.88, 0.70)  # 絵柄部分 (x0, y0, x1, y1) の割合
CARD_ASPECT = 86 / 59
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass
class CardQuad:
    corners: np.ndarray   # 4x2 float32、ROI 内座標。縦長カードの 左上→右上→右下→左下 の順（上下は未確定）
    horizontal: bool      # 机の上で横向き（画面上で横長）に置かれているか
    aspect_ok: bool       # 縦横比がカードらしいか（重なり・影で崩れると False）
    fill: float = 1.0     # 変化した部分が外接矩形をどれだけ埋めているか（カード≒1、手・影は低い）
    long_px: float = 0.0  # 長辺の長さ（元解像度 px）

    @property
    def aspect(self) -> float:
        a = np.linalg.norm(self.corners[1] - self.corners[0])
        b = np.linalg.norm(self.corners[2] - self.corners[1])
        return float(max(a, b) / max(1e-6, min(a, b)))


ASPECT_TOL = 0.3      # 縦横比の許容（86/59=1.46 ± これ）。カードが小さく写るので緩め
MIN_FILL = 0.80       # 外接矩形の何割以上が変化していればカードとみなすか
SIZE_TOL = (0.7, 1.4) # 覚えたカードの大きさに対する長辺の許容倍率


def card_like(q: CardQuad, card_long_px: float = 0.0) -> str:
    """カードらしければ ""、違えば理由を返す。card_long_px が 0 なら大きさは見ない。"""
    if q.fill < MIN_FILL:
        return "形が四角くない"
    if abs(q.aspect - CARD_ASPECT) > ASPECT_TOL:
        return "縦横比が違う"
    if card_long_px > 0 and not SIZE_TOL[0] <= q.long_px / card_long_px <= SIZE_TOL[1]:
        return "大きさが違う"
    return ""


def table_color(img: np.ndarray) -> np.ndarray:
    """机（デュエルデスク・マット）の色。机の範囲の大半は机なので、画素の中央値で求める。"""
    return np.median(img.reshape(-1, 3)[::37], axis=0)


def table_fraction(img: np.ndarray, q: CardQuad, color: np.ndarray, tol: float = 40.0) -> float:
    """四隅 q の内側のうち、机の色に見える画素の割合。カードが置かれていれば低く、取り除かれた跡なら高い。"""
    c = q.corners.mean(axis=0)
    inner = (c + (q.corners - c) * 0.7).astype(np.int32)   # 縁は切り出し誤差・影が入るので内側だけ見る
    mask = np.zeros(img.shape[:2], np.uint8)
    cv2.fillConvexPoly(mask, inner, 1)
    px = img[mask.astype(bool)].astype(np.float32)
    if len(px) == 0:
        return 0.0
    return float((np.abs(px - color).max(axis=1) < tol).mean())


def _quad_from_contour(cnt: np.ndarray, offset=(0, 0)) -> CardQuad | None:
    area = cv2.contourArea(cnt)
    # カードは中身に枠と同色の部分があっても外形は凸なので、凸包で穴・欠けを埋めてから外接矩形を取る
    rect = cv2.minAreaRect(cv2.convexHull(cnt))
    (rw, rh) = rect[1]
    if min(rw, rh) < 1:
        return None
    aspect = max(rw, rh) / min(rw, rh)
    pts = cv2.boxPoints(rect) + np.array(offset, np.float32)
    pts = _order_portrait(pts)
    top = pts[1] - pts[0]                            # 短辺の向き
    horizontal = abs(top[0]) < abs(top[1])           # 短辺が縦 = カードは横向き
    return CardQuad(pts, horizontal, abs(aspect - CARD_ASPECT) < ASPECT_TOL,
                    fill=float(area / (rw * rh)), long_px=float(max(rw, rh)))


def _change_mask(before: np.ndarray, after: np.ndarray, diff_thresh: int, close_k: int) -> np.ndarray:
    d = after.astype(np.int16) - before.astype(np.int16)
    # 自動露出で全体が少し変わった分はチャンネルごとに差し引く
    d = np.abs(d - np.median(d.reshape(-1, 3)[::7], axis=0).astype(np.int16)).max(axis=2).astype(np.uint8)
    d = cv2.GaussianBlur(d, (5, 5), 0)
    _, mask = cv2.threshold(d, diff_thresh, 255, cv2.THRESH_BINARY)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((close_k, close_k), np.uint8))
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def find_cards(before: np.ndarray, after: np.ndarray, diff_thresh: int = 30,
               min_px: int = 150) -> list[CardQuad]:
    """置く前(before)と後(after)の ROI 全体を比べ、変化した塊ごとに外接矩形を返す（大きい順）。
    カードかどうかの判定は card_like() で行う（手・腕・影の塊も含まれる）。"""
    mask = _change_mask(before, after, diff_thresh, 5)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    quads = [_quad_from_contour(c) for c in contours if cv2.contourArea(c) >= min_px]
    return sorted((q for q in quads if q), key=lambda q: q.long_px, reverse=True)


def find_card(before: np.ndarray, after: np.ndarray, bbox: tuple[int, int, int, int],
              diff_thresh: int = 30) -> CardQuad | None:
    """bbox 付近で一番大きな変化の塊の四隅を返す（形は問わない）。"""
    H, W = after.shape[:2]
    x, y, w, h = bbox
    m = int(max(w, h) * 0.25) + 4
    x0, y0, x1, y1 = max(0, x - m), max(0, y - m), min(W, x + w + m), min(H, y + h + m)
    mask = _change_mask(before[y0:y1, x0:x1], after[y0:y1, x0:x1], diff_thresh, max(3, (min(w, h) // 12) | 1))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    cnt = max(contours, key=cv2.contourArea)
    if cv2.contourArea(cnt) < 200:
        return None
    return _quad_from_contour(cnt, (x0, y0))


@dataclass
class Match:
    name: str | None      # 認識したカード名。None = 不明
    score: float          # 最良候補のスコア（0〜1 程度）
    second: float         # 2番目に良い「別カード」のスコア
    candidate: str        # 最良候補の名前（不明判定でも参考に残す）
    flipped: bool         # 登録画像に対して上下逆に置かれていたか


def _order_portrait(pts: np.ndarray) -> np.ndarray:
    """四隅を時計回りに並べ、最初の辺が短辺（= カード上辺）になるようにする。"""
    c = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]                       # 画像座標(y下向き)では時計回り
    pts = np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0)  # 左上寄りから始める
    if np.linalg.norm(pts[1] - pts[0]) > np.linalg.norm(pts[2] - pts[1]):
        pts = np.roll(pts, -1, axis=0)
    return pts.astype(np.float32)


def find_card(before: np.ndarray, after: np.ndarray, bbox: tuple[int, int, int, int],
              diff_thresh: int = 30) -> CardQuad | None:
    """置く前(before)と後(after)の ROI 画像から、bbox 付近に置かれたカードの四隅を求める。"""
    H, W = after.shape[:2]
    x, y, w, h = bbox
    m = int(max(w, h) * 0.25) + 4
    x0, y0, x1, y1 = max(0, x - m), max(0, y - m), min(W, x + w + m), min(H, y + h + m)
    a = after[y0:y1, x0:x1].astype(np.int16)
    b = before[y0:y1, x0:x1].astype(np.int16)
    d = np.abs(a - b).max(axis=2).astype(np.uint8)
    d = cv2.GaussianBlur(d, (5, 5), 0)
    _, mask = cv2.threshold(d, diff_thresh, 255, cv2.THRESH_BINARY)
    k = max(3, (min(w, h) // 12) | 1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    cnt = max(contours, key=cv2.contourArea)
    if cv2.contourArea(cnt) < 200:
        return None
    # カードは中身に枠と同色の部分があっても外形は凸なので、凸包で穴・欠けを埋める
    rect = cv2.minAreaRect(cv2.convexHull(cnt))
    (rw, rh) = rect[1]
    if min(rw, rh) < 1:
        return None
    aspect = max(rw, rh) / min(rw, rh)
    pts = cv2.boxPoints(rect) + np.array([x0, y0], np.float32)
    pts = _order_portrait(pts)
    top = pts[1] - pts[0]                            # 短辺の向き
    horizontal = abs(top[0]) < abs(top[1])           # 短辺が縦 = カードは横向き
    return CardQuad(pts, horizontal, abs(aspect - CARD_ASPECT) < 0.25)


def warp_card(image: np.ndarray, quad: CardQuad) -> np.ndarray:
    dst = np.array([[0, 0], [CARD_W - 1, 0], [CARD_W - 1, CARD_H - 1], [0, CARD_H - 1]], np.float32)
    M = cv2.getPerspectiveTransform(quad.corners, dst)
    return cv2.warpPerspective(image, M, (CARD_W, CARD_H), flags=cv2.INTER_LINEAR)


def _unit(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32).ravel()
    v = v - v.mean()
    n = np.linalg.norm(v)
    return v / n if n > 1e-6 else v


def _hog(g: np.ndarray, size: tuple[int, int], cell: int = 6, bins: int = 9) -> np.ndarray:
    """輪郭の向きの分布（HOG）。cell px の区画ごとに境目の向き（0〜180°、bins 段）を強さで数え、
    2x2 区画のまとまりごとに正規化（反射で一部だけ明るい・暗いのを均す）。"""
    g = cv2.resize(g, size, interpolation=cv2.INTER_AREA).astype(np.float32)
    g = cv2.GaussianBlur(g, (3, 3), 0)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1)
    mag, ang = cv2.cartToPolar(gx, gy)
    b = np.minimum((ang % np.pi / np.pi * bins).astype(np.int32), bins - 1)
    h, w = g.shape
    ch, cw = h // cell, w // cell
    hist = np.zeros((ch, cw, bins), np.float32)
    mag = mag[:ch * cell, :cw * cell]
    b = b[:ch * cell, :cw * cell]
    for k in range(bins):
        hist[:, :, k] = np.where(b == k, mag, 0).reshape(ch, cell, cw, cell).sum(axis=(1, 3))
    blk = np.concatenate([hist[:-1, :-1], hist[1:, :-1], hist[:-1, 1:], hist[1:, 1:]], axis=2)
    blk = blk / (np.linalg.norm(blk, axis=2, keepdims=True) + 1e-3)
    return _unit(np.sqrt(blk))


def _features(card: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """正規化済みの (全体の輪郭の向き, 絵柄の輪郭の向き) ベクトル。内積がそのまま相関になる。"""
    card = cv2.resize(card, (CARD_W, CARD_H), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)                    # 照明の明暗差を均す
    mx, my = int(CARD_W * 0.05), int(CARD_H * 0.04)  # 外周は切り出し誤差・机が入りやすいので除く
    ax0, ay0, ax1, ay1 = ART_BOX
    art = gray[int(ay0 * CARD_H):int(ay1 * CARD_H), int(ax0 * CARD_W):int(ax1 * CARD_W)]
    return _hog(gray[my:-my, mx:-mx], (48, 72)), _hog(art, (48, 48))


WEIGHTS = (0.33, 0.67)  # 枠デザインは全カード共通なので絵柄を重く見る

# スコアの目安（輪郭の向き。登録カード 197 枚で測った値）: 同じカードの一番近い登録 中央値 0.74（5% 点 0.49）、
# 別のカードの一番近い登録 最大 0.47。裏面どうし 0.46 以上、表のカードと裏面は 0.37 以下
BACK_MIN = 0.42


class CardLibrary:
    def __init__(self, cards_dir: Path, min_score: float = 0.5, min_margin: float = 0.06):
        self.cards_dir = cards_dir
        self.min_score = min_score
        self.min_margin = min_margin
        self.reload()

    type_samples: list = []   # 教えてもらった種類の見本（engine が設定する）

    def reload(self) -> None:
        from .card_type import classify
        self.names: list[str] = []
        self.files: dict[str, str] = {}   # カード名 → 最初の登録画像のファイル名（/cells で出す）
        self.types: list[str] = []   # 登録画像ごとの種類（枠の色。裏面は "back"）
        self.frames: list = []       # 登録画像ごとの枠の色（Lab の a, b）
        feats = [], [], []
        paths = sorted(self.cards_dir.iterdir()) if self.cards_dir.exists() else []
        for path in paths:
            if path.suffix.lower() not in IMAGE_EXTS:
                continue
            img = osdep.imread(str(path))
            if img is None:
                continue
            self.names.append(path.stem.split("@")[0])
            self.files.setdefault(self.names[-1], path.name)
            ct, ab, _ = classify(img, self.type_samples)
            self.types.append("back" if self.names[-1] == "_back" else ct)
            self.frames.append(ab)
            for lst, f in zip(feats, _features(img)):
                lst.append(f)
        self.mats = [np.stack(f) if f else None for f in feats]
        # カードごとのモンスターの種類（通常・効果・融合・儀式）: 登録画像の枠の色の多数決（1 枚ずつだと光で外れる）
        from .card_type import MONSTER, monster_kind
        votes: dict[str, list[str]] = {}
        for n, t, ab in zip(self.names, self.types, self.frames):
            if t == MONSTER and n != "_back":
                votes.setdefault(n, []).append(monster_kind(ab))
        self.kinds: dict[str, str] = {n: max(set(v), key=v.count) for n, v in votes.items()}

    def file_of(self, name: str | None) -> str | None:
        return self.files.get(name) if name else None

    @property
    def card_names(self) -> list[str]:
        return sorted(set(self.names))

    def scores(self, card: np.ndarray) -> np.ndarray:
        """登録画像ごとのスコア。shape = (2, 登録数)、行0 = そのまま、行1 = 180°回転。"""
        out = []
        for img in (card, cv2.rotate(card, cv2.ROTATE_180)):
            q = _features(img)
            out.append(sum(w * (m @ v) for w, m, v in zip(WEIGHTS, self.mats, q)))
        return np.array(out)

    def back_scores(self, card: np.ndarray) -> tuple[float, float] | None:
        """(裏面の登録にいちばん近いスコア, 表のカードの登録にいちばん近いスコア)。裏面の登録がなければ None。"""
        if not self.names or "_back" not in self.names:
            return None
        best = self.scores(card).max(axis=0)
        isb = np.array([n == "_back" for n in self.names])
        return float(best[isb].max()), (float(best[~isb].max()) if (~isb).any() else 0.0)

    def is_back(self, card: np.ndarray) -> bool | None:
        """裏面の模様か（暗い表のカードを、色の薄さだけで裏向きと間違えないように）。裏面の登録がなければ None。"""
        bs = self.back_scores(card)
        if bs is None:
            return None
        return bs[0] >= BACK_MIN and bs[0] > bs[1] + 0.05

    def fusion_of(self, name: str | None) -> bool | None:
        """登録画像の枠の色が融合モンスターの紫か（画像が何枚かあれば多い方）。登録されていなければ None。"""
        from .card_type import is_fusion
        fs = [is_fusion(ab) for n, ab in zip(self.names, self.frames) if n == name and n != "_back"]
        return (sum(fs) * 2 > len(fs)) if fs else None

    def frame_of(self, name: str | None):
        """登録画像の枠の色（何枚かあれば a, b それぞれの中央値）。登録されていなければ None。"""
        abs_ = [ab for n, ab in zip(self.names, self.frames) if n == name and n != "_back"]
        if not abs_:
            return None
        return (float(np.median([a for a, _ in abs_])), float(np.median([b for _, b in abs_])))

    def type_of(self, name: str | None) -> str | None:
        """登録画像から見分けたそのカードの種類（画像が何枚かあれば多い方）。登録されていなければ None。"""
        ts = [t for n, t in zip(self.names, self.types) if n == name and t != "back"]
        return max(set(ts), key=ts.count) if ts else None

    def match(self, card: np.ndarray, ctype: str | None = None, allowed: set[str] | None = None,
              upright: bool = False, kinds: set[str] | None = None) -> Match:
        """ctype: 枠の色で見分けた種類。分かっていれば同じ種類の登録カード（と裏面）だけで絵柄を比べる。
        種類の見分け違いで正解を外さないよう、絞った中で決まらなければ全部で比べ直す。
        allowed: 種類が先に確かに決まっている時（マス目のゾーンと白で割った枠の色）。その種類の登録カードだけで
        比べ、決まらなければ全部で比べ直さずに「不明」（範囲の外のカードを候補にしない）。"""
        if not self.names:
            return Match(None, 0.0, 0.0, "", False)
        s = self.scores(card)
        if upright:
            # 持ち主から見て上向きに切り出してある（マス目の縦のカード）: 上下逆では比べない
            s = s.copy(); s[1] = -1.0
        if allowed is not None:
            keep = np.array([t in allowed for t in self.types])
            if not keep.any():
                return Match(None, 0.0, 0.0, "", False)
            if kinds:
                from .card_type import MONSTER
                # モンスターは枠の色で見た種類（通常・効果・融合・儀式）の中で先に比べる。決まらなければ allowed 全部で
                k2 = keep & np.array([t != MONSTER or self.kinds.get(n) in kinds for n, t in zip(self.names, self.types)])
                if k2.any() and not (k2 == keep).all():
                    m = self._rank(np.where(k2[None, :], s, -1.0), k2)
                    if m.name is not None:
                        return m
            return self._rank(np.where(keep[None, :], s, -1.0), keep)
        if ctype:
            keep = np.array([t in (ctype, "back") for t in self.types])
            if keep.any() and not keep.all():
                m = self._rank(np.where(keep[None, :], s, -1.0))
                if m.name is not None:
                    return m
        return self._rank(s)

    def _rank(self, s: np.ndarray, keep: np.ndarray | None = None) -> Match:
        best_per_sample = s.max(axis=0)
        per_name: dict[str, tuple[float, bool]] = {}
        for i, name in enumerate(self.names):
            if keep is not None and not keep[i]:
                continue
            sc = float(best_per_sample[i])
            if name not in per_name or sc > per_name[name][0]:
                per_name[name] = (sc, bool(s[1, i] > s[0, i]))
        ranked = sorted(per_name.items(), key=lambda kv: kv[1][0], reverse=True)
        cand, (best, flipped) = ranked[0]
        second = ranked[1][1][0] if len(ranked) > 1 else 0.0
        ok = best >= self.min_score and best - second >= self.min_margin
        return Match(cand if ok else None, best, second, cand, flipped)

    def save_sample(self, name: str, card: np.ndarray, reload: bool = True) -> Path:
        """切り出したカード画像を登録する。同名があれば name@2, name@3 … と追加サンプルにする。
        reload=False なら読み直さない（何枚かまとめて保存して、最後に 1 回 reload する時）。"""
        self.cards_dir.mkdir(parents=True, exist_ok=True)
        path, n = self.cards_dir / f"{name}.png", 1
        while path.exists():
            n += 1
            path = self.cards_dir / f"{name}@{n}.png"
        osdep.imwrite(str(path), card)
        if reload:
            self.reload()
        return path
