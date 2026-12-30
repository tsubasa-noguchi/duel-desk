"""マス目（紙に黒い線で描いたカード置き場）の位置合わせと、マスごとのカード検知。

カメラは固定する前提。設定時に一度だけ位置を合わせる:
  1. 外枠の四隅をクリック（だいたいでよい）
  2. 黒い線で囲まれた「穴」のうち四角いものをマスとして見つけ、何行何列のマスかを対応づける
  3. 手描きの線は等間隔でも真っ直ぐでもないので、実際の線の交点を測ってモデルに覚える

検知は「正面から見たマス目」（正規化画像）の上で行う:
  - 動きが止まったら、各マスを前回の様子と比べる
  - 変わったマスは「空のマス目」（設定時に撮影）と比べてカードの形の塊を探す
  - カードらしい形 → 置かれた / 空に戻った → 取られた / それ以外（手・影）→ 見送り（前回の様子は保つ）
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .recognizer import CARD_ASPECT, CardQuad, _order_portrait, _quad_from_contour


def order_corners(pts) -> np.ndarray:
    """クリックされた4点を、最初の辺（上辺）が長辺になるよう並べ替える（時計回りを保つ）。"""
    p = np.asarray(pts, np.float32).reshape(4, 2)
    # 時計回り（画像座標で）にそろえる
    (ax, ay), (bx, by) = p[1] - p[0], p[2] - p[1]
    if ax * by - ay * bx < 0:
        p = p[[0, 3, 2, 1]]
    if np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[2] - p[3]) < \
            np.linalg.norm(p[2] - p[1]) + np.linalg.norm(p[3] - p[0]):
        p = p[[1, 2, 3, 0]]
    return p


@dataclass
class GridModel:
    """マス目の形。正規化画像（マス目を正面から見た画像）での、線の交点 (rows+1)x(cols+1) で持つ。
    手描きの線は等間隔でも真っ直ぐでもないので、設定時に実際の交点を測って覚える。"""
    rows: int
    cols: int
    size: tuple[float, float]           # 正規化画像でのマス目全体の幅・高さ(px)
    verts: np.ndarray                   # (rows+1, cols+1, 2)

    @classmethod
    def uniform(cls, rows: int, cols: int, w: float, h: float) -> "GridModel":
        xs, ys = np.linspace(0, w, cols + 1), np.linspace(0, h, rows + 1)
        v = np.stack(np.meshgrid(xs, ys), axis=-1).astype(np.float32)
        return cls(rows, cols, (w, h), v)

    @property
    def cells(self) -> np.ndarray:
        """(rows*cols, 4, 2) 各マスの四隅（左上→右上→右下→左下）。"""
        v = self.verts
        return np.stack([v[:-1, :-1], v[:-1, 1:], v[1:, 1:], v[1:, :-1]], axis=2).reshape(-1, 4, 2)

    @property
    def outer(self) -> np.ndarray:
        v = self.verts
        return np.float32([v[0, 0], v[0, -1], v[-1, -1], v[-1, 0]])

    @property
    def cell_side(self) -> float:
        w, h = self.size
        return min(w / self.cols, h / self.rows)

    def name(self, k: int) -> str:
        return f"{k // self.cols + 1}-{k % self.cols + 1}"

    def to_json(self) -> dict:
        w, h = self.size
        return {"rows": self.rows, "cols": self.cols, "size": [round(w, 1), round(h, 1)],
                "verts": np.round(self.verts, 1).tolist()}

    @classmethod
    def from_json(cls, d: dict) -> "GridModel":
        return cls(int(d["rows"]), int(d["cols"]), tuple(d["size"]), np.float32(d["verts"]))

    def measure(self, H: np.ndarray, quads: dict, reject: bool = False) -> None:
        """見つかったマス（画像上の四隅）から交点の位置を測り直す。見つからなかった交点は、
        近くの測れた交点のずれを距離で重みづけして補う。"""
        R, C = self.rows + 1, self.cols + 1
        acc, cnt = np.zeros((R, C, 2), np.float64), np.zeros((R, C))
        Hinv = np.linalg.inv(H)
        cells = self.cells
        obs = {k: _project(Hinv, q) for k, q in quads.items()}
        errs = np.concatenate([np.linalg.norm(cq - cells[k], axis=1) for k, cq in obs.items()]) if obs else []
        lim = max(2.0, 3 * float(np.median(errs))) if reject and len(errs) else np.inf
        for k, cq in obs.items():
            r, c = divmod(k, self.cols)
            for (dr, dc), pt, m in zip([(0, 0), (0, 1), (1, 1), (1, 0)], cq, cells[k]):
                if np.linalg.norm(pt - m) > lim:     # ケーブル・手でマスの形が崩れた隅は使わない
                    continue
                acc[r + dr, c + dc] += pt
                cnt[r + dr, c + dc] += 1
        known = cnt > 0
        if not known.any():
            return
        base = self.verts.astype(np.float64)
        meas = np.where(known[..., None], acc / np.maximum(1, cnt)[..., None], base)
        disp = (meas - base)[known]
        kpos = base[known]
        for r in range(R):
            for c in range(C):
                if not known[r, c]:
                    d = np.linalg.norm(kpos - base[r, c], axis=1)
                    w = 1 / (d + 1e-3) ** 2
                    meas[r, c] = base[r, c] + (disp * w[:, None]).sum(axis=0) / w.sum()
        self.verts = meas.astype(np.float32)


def _project(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return cv2.perspectiveTransform(np.float32(pts).reshape(-1, 1, 2), H).reshape(-1, 2)


def find_cell_quads(gray: np.ndarray, exp_area: float, offset=(0, 0)) -> list[np.ndarray]:
    """黒い線で囲まれた四角い穴（マス）の四隅を返す（画像座標）。exp_area は1マスの面積の目安(px²)。"""
    side = max(8.0, exp_area ** 0.5)
    blk = int(side * 0.35) | 1
    mask = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, max(15, blk), 10)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))   # 線の小さな途切れをつなぐ
    cnts, hier = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    if hier is None:
        return out
    for i, c in enumerate(cnts):
        if hier[0][i][3] < 0:          # 穴（親を持つ輪郭）だけ
            continue
        a = cv2.contourArea(c)
        if not 0.35 * exp_area < a < 2.0 * exp_area:
            continue
        hull = cv2.convexHull(c)       # マスの中の文字が線に触れていても、凸包でならす
        if a / max(1.0, cv2.contourArea(hull)) < 0.8:
            continue
        ap = None
        for eps in (0.02, 0.04, 0.06, 0.08):
            ap = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
            if len(ap) <= 4:
                break
        if ap is not None and len(ap) == 4:
            out.append(ap.reshape(4, 2).astype(np.float32) + np.float32(offset))
    return out


def _sort_corners(cq: np.ndarray) -> np.ndarray:
    """正規化画像上の四隅を 左上→右上→右下→左下 の順に（角度で並べる）。"""
    c = cq.mean(axis=0)
    ang = np.arctan2(cq[:, 1] - c[1], cq[:, 0] - c[0])     # 左上は約 -135°
    order = np.argsort((ang + np.pi * 0.75) % (2 * np.pi))
    return cq[order]


@dataclass
class TrackResult:
    H: np.ndarray | None
    matched: int                 # 対応づけられたマスの数
    inliers: int                 # そのうち新しい位置と合ったマスの数
    quads: dict = field(default_factory=dict)   # マス番号 -> 画像上の四隅（合ったもの）


def _match(quads, model: GridModel, H: np.ndarray, tol: float):
    """各マス候補を、位置 H のもとで一番近いマスに対応づける。"""
    Hinv = np.linalg.inv(H)
    cells = model.cells
    centers = cells.mean(axis=1)
    pairs = {}
    for q in quads:
        cq = _project(Hinv, q)
        k = int(np.argmin(np.linalg.norm(centers - cq.mean(axis=0), axis=1)))
        if np.linalg.norm(centers[k] - cq.mean(axis=0)) > tol:
            continue
        order = [int(np.argmin(np.linalg.norm(cq - m, axis=1))) for m in cells[k]]
        if len(set(order)) != 4 or np.linalg.norm(cq[order] - cells[k], axis=1).max() > tol:
            continue
        if k not in pairs:
            pairs[k] = q[order]
    return pairs


def _fit(pairs: dict, model: GridModel, thresh: float) -> TrackResult:
    if len(pairs) < 4:
        return TrackResult(None, len(pairs), 0)
    ids = list(pairs)
    cells = model.cells
    src = np.float32([cells[k] for k in ids]).reshape(-1, 2)
    dst = np.float32([pairs[k] for k in ids]).reshape(-1, 2)
    Hn, inl = cv2.findHomography(src, dst, cv2.RANSAC, thresh)
    if Hn is None:
        return TrackResult(None, len(ids), 0)
    ok = inl.reshape(-1, 4).sum(axis=1) >= 3     # 4隅のうち3つ以上合っていれば、そのマスは合っている
    return TrackResult(Hn, len(ids), int(ok.sum()), {k: pairs[k] for k, o in zip(ids, ok) if o})


def track(gray: np.ndarray, model: GridModel, H: np.ndarray, tol: float = 0.35,
          thresh: float = 0.08) -> TrackResult:
    """位置 H（正規化画像→カメラ画像）の近くでマスを探し、H を求め直す（設定時の位置合わせに使う）。
    tol: 対応づけの許容（1マスの何倍）、thresh: 合っているとみなす誤差（1マスの何倍）。"""
    img_outer = _project(H, model.outer)
    exp_area = cv2.contourArea(img_outer) / (model.rows * model.cols)
    side = exp_area ** 0.5
    m = side                                         # マス目の周り1マス分も見る
    x0, y0 = np.maximum(0, img_outer.min(axis=0) - m).astype(int)
    x1, y1 = np.minimum([gray.shape[1], gray.shape[0]], img_outer.max(axis=0) + m).astype(int)
    if x1 - x0 < 16 or y1 - y0 < 16:
        return TrackResult(None, 0, 0)
    quads = find_cell_quads(gray[y0:y1, x0:x1], exp_area, (x0, y0))
    ctol, px = tol * model.cell_side, max(2.0, thresh * side)
    res = _fit(_match(quads, model, H, ctol), model, px)
    if res.H is not None:                            # 求め直した位置で、もう一度対応づけて仕上げる
        r3 = _fit(_match(quads, model, res.H, ctol), model, px)
        if r3.inliers >= res.inliers:
            res = r3
    return res


def _all_quads(gray: np.ndarray) -> list[np.ndarray]:
    """画像全体から、線で囲まれた四角い穴を集める（マスの大きさが分からないので、何通りかの細かさで）。"""
    quads = []
    for blk in (15, 31, 61):
        mask = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, blk, 10)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        cnts, hier = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hier is None:
            continue
        for i, c in enumerate(cnts):
            a = cv2.contourArea(c)
            if hier[0][i][3] < 0 or a < 300:
                continue
            hull = cv2.convexHull(c)
            if a / max(1.0, cv2.contourArea(hull)) < 0.85:
                continue
            ap = cv2.approxPolyDP(hull, 0.04 * cv2.arcLength(hull, True), True)
            if len(ap) == 4:
                quads.append(ap.reshape(4, 2).astype(np.float32))
    # 同じ穴が細かさ違いで重複するので、中心が近いものは1つに
    out = []
    for q in sorted(quads, key=lambda q: -cv2.contourArea(q)):
        c = q.mean(axis=0)
        if all(np.linalg.norm(c - o.mean(axis=0)) > 0.3 * cv2.contourArea(o) ** 0.5 for o in out):
            out.append(q)
    return out


def _line_score(resp: np.ndarray, H: np.ndarray, p0, p1, n: int = 60) -> float:
    """格子座標 p0→p1 の線を画像に写した位置に、黒い線がどれだけあるか（0〜255）。"""
    pts = _project(H, np.linspace(p0, p1, n)).round().astype(int)
    h, w = resp.shape
    ok = (pts[:, 0] >= 0) & (pts[:, 0] < w) & (pts[:, 1] >= 0) & (pts[:, 1] < h)
    if ok.mean() < 0.5:
        return 0.0
    return float(resp[pts[ok, 1], pts[ok, 0]].mean())


def auto_corners(gray: np.ndarray, rows: int, cols: int) -> np.ndarray | None:
    """マス目の外枠の四隅を自動で探す（クリック不要）。
    外形だけに頼ると、端の列が柱・影で欠けたときに1列ずれる。そこで
      1. 四角い穴（マス候補）を集め、大きさがそろったものを残す
      2. 1つのマスを基準に、各マスが「何列目・何行目」かを割り振り、格子座標→画像の射影変換を求める
      3. 見つかった列・行が足りなければ、どちら側に格子が続くかを黒い線の有無で決める"""
    quads = _all_quads(gray)
    if len(quads) < 4:
        return None
    areas = np.float32([cv2.contourArea(q) for q in quads])
    best = None
    for seed in np.argsort(-areas)[:12]:          # 基準のマスをいくつか試し、一番多くのマスがそろうものを選ぶ
        same = [q for q, a in zip(quads, areas) if 0.5 * areas[seed] < a < 2.0 * areas[seed]]
        sq = quads[seed]
        c = sq.mean(axis=0)
        sq = sq[np.argsort(np.arctan2(sq[:, 1] - c[1], sq[:, 0] - c[0]))]
        sq = np.roll(sq, -int(np.argmin(sq.sum(axis=1))), axis=0)          # 左上から時計回り
        H = cv2.getPerspectiveTransform(np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]), sq)
        ids = {}
        for _ in range(4):
            Hinv = np.linalg.inv(H)
            ids = {}
            for q in same:
                u, v = _project(Hinv, q.mean(axis=0)[None])[0]
                i, j = int(np.floor(u)), int(np.floor(v))
                if abs(u - i - 0.5) < 0.3 and abs(v - j - 0.5) < 0.3:
                    cq = _project(Hinv, q)
                    lat = np.float32([[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]])
                    order = [int(np.argmin(np.linalg.norm(cq - m, axis=1))) for m in lat]
                    if len(set(order)) == 4:
                        ids[(i, j)] = q[order]
            if len(ids) < 4:
                break
            src = np.float32([[[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]] for (i, j) in ids]).reshape(-1, 2)
            dst = np.float32(list(ids.values())).reshape(-1, 2)
            Hn, _ = cv2.findHomography(src, dst, cv2.RANSAC, 0.08 * float(areas[seed]) ** 0.5)
            if Hn is None:
                break
            H = Hn
        if len(ids) >= 4 and (best is None or len(ids) > len(best[1])):
            best = (H, ids)
    if best is None or len(best[1]) < max(4, 0.3 * rows * cols):
        return None
    H, ids = best
    us, vs = [i for i, _ in ids], [j for _, j in ids]
    span_u, span_v = max(us) - min(us) + 1, max(vs) - min(vs) + 1
    # 長い辺の向きの軸を列にする
    nu, nv = (cols, rows) if span_u >= span_v else (rows, cols)
    if span_u > nu or span_v > nv:
        return None
    side = float(np.median([cv2.contourArea(q) for q in ids.values()])) ** 0.5
    k = max(3, int(side * 0.12)) | 1
    resp = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (k * 2 + 1, k * 2 + 1)))

    def pick(lo, hi, n, other_lo, other_hi, axis):
        """見つかった範囲 [lo, hi] を含む n マス分の範囲のうち、外枠の線が一番はっきりしているもの。"""
        best_o, best_s = lo, -1.0
        for o in range(hi - n + 1, lo + 1):
            if axis == 0:
                s = _line_score(resp, H, (o, other_lo), (o, other_hi)) + _line_score(resp, H, (o + n, other_lo), (o + n, other_hi))
            else:
                s = _line_score(resp, H, (other_lo, o), (other_hi, o)) + _line_score(resp, H, (other_lo, o + n), (other_hi, o + n))
            if s > best_s:
                best_o, best_s = o, s
        return best_o

    u0 = pick(min(us), max(us), nu, min(vs), max(vs) + 1, 0)
    v0 = pick(min(vs), max(vs), nv, u0, u0 + nu, 1)
    corners = _project(H, np.float32([[u0, v0], [u0 + nu, v0], [u0 + nu, v0 + nv], [u0, v0 + nv]]))
    return corners


def calibrate(gray: np.ndarray, clicked, rows: int, cols: int) -> tuple[GridModel, np.ndarray, TrackResult]:
    """クリックされた外枠の四隅から、マス目のモデルと位置を作る。"""
    p = order_corners(clicked)
    w = (np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[2] - p[3])) / 2
    h = (np.linalg.norm(p[3] - p[0]) + np.linalg.norm(p[2] - p[1])) / 2
    model = GridModel.uniform(rows, cols, float(w), float(h))
    H = cv2.getPerspectiveTransform(model.outer, p)
    # 最初は等間隔と仮定するので、緩い許容で位置を合わせ → 実際の交点を測る、を繰り返す
    res = TrackResult(None, 0, 0)
    for tol, th in [(0.45, 0.3), (0.4, 0.15), (0.35, 0.08)]:
        r = track(gray, model, H, tol=tol, thresh=th)
        if r.H is None:
            break
        res, H = r, r.H
        model.measure(H, r.quads)
    if res.H is not None:
        model.measure(H, res.quads, reject=True)   # 仕上げ: ケーブル・手で崩れた隅を除いて測り直す
        r = track(gray, model, H)
        if r.H is not None and r.inliers >= res.inliers * 0.9:
            res, H = r, r.H
    return model, H, res


# ---- マスごとの検知 ------------------------------------------------------------------------------

@dataclass
class CellEvent:
    kind: str                   # "placed" / "removed" / "ignored"
    cell: int
    quad: CardQuad | None = None   # 正規化画像（余白込み）でのカードの四隅
    reason: str = ""


class GridDetector:
    """正規化画像の上で、動きが止まるたびにマスの変化を調べる。"""

    MARGIN = 0.3        # 正規化画像の周りの余白（1マスの何倍か）。外側のマスからはみ出たカードも見る
    PIX = 30            # 色の差がこれ以上なら「変わった」画素
    CHANGED = 0.18      # マスの内側でこの割合以上が変われば調べる
    EMPTY = 0.12        # 空のマス目との違いがこの割合未満なら「空」
    OPEN = 7            # 細い変化（線のずれ・プロジェクターのちらつきの横縞）を消す大きさ。カードや腕はこれより太い

    def __init__(self, model: GridModel, empty: np.ndarray | None = None):
        self.model = model
        s = model.cell_side
        self.m = int(s * self.MARGIN)
        w, h = model.size
        self.canvas = (int(w) + 2 * self.m, int(h) + 2 * self.m)
        self.T = np.float32([[1, 0, self.m], [0, 1, self.m], [0, 0, 1]])   # 正規化画像 → 余白込み
        self.empty = self._fit(empty)
        # 空のマス目の見本は2種類: 文字・色の入ったいつもの見本（empty_label）と、
        # カードを置いたマスの文字・色を消して白くした時の見本（empty_blank、校正の時に撮る）。
        # self.empty は、白くしているマス（blank）だけ empty_blank を使った合成
        self.empty_label = None if self.empty is None else self.empty.copy()
        self.empty_blank: np.ndarray | None = None
        self.white_ref: np.ndarray | None = None   # 全部白くした見本（枠の色を測る時に割る。empty_blank は絵柄で変わる）
        self._fit_fail: dict[int, np.ndarray] = {}   # 縁の当てはめが失敗した時のマスの様子（同じなら試し直さない）
        self.blank: set[int] = set()
        self.last: np.ndarray | None = None          # 前回確定した様子（余白込みの正規化画像）
        self.occupied = [False] * (model.rows * model.cols)
        self.names: list[str | None] = [None] * (model.rows * model.cols)
        self.inner = []                              # 各マスの内側（変化を見る範囲）
        self.around = []                             # 各マスの周り（カードを探す範囲）
        self.box = []                                # 各マスそのものの範囲
        W, Hh = self.canvas
        for q in model.cells + self.m:
            x0, y0 = q.min(axis=0); x1, y1 = q.max(axis=0)
            dx, dy = (x1 - x0), (y1 - y0)
            self.box.append((int(x0), int(y0), int(x1), int(y1)))
            self.inner.append((int(x0 + 0.15 * dx), int(y0 + 0.15 * dy), int(x1 - 0.15 * dx), int(y1 - 0.15 * dy)))
            self.around.append((max(0, int(x0 - 0.3 * dx)), max(0, int(y0 - 0.3 * dy)),
                                min(W, int(x1 + 0.3 * dx)), min(Hh, int(y1 + 0.3 * dy))))

    def rectify(self, frame: np.ndarray, H: np.ndarray) -> np.ndarray:
        """カメラ画像 → 余白込みの正規化画像（マス目を正面から見た画像）。"""
        M = H @ np.linalg.inv(self.T)
        return cv2.warpPerspective(frame, M, self.canvas, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                   borderMode=cv2.BORDER_REPLICATE)

    @staticmethod
    def _diff(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        """色の差（BGR の最大）。自動露出で全体が変わった分は、画像全体の中央値で差し引く（大半は空の紙なので）。"""
        a = cv2.GaussianBlur(a, (5, 5), 0).astype(np.int16)
        b = cv2.GaussianBlur(b, (5, 5), 0).astype(np.int16)
        off = np.median((a - b).reshape(-1, 3)[::13], axis=0).astype(np.int16)
        # 見本を数 px ずらしたうちで一番近いものとの差: 線・絵の縁が少しずれただけ（カメラ・机の揺れ）は変化にしない
        best = None
        for dx, dy in ((0, 0), (-2, 0), (2, 0), (0, -2), (0, 2)):
            bs = np.roll(b, (dy, dx), axis=(0, 1)) if dx or dy else b
            dd = np.abs(a - bs - off).max(axis=2)
            best = dd if best is None else np.minimum(best, dd)
        return np.clip(best, 0, 255).astype(np.uint8)

    def light_gain(self, quad: CardQuad) -> np.ndarray | None:
        """カードを置いた場所の光の当たり方の補正（BGR ごとの倍率）。
        空のマス目の画像で、その場所の色・明るさ と マス目全体の平均 を比べる（プロジェクターの光は場所で違う）。
        切り出したカードにこの倍率を掛けると、マス目の真ん中あたりに置いた時の見え方に揃う。"""
        if self.empty is None:
            return None
        if getattr(self, "_board_mean_of", None) is not self.empty:
            xs = [b[0] for b in self.box] + [b[2] for b in self.box]
            ys = [b[1] for b in self.box] + [b[3] for b in self.box]
            area = self.empty[max(0, min(ys)):max(ys), max(0, min(xs)):max(xs)].reshape(-1, 3)
            self._board_mean = np.median(area[::7], axis=0).astype(np.float32)
            self._board_mean_of = self.empty
        x0, y0 = np.maximum(0, quad.corners.min(axis=0).astype(int))
        x1, y1 = quad.corners.max(axis=0).astype(int)
        local = self.empty[y0:y1, x0:x1].reshape(-1, 3)
        if len(local) < 50:
            return None
        here = np.median(local, axis=0).astype(np.float32)
        return np.clip(self._board_mean / np.maximum(here, 1.0), 0.6, 1.7)

    def _fit(self, img: np.ndarray | None) -> np.ndarray | None:
        """保存した画像を、いまの正規化画像の大きさに合わせる。
        マス目の寸法を config に書いて読み直すと、端数の丸めで 1px 違うことがある（それで捨てると空のマス目を失う）。"""
        if img is None:
            return None
        w, h = self.canvas
        if img.shape[1::-1] == (w, h):
            return img
        if abs(img.shape[1] - w) <= 4 and abs(img.shape[0] - h) <= 4:
            return cv2.resize(img, (w, h), interpolation=cv2.INTER_LINEAR)
        return None

    def set_blank_ref(self, img: np.ndarray | None) -> None:
        """校正の時に全部白くして撮った見本（white_ref）。比べる見本（empty_blank）も、絵柄で変えるまではこれ。"""
        img = self._fit(img)
        self.empty_blank = img if img is not None and self.empty is not None else None
        self.white_ref = self.empty_blank

    def use_blank_ref(self, img: np.ndarray) -> None:
        """白くしたマスを比べる見本を差し替える（絵柄「スポット」はカードの置き場だけ白くするので、その見た目の見本）。"""
        self.empty_blank = img
        for k in self.blank:
            x0, y0, x1, y1 = self.box[k]
            self.empty[y0:y1, x0:x1] = img[y0:y1, x0:x1]

    def set_blank(self, k: int, on: bool) -> bool:
        """マス k を白くした（on）/ 文字・色を戻した。比べる見本もそれに合わせる。白い見本がなければ何もしない。"""
        if self.empty_blank is None or self.empty_label is None:
            return False
        x0, y0, x1, y1 = self.box[k]
        src = self.empty_blank if on else self.empty_label
        self.empty[y0:y1, x0:x1] = src[y0:y1, x0:x1]
        (self.blank.add if on else self.blank.discard)(k)
        return True

    def _blank_mask(self) -> np.ndarray:
        m = np.zeros(self.empty.shape[:2], bool)
        for k in self.blank:
            x0, y0, x1, y1 = self.box[k]
            m[y0:y1, x0:x1] = True
        return m

    def set_empty(self, canon: np.ndarray) -> None:
        self.empty_label = canon.copy()
        self.empty_blank = None
        self.white_ref = None
        self.blank = set()
        self.empty = canon.copy()
        self.last = canon.copy()
        self.occupied = [False] * len(self.occupied)
        self.names = [None] * len(self.names)

    def _frac(self, d: np.ndarray, k: int) -> float:
        x0, y0, x1, y1 = self.inner[k]
        return float((d[y0:y1, x0:x1] > self.PIX).mean()) if x1 > x0 and y1 > y0 else 0.0

    def check(self, canon: np.ndarray, full: bool = False) -> list[CellEvent]:
        """動きが止まった時の正規化画像を調べ、マスごとの出来事を返す。
        full: 前回から変わっていないマスも、空のマス目と比べて調べ直す（覚えている有無が実際と違っていたら直す）。"""
        if self.empty is None:
            self.set_empty(canon)
            return []
        if self.last is None:
            # 起動直後: 前に撮った空のマス目と部屋の明るさが違えば、まず見本を合わせる
            self.last = self.empty.copy()
            self.occupied = [False] * len(self.occupied)
            self.relit = 0
            self.last = canon.copy()
            d0 = self._diff(canon, self.empty)
            self.occupied = [not self._is_empty(canon, d0, k) for k in range(len(self.occupied))]
            return []
        # 照明の変化は _is_empty（明るさ・コントラストを合わせて比べる）で扱う。見本の撮り直し（_relight）はしない:
        # 背景を消す・戻す途中や演出の最中に撮り直して、見本を壊すことがあったため
        self.relit = 0
        d_last = self._diff(canon, self.last)
        d_empty = None
        events = []
        side = self.model.cell_side
        for k in range(len(self.occupied)):
            if not full and self._frac(d_last, k) < self.CHANGED:
                continue
            if d_empty is None:
                d_empty = self._diff(canon, self.empty)
            x0, y0, x1, y1 = self.inner[k]
            if self._is_empty(canon, d_empty, k):
                was = self.occupied[k]
                self.occupied[k], self.names[k] = False, None
                self._accept(canon, k)
                if was:
                    events.append(CellEvent("removed", k))
                continue
            if full and self.occupied[k]:
                continue   # カードがあると覚えていて、空にも戻っていない: そのまま
            q, reason = self._card_in(d_empty, k, side, d_last)
            if q is None and reason != "変化が小さい":
                # 同じ様子で前に当てはまらなかったマスは、また試さない（1 マス数十 ms かかり、カメラが遅れる）
                thumb = cv2.resize(canon[y0:y1, x0:x1], (16, 16), interpolation=cv2.INTER_AREA).astype(np.int16)
                prev = self._fit_fail.get(k)
                if prev is None or np.abs(prev - thumb).mean() > 6:
                    q = self._fit_card(canon, d_empty, k)
                    if q is None:
                        self._fit_fail[k] = thumb
                    else:
                        self._fit_fail.pop(k, None)   # はみ出し・背景と同じ色: 縁の直線からカードの形を当てはめる
            if q is None:
                events.append(CellEvent("ignored", k, reason=reason))   # 手・影など: 前回の様子は保つ
                continue
            self.occupied[k] = True
            self._accept(canon, k)
            events.append(CellEvent("placed", k, q))
        return events

    def _relight(self, canon: np.ndarray) -> int:
        """部屋の照明をつけた・消した時: 空のマスがいくつも同時に、なだらかに明るさだけ変わる。
        カードのない、明るさが変わっただけのマスは、空のマス目の見本をいまの様子に撮り直す（マスの中だけ）。
        明るさの変化をならして（周りとの比で）消しても変化が残るマスは、カード・手なのでそのまま。返り値は撮り直したマスの数。"""
        d_last = self._diff(canon, self.last)
        cand = [k for k in range(len(self.occupied))
                if not self.occupied[k] and self._frac(d_last, k) >= self.CHANGED]
        if len(cand) < 2:
            return 0
        r, e = canon.astype(np.float32) + 1, self.empty.astype(np.float32) + 1
        K = 101
        comp = np.clip(e * (cv2.blur(r, (K, K)) / cv2.blur(e, (K, K))), 0, 255).astype(np.uint8)
        d = self._diff(canon, comp)
        light = []
        for k in cand:
            if self._frac(d, k) >= self.EMPTY:
                continue
            # 照明の変化は明るさが少し変わるだけ。映像が消えた・別の絵が映った（比が大きく違う）時は撮り直さない
            x0, y0, x1, y1 = self.inner[k]
            g = np.median((r[y0:y1, x0:x1] / e[y0:y1, x0:x1]).reshape(-1, 3), axis=0)
            if np.all((g > 0.6) & (g < 1.6)):
                light.append(k)
        if len(light) < 2:
            return 0
        # カードのあるマス・カードか手かもしれないマス以外は（マスの間の線・外側の帯も）いまの様子に撮り直す
        # 残すマスの見本は、すぐ外側の線のあたり（撮り直した側）との明るさの比を掛けて、境目に段差ができないようにする
        mask = np.ones(canon.shape[:2], bool)
        keep = [k for k in range(len(self.occupied)) if k not in light and (self.occupied[k] or k in cand)]
        for k in keep:
            x0, y0, x1, y1 = self.box[k]
            mask[y0:y1, x0:x1] = False
        h, w = canon.shape[:2]
        for k in keep:
            x0, y0, x1, y1 = self.box[k]
            ring = np.zeros((h, w), bool)
            ring[max(0, y0 - 8):min(h, y1 + 8), max(0, x0 - 8):min(w, x1 + 8)] = True
            ring &= mask
            if ring.sum() > 50:
                g = np.median(r[ring] / e[ring], axis=0)
                self.empty[y0:y1, x0:x1] = np.clip(e[y0:y1, x0:x1] * g - 1, 0, 255).astype(np.uint8)
        if self.empty_label is not None:
            # 今は映していない方の見本も、明るさの変化をならした比で合わせておく
            ratio = cv2.blur(r, (K, K)) / cv2.blur(e, (K, K))
            bm = self._blank_mask()
            for ref, shown in ((self.empty_label, ~bm), (self.empty_blank, bm)):
                if ref is None:
                    continue
                ref[:] = np.clip((ref.astype(np.float32) + 1) * ratio - 1, 0, 255).astype(np.uint8)
                for k in keep:   # 残したマスは、上で明るさを合わせた見本
                    x0, y0, x1, y1 = self.box[k]
                    if shown[y0, x0]:
                        ref[y0:y1, x0:x1] = self.empty[y0:y1, x0:x1]
                ref[mask & shown] = canon[mask & shown]
        self.empty[mask] = canon[mask]
        self.last[mask] = canon[mask]
        return len(light)

    def _accept(self, canon: np.ndarray, k: int) -> None:
        x0, y0, x1, y1 = self.around[k]
        self.last[y0:y1, x0:x1] = canon[y0:y1, x0:x1]

    def _card_in(self, d_empty: np.ndarray, k: int, side: float,
                 d_last: np.ndarray | None = None) -> tuple[CardQuad | None, str]:
        """マスの周りで、空のマス目と違う塊がカードの形かを調べる。
        隣のマスに前から置いてあるカードは塊に含めない（今回変わったところ＋このマスの中だけを見る）。
        含めると隣のカードとつながって「はみ出している」と見送ってしまう。"""
        x0, y0, x1, y1 = self.around[k]
        m = d_empty[y0:y1, x0:x1] > self.PIX
        raw = m.copy()   # マス目の外も含めた変化（外枠に届いた塊が、外まで続いているかを見る）
        # 見るのはこのマス＋少しの余白だけ。隣のマスのカード（覚えていなくても）とつながらないように。
        # カードはマスの中に収まるので、余白の端まで続く塊はマスからはみ出している（腕・重なったカード）
        bx0, by0, bx1, by1 = self.box[k]
        mg = int(round(0.08 * side))
        rx0, ry0, rx1, ry1 = bx0 - mg - x0, by0 - mg - y0, bx1 + mg - x0, by1 + mg - y0
        region = np.zeros_like(m)
        region[max(0, ry0):max(0, ry1), max(0, rx0):max(0, rx1)] = True
        m &= region
        # マス目の外（ライフの帯・ボタン・机）は見ない: 帯の数字が変わるとカードとつながって「はみ出し」に見える。
        # 代わりに、マス目の外枠に届く塊は外から入ってきた腕として扱う（下の gx0..gy1）
        w, h = self.model.size
        gx0, gy0, gx1, gy1 = self.m - x0, self.m - y0, self.m + int(w) - x0, self.m + int(h) - y0
        inside = np.zeros_like(m)
        inside[max(0, gy0):max(0, gy1), max(0, gx0):max(0, gx1)] = True
        m &= inside
        mask = m.astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((self.OPEN, self.OPEN), np.uint8))
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cx, cy = (np.mean(self.inner[k][::2]) - x0, np.mean(self.inner[k][1::2]) - y0)
        best, reason = None, "変化が小さい"
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
            if cv2.contourArea(c) < 0.15 * side * side:
                break
            bx, by, bw, bh = cv2.boundingRect(c)
            # 余白の端（マス目の外枠の側は外枠）に届いた塊。外枠の側は、その外まで変わっている時だけ腕
            ex0, ey0, ex1, ey1 = max(rx0, gx0, 0), max(ry0, gy0, 0), min(rx1, gx1, mask.shape[1]), min(ry1, gy1, mask.shape[0])
            inner_hit = (bx <= ex0 + 1 and ex0 > gx0 + 2) or (by <= ey0 + 1 and ey0 > gy0 + 2) \
                or (bx + bw >= ex1 - 1 and ex1 < gx1 - 2) or (by + bh >= ey1 - 1 and ey1 < gy1 - 2)
            if inner_hit or self._crosses_edge(raw, (bx, by, bw, bh), (gx0, gy0, gx1, gy1)):
                # 調べる範囲の外まで続いている塊は腕・体（範囲で切られて四角く見えても、カードではない）
                reason = "マスからはみ出している（腕など）"
                continue
            q = _quad_from_contour(c, (x0, y0))
            if q is None:
                continue
            if cv2.pointPolygonTest(q.corners - np.float32([x0, y0]), (float(cx), float(cy)), False) < 0:
                reason = "マスの外の変化"
                continue
            if q.fill < 0.86:              # カードは 0.9 以上。楕円（手のひら）は 0.785
                reason = "形が四角くない"
            elif abs(q.aspect - CARD_ASPECT) > 0.35:
                reason = "縦横比が違う"
            elif not 0.55 * side <= q.long_px <= 1.6 * self._cell_long(k):
                reason = "大きさがマスと合わない"
            else:
                return q, ""
            if best is None:
                best = q
        return None, reason

    def _is_empty(self, canon: np.ndarray, d_empty: np.ndarray, k: int) -> bool:
        """マス k が空か（空のマス目の見本と一致するか）。
        まずそのままの色の差で見て、違っていても、マスの明るさ・コントラストだけを見本に合わせると一致するなら空。
        部屋の照明をつけると、明るさが上がるだけでなく映像のコントラストも変わる（明るい所はより明るく、暗い所は浮く）ので、
        色ごとに いま ≒ 倍率×見本＋ずれ を当てはめる。木目・絵柄の模様はそのまま重なり、カードは模様が違うので一致しない。
        倍率が大きく外れる時（模様のないものを無理に合わせた）は合わせない。"""
        if self._frac(d_empty, k) < self.EMPTY:
            return True
        x0, y0, x1, y1 = self.inner[k]
        a = cv2.GaussianBlur(canon[y0:y1, x0:x1], (5, 5), 0).astype(np.float32)
        b = cv2.GaussianBlur(self.empty[y0:y1, x0:x1], (5, 5), 0).astype(np.float32)
        # 明るさの比だけ（模様の少ない白いマスは、こちらの方が安定する）
        gain = np.median(((a + 1) / (b + 1)).reshape(-1, 3), axis=0)
        if np.all((gain > 0.7) & (gain < 1.5)) and \
                float((np.abs(a + 1 - (b + 1) * gain).max(axis=2) > self.PIX).mean()) < self.EMPTY:
            return True
        res = np.zeros(a.shape[:2], np.float32)
        for ch in range(3):
            bc, ac = b[..., ch].ravel(), a[..., ch].ravel()
            vb = float(bc.var())
            g = float(((bc - bc.mean()) * (ac - ac.mean())).mean() / vb) if vb > 1e-3 else 1.0
            if not 0.6 < g < 1.8:
                return False
            o = float(ac.mean() - g * bc.mean())
            res = np.maximum(res, np.abs(a[..., ch] - (g * b[..., ch] + o)))
        return float((res > self.PIX).mean()) < self.EMPTY

    FIT_MIN = 0.5       # 縁の直線の当てはまりがこれ以上ならカード

    def _fit_card(self, canon: np.ndarray, d_empty: np.ndarray, k: int, horiz: bool | None = None) -> CardQuad | None:
        """変化の塊の形では決まらない時（少しはみ出している・隣のカードとつながる・背景と同じ色で欠ける）、
        カードの縁の直線を探してカードの大きさの長方形を当てはめる。
        縁 = いまの画像にあって空のマス目の画像にはない輪郭線。長方形の4辺のうち、強い方の3辺が縁に乗り、
        中もある程度変わっていればカード（はみ出した・隣と接した1辺は弱くてよい）。腕・手は直線の辺がそろわない。"""
        side = self.model.cell_side
        bx0, by0, bx1, by1 = self.box[k]
        mg = int(0.35 * side)
        H, W = canon.shape[:2]
        x0, y0, x1, y1 = max(0, bx0 - mg), max(0, by0 - mg), min(W, bx1 + mg), min(H, by1 + mg)
        c = cv2.GaussianBlur(cv2.cvtColor(canon[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), (3, 3), 0)
        e = cv2.GaussianBlur(cv2.cvtColor(self.empty[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), (3, 3), 0)
        ee = cv2.dilate(cv2.Canny(e, 40, 100), np.ones((5, 5), np.uint8))
        E = cv2.dilate(((cv2.Canny(c, 40, 100) > 0) & (ee == 0)).astype(np.uint8),
                       np.ones((3, 3), np.uint8)).astype(np.float32)
        M = (d_empty[y0:y1, x0:x1] > self.PIX).astype(np.float32)
        h, w = E.shape
        cx0, cy0 = (bx0 + bx1) / 2 - x0, (by0 + by1) / 2 - y0
        r = int(0.25 * side)
        cs = np.arange(-r, r + 1, 4)
        CX, CY = (v.ravel() for v in np.meshgrid(cx0 + cs, cy0 + cs))
        n = 32
        t = np.linspace(-0.5, 0.5, n, endpoint=False) + 0.5 / n
        best, arg = 0.0, None
        for L in (0.86 * side, 0.92 * side):
            for hz in ((False, True) if horiz is None else (horiz,)):   # horiz を渡したらその向きだけ
                a, b = (L, L / CARD_ASPECT) if hz else (L / CARD_ASPECT, L)   # 幅, 高さ
                per = np.concatenate([np.stack([t * a, np.full(n, -b / 2)], 1), np.stack([t * a, np.full(n, b / 2)], 1),
                                      np.stack([np.full(n, -a / 2), t * b], 1), np.stack([np.full(n, a / 2), t * b], 1)])
                ins = np.stack(np.meshgrid(np.linspace(-a / 2 + 4, a / 2 - 4, 7),
                                           np.linspace(-b / 2 + 4, b / 2 - 4, 9)), -1).reshape(-1, 2)
                for ang in np.deg2rad(np.arange(-24, 25, 4)):
                    R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
                    p, q = per @ R.T, ins @ R.T
                    px = np.clip((CX[:, None] + p[None, :, 0]).round().astype(int), 0, w - 1)
                    py = np.clip((CY[:, None] + p[None, :, 1]).round().astype(int), 0, h - 1)
                    sides = np.sort(E[py, px].reshape(len(CX), 4, n).mean(axis=2), axis=1)
                    qx = np.clip((CX[:, None] + q[None, :, 0]).round().astype(int), 0, w - 1)
                    qy = np.clip((CY[:, None] + q[None, :, 1]).round().astype(int), 0, h - 1)
                    fin = M[qy, qx].mean(axis=1)
                    score = sides[:, 1:].mean(axis=1) * np.minimum(1.0, fin / 0.5)
                    i = int(np.argmax(score))
                    if score[i] > best:
                        best, arg = float(score[i]), (CX[i] + x0, CY[i] + y0, a, b, float(np.rad2deg(ang)), float(fin[i]), L)
        if arg is None or best < self.FIT_MIN:
            return None
        cx, cy, a, b, deg, fin, L = arg
        if not (bx0 <= cx <= bx1 and by0 <= cy <= by1):
            return None   # 真ん中がこのマスの外: 隣のマスのカード
        pts = _order_portrait(cv2.boxPoints(((cx, cy), (a, b), deg)).astype(np.float32))
        top = pts[1] - pts[0]
        return CardQuad(pts, bool(abs(top[0]) < abs(top[1])), True, fill=fin, long_px=float(L))

    @staticmethod
    def _crosses_edge(raw: np.ndarray, rect, g) -> bool:
        """塊がマス目の外枠に届いていて、そのすぐ外（帯・机）も広く変わっていれば、外から入ってきた腕。
        端のマスのカードは外枠に届いても外は変わらない（帯の数字の変化は細く少ないので腕とは見ない）。"""
        bx, by, bw, bh = rect
        gx0, gy0, gx1, gy1 = g
        H, W = raw.shape
        strips = []
        if by <= gy0 + 2:
            strips.append(raw[max(0, gy0 - 14):max(0, gy0 - 3), bx:bx + bw])
        if by + bh >= gy1 - 2:
            strips.append(raw[min(H, gy1 + 3):min(H, gy1 + 14), bx:bx + bw])
        if bx <= gx0 + 2:
            strips.append(raw[by:by + bh, max(0, gx0 - 14):max(0, gx0 - 3)])
        if bx + bw >= gx1 - 2:
            strips.append(raw[by:by + bh, min(W, gx1 + 3):min(W, gx1 + 14)])
        return any(st.size and st.mean() > 0.35 for st in strips)

    def _cell_long(self, k: int) -> float:
        q = self.model.cells[k]
        return float(max(np.ptp(q[:, 0]), np.ptp(q[:, 1])))
