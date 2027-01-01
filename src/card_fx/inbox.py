"""カード登録の受け箱（assets/inbox/）と、認識の履歴（/admin の「履歴」）。

受け箱: マス目モードでカードを認識するたびに、切り出したカード画像（PNG）と判定（JSON）を1組ずつ残す。
  /admin の「登録」で、種類ごと・似た画像ごとにまとめて（同じカードを何回か置くと1つの山になる）、
  名前を付けてまとめて登録する（library.save_sample）。古いものから消して INBOX_MAX 件まで。
  連続登録中（auto_register）は残さない。

似た画像のまとめ方: 認識と同じ特徴（recognizer._features の 全体・絵柄の輪郭の向き、同じ重み）
  の相関を、そのままと 180° 回したものの大きい方で比べる。古い順に、いちばん近い山（山の最初の 8 枚との平均）が
  しきい値以上ならその山へ、なければ新しい山（貪欲法）。種類（通常・効果…）が違うものは同じ山にしない。
  assets/.cache/warps の実際の切り出し 56 枚（手で 8 組に分けたもの）で調べた値:
  しきい値 0.45 で 同じ山の組のうち正しい割合 0.89・同じカードの組を同じ山にできた割合 0.43、0.55 で 0.94・0.34。
  手が写った・切り出しがずれた画像は同じカードでも相関が低い（0.1〜0.3）ので、分かれた山は手で名前を揃えて登録する。

認識の履歴: 置いた・取った・表にした・見送った・ドローなどを、そのマスの小さな画像と一緒にメモリに最新 RECOG_MAX 件。
engine からは on_placed（_on_placed の最後）と on_event（emit）だけが呼ばれる。どちらも失敗しても engine を止めない。
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from . import osdep
from .recognizer import WEIGHTS, _features

INBOX_MAX = 2000
RECOG_MAX = 200
CLUSTER_THR = 0.45
KINDS = ["通常", "効果", "融合", "儀式", "魔法", "罠", "裏向き"]
ROLE_LABELS = {"monster": "モンスター", "st": "魔法・罠", "field": "フィールド", "gy": "墓地", "deck": "デッキ",
               "extra": "融合デッキ"}
_ID = re.compile(r"^[0-9A-Za-z_-]+$")


def kind_of(name: str | None, kind5: str | None, st_type: str | None = None) -> str:
    """engine._on_placed の判定（⑥ の kind5・魔法罠ゾーンの st_type・裏向き）から、種類の札（KINDS のどれか）。"""
    if name == "_back" or st_type == "裏向き" or kind5 == "セット":
        return "裏向き"
    k = kind5 or ""
    if k.endswith("モンスター") and k[:-5] in KINDS:
        return k[:-5]
    if k in ("魔法", "フィールド"):   # フィールドカードは魔法
        return "魔法"
    if k == "罠":
        return "罠"
    return "効果" if k == "モンスター" else (k or "不明")


def _valid_name(name: str) -> str:
    name = (name or "").strip()
    if not name or "/" in name or "@" in name or name.startswith(".") or "\\" in name:
        raise ValueError("カード名に / や @ は使えません")
    return name


def _next_paths(cards_dir: Path, name: str, n: int) -> list[Path]:
    """save_sample と同じ付け方で、次に使うファイル名を n 個（書かない。dry_run 用）。"""
    out, k = [], 1
    while len(out) < n:
        p = cards_dir / (f"{name}.png" if k == 1 else f"{name}@{k}.png")
        if not p.exists() and p not in out:
            out.append(p)
        k += 1
    return out


# ---- 受け箱 ----------------------------------------------------------------------------------
class Inbox:
    def __init__(self, folder: Path, limit: int = INBOX_MAX):
        self.dir = folder
        self.limit = limit
        self.lock = threading.Lock()
        self._feat: dict[str, tuple] = {}   # id → (そのままの特徴, 180° 回した特徴)。float16 で持つ
        self._meta: dict[str, dict] = {}    # id → JSON の中身（読み直さない）
        self._seq = 0
        self.engine = None   # 上下の向きを決めるのに登録カードを使う（get で付ける）

    def add(self, warp: np.ndarray, meta: dict) -> str:
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self._seq += 1
            iid = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}{self._seq % 100:02d}"
        meta = dict(meta, id=iid)
        osdep.imwrite(str(self.dir / f"{iid}.png"), warp)
        (self.dir / f"{iid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        self._prune()
        return iid

    def _prune(self) -> None:
        pngs = sorted(self.dir.glob("*.png"))
        for p in pngs[:max(0, len(pngs) - self.limit)]:
            self.remove([p.stem])

    def path(self, iid: str) -> Path | None:
        if not _ID.match(iid or ""):
            return None
        p = self.dir / f"{iid}.png"
        return p if p.is_file() else None

    def items(self) -> list[dict]:
        """古い順。JSON が壊れていても画像があれば出す。"""
        out = []
        if not self.dir.exists():
            return out
        for p in sorted(self.dir.glob("*.png")):
            iid = p.stem
            m = self._meta.get(iid)
            if m is None:
                try:
                    m = json.loads((self.dir / f"{iid}.json").read_text(encoding="utf-8"))
                except (FileNotFoundError, json.JSONDecodeError):
                    m = {"kind": "不明"}
                m["id"] = iid
                self._meta[iid] = m
            out.append(m)
        return out

    def remove(self, ids: list[str], trash: bool = False) -> int:
        """捨てる。trash=True なら .trash に移す（restore で戻せる。1 日たったものは消す）。"""
        n = 0
        tdir = self.dir / ".trash"
        if trash:
            tdir.mkdir(parents=True, exist_ok=True)
        for iid in ids:
            if not _ID.match(iid or ""):
                continue
            for ext in (".png", ".json"):
                try:
                    src = self.dir / f"{iid}{ext}"
                    if trash:
                        src.replace(tdir / src.name)
                    else:
                        src.unlink()
                    n += ext == ".png"
                except FileNotFoundError:
                    pass
            self._feat.pop(iid, None)
            self._meta.pop(iid, None)
        if trash:
            old = time.time() - 86400
            for f in tdir.iterdir():
                try:
                    if f.stat().st_mtime < old:
                        f.unlink()
                except OSError:
                    pass
        return n

    def restore(self, ids: list[str]) -> int:
        """remove(trash=True) で捨てたものを戻す。"""
        n = 0
        tdir = self.dir / ".trash"
        for iid in ids:
            if not _ID.match(iid or ""):
                continue
            for ext in (".png", ".json"):
                try:
                    (tdir / f"{iid}{ext}").replace(self.dir / f"{iid}{ext}")
                    n += ext == ".png"
                except FileNotFoundError:
                    pass
        return n

    def _features(self, iid: str):
        f = self._feat.get(iid)
        if f is None:
            img = osdep.imread(str(self.dir / f"{iid}.png"))
            if img is None:
                return None
            f = tuple(tuple(v.astype(np.float16) for v in _features(im))
                      for im in (img, cv2.rotate(img, cv2.ROTATE_180)))
            self._feat[iid] = f
        return f

    @staticmethod
    def _sim(a, b) -> float:
        """認識と同じ重みの相関。b は そのまま・180° の大きい方（置いた向きが逆でも同じカード）。"""
        return max(sum(w * float(np.dot(x.astype(np.float32), y.astype(np.float32)))
                       for w, x, y in zip(WEIGHTS, a[0], bv)) for bv in b)

    def stacks(self, thr: float = CLUSTER_THR) -> list[dict]:
        """種類ごとに、似た画像を山にまとめる（古い順の貪欲法）。山は新しいものが上。"""
        groups: dict[str, list[dict]] = {}
        for it in self.items():
            groups.setdefault(it.get("kind") or "不明", []).append(it)
        out = []
        for kind in KINDS + sorted(k for k in groups if k not in KINDS):
            items = groups.get(kind)
            if not items:
                continue
            stacks: list[list] = []   # [(item, feat), ...]
            for it in items:
                f = self._features(it["id"])
                if f is None:
                    continue
                best, bs = None, -1.0
                for st in stacks:
                    v = float(np.mean([self._sim(f, g) for _, g in st[:8]]))
                    if v > bs:
                        best, bs = st, v
                if best is not None and bs >= thr:
                    best.append((it, f))
                else:
                    stacks.append([(it, f)])
            res = []
            for st in stacks:
                its = [it for it, _ in st]
                names = [it.get("name") for it in its if it.get("recognized") and it.get("name")]
                cands = [it.get("candidate") for it in its if it.get("candidate") and it.get("candidate") not in ("_back", "裏向き")]
                suggest = max(set(names), key=names.count) if names else ""
                near = max(set(cands), key=cands.count) if cands else ""
                if self.engine is not None:   # 裏向きの山も（暗いカードを裏向きと間違えたものを、表向きで登録できるように）
                    for it, fl in zip(its, stack_flips(self.engine, self, its)):
                        it["flip"] = fl
                res.append({"items": its[::-1], "suggest": suggest, "near": near,
                            "t": its[-1].get("time", ""), "unknown": not names})
            res.sort(key=lambda s: s["t"], reverse=True)
            out.append({"kind": kind, "count": len(items), "stacks": res})
        return out


# ---- 認識の履歴（メモリだけ） -------------------------------------------------------------------
class RecogLog:
    def __init__(self, limit: int = RECOG_MAX):
        self.entries: deque[dict] = deque(maxlen=limit)
        self.pngs: dict[int, bytes] = {}
        self.lock = threading.Lock()
        self.seq = 0

    def add(self, entry: dict, img: np.ndarray | None) -> None:
        png = None
        if img is not None and img.size:
            h, w = img.shape[:2]
            sc = min(1.0, 120 / max(h, w))
            small = cv2.resize(img, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".png", small)
            png = buf.tobytes() if ok else None
        with self.lock:
            self.seq += 1
            entry = dict(entry, id=self.seq, img=png is not None)
            if len(self.entries) == self.entries.maxlen:
                self.pngs.pop(self.entries[0]["id"], None)
            self.entries.append(entry)
            if png is not None:
                self.pngs[self.seq] = png

    def list(self) -> list[dict]:
        with self.lock:
            return [dict(e) for e in self.entries]

    def png(self, eid: int) -> bytes | None:
        with self.lock:
            return self.pngs.get(eid)


# ---- engine から呼ぶところ -------------------------------------------------------------------------
_lock = threading.Lock()


def get(engine) -> tuple[Inbox, RecogLog]:
    """engine ごとに1つ（engine の __init__ は変えずに、初めて使う時に作る）。"""
    with _lock:
        if getattr(engine, "_inbox", None) is None:
            engine._inbox = Inbox(engine.assets / "inbox")
            engine._inbox.engine = engine
            engine._recog = RecogLog()
        return engine._inbox, engine._recog


def _role(engine, cell) -> str:
    try:
        return ROLE_LABELS.get(engine.zone_of(cell), "") if cell is not None and engine.grid_det is not None else ""
    except Exception:
        return ""


def _cell_name(engine, cell) -> str:
    g = engine.grid_det
    return g.model.name(cell) if g is not None and cell is not None else ""


def on_placed(engine, *, cell, zone, warp, m, kind5, st_type, flip_only, recog_ms) -> None:
    """_on_placed で認識が終わった時（連続登録の時は呼ばれない）。マス目モードの時だけ受け箱に残す。"""
    if cell is None:
        return
    inbox, log = get(engine)
    kind = kind_of(m.name, kind5, st_type)
    from .engine import label
    name = m.name if m.name and m.name != "_back" else None
    meta = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "cell": int(cell), "cell_name": _cell_name(engine, cell),
            "zone": _role(engine, cell), "kind": kind, "name": name, "recognized": m.name is not None,
            "candidate": m.candidate or "", "candidate_label": label(m.candidate) if m.candidate else "",
            "score": round(float(m.score), 3), "second": round(float(m.second), 3), "flipped": bool(flip_only)}
    inbox.add(warp, meta)
    with engine.lock:
        s7 = (engine.cell_diag.get(cell) or {}).get("s7")
    log.add({"time": time.strftime("%H:%M:%S"), "cell": int(cell), "cell_name": meta["cell_name"], "zone": meta["zone"],
             "result": "flipped" if flip_only else "placed", "kind": kind,
             "name": label(m.name) if m.name else None, "candidate": label(m.candidate) if m.candidate else "",
             "score": meta["score"], "second": meta["second"], "recognized": m.name is not None,
             "recog_ms": round(float(recog_ms), 1), "s7_before": s7, "zone_text": zone}, warp)


_CELL = re.compile(r"マス (\d+)-(\d+)")


def on_event(engine, event: dict) -> None:
    """emit された出来事のうち、取られた・見送り・ドロー・表示形式の変更を履歴に残す（置いたのは on_placed）。"""
    typ, text = event.get("type"), str(event.get("text") or "")
    if typ == "removed":
        result = "removed"
    elif typ == "ignored":
        result = "ignored"
    elif typ == "info" and text.startswith("ドローではない"):
        result = "nodraw"
    elif typ == "info" and text.startswith("ドロー"):
        result = "drawn"
    elif typ == "info" and "表示に変更" in text:
        result = "pos"
    else:
        return
    g = engine.grid_det
    mm = _CELL.search(str(event.get("zone") or "") + " " + text)
    cell = None
    if mm and g is not None:
        r, c = int(mm.group(1)) - 1, int(mm.group(2)) - 1
        if 0 <= r < g.model.rows and 0 <= c < g.model.cols:
            cell = r * g.model.cols + c
    _, log = get(engine)
    log.add({"time": event.get("time") or time.strftime("%H:%M:%S"), "cell": cell,
             "cell_name": _cell_name(engine, cell), "zone": _role(engine, cell), "result": result,
             "text": text}, _cell_crop(engine, cell))


def _cell_crop(engine, cell) -> np.ndarray | None:
    """いまのカメラ画像から、そのマスの辺り（周りを少し含む）を切り出す。"""
    if cell is None:
        return None
    gv = engine.grid_view()
    frame = engine.frame
    if not gv or frame is None:
        return None
    q = np.float32(gv["cells"][cell])
    fh, fw = frame.shape[:2]
    x0, y0 = q.min(axis=0)
    x1, y1 = q.max(axis=0)
    mx, my = (x1 - x0) * 0.15, (y1 - y0) * 0.15
    x0, x1 = int(max(0, (x0 - mx) * fw)), int(min(fw, (x1 + mx) * fw))
    y0, y1 = int(max(0, (y0 - my) * fh)), int(min(fh, (y1 + my) * fh))
    return frame[y0:y1, x0:x1].copy() if x1 > x0 and y1 > y0 else None


def recog_list(engine) -> list[dict]:
    """履歴（新しい順）。⏱（演出までの時間）は認識の後で決まるので、そのマスの最新の記録なら今の値を足す。"""
    _, log = get(engine)
    entries = log.list()
    with engine.lock:
        diag = {k: dict(v) for k, v in engine.cell_diag.items()}
    seen = set()
    for e in reversed(entries):
        if e.get("result") in ("placed", "flipped") and e.get("cell") is not None and e["cell"] not in seen:
            seen.add(e["cell"])
            s7 = (diag.get(e["cell"]) or {}).get("s7")
            if s7 and s7 != e.get("s7_before") and not e.get("timing"):
                e["timing"] = s7
        e.pop("s7_before", None)
    return entries[::-1]


# ---- 登録（ライブラリ） -----------------------------------------------------------------------------
def library_view(engine) -> list[dict]:
    """登録カードを種類ごとに（通常・効果・融合・儀式・魔法・罠・裏向き）。"""
    from .card_type import MONSTER, SPELL, TRAP, monster_kind
    lib = engine.library
    groups: dict[str, list] = {}
    for c in engine.cards():
        name = c["name"]
        with engine.lock:
            t = lib.type_of(name)
            ab = lib.frame_of(name)
        if name == "_back":
            kind = "裏向き"
        elif t == MONSTER:
            kind = monster_kind(ab) if ab is not None else "効果"
        elif t == SPELL:
            kind = "魔法"
        elif t == TRAP:
            kind = "罠"
        else:
            kind = "不明"
        groups.setdefault(kind, []).append({"name": name, "label": c["label"], "files": c["files"]})
    return [{"kind": k, "cards": groups[k]} for k in KINDS + sorted(k for k in groups if k not in KINDS) if k in groups]


def register(engine, name: str, ids: list[str], dry_run: bool = False, flips: list | None = None) -> dict:
    """受け箱の画像を name で登録する（同じ名前があれば name@2, name@3 … と追加）。登録したものは受け箱から消す。"""
    name = _valid_name(name)
    inbox, _ = get(engine)
    imgs = []
    for k, iid in enumerate(ids):
        p = inbox.path(str(iid))
        img = osdep.imread(str(p)) if p else None
        if img is not None:
            if flips is not None and k < len(flips) and flips[k]:
                img = cv2.rotate(img, cv2.ROTATE_180)   # 上を向けて保存する（登録カードの向きをそろえる）
            imgs.append((str(iid), img))
    if not imgs:
        raise ValueError("登録する画像がありません")
    if dry_run:
        return {"dry_run": True, "name": name,
                "files": [p.name for p in _next_paths(engine.library.cards_dir, name, len(imgs))]}
    files = []
    with engine.lock:
        for _, img in imgs:   # 1 枚ごとに読み直すと登録カード全部の特徴を毎回計算して遅いので、最後に 1 回
            files.append(engine.library.save_sample(name, img, reload=False).name)
        engine.library.reload()
    inbox.remove([iid for iid, _ in imgs])
    engine.emit(type="register", name=name, file="、".join(files))
    if name != "_back":   # 読み上げを作り置き（register_last と同じ）
        threading.Thread(target=lambda: [engine._make_voice(v) for v in engine._voice_variants(name)],
                         daemon=True).start()
    return {"name": name, "files": files}


def rename_card(engine, old: str, new: str) -> dict:
    """登録カードの名前を変える。new がもうあれば、そのカードの追加サンプルにする。音・映像の割り当ても移す。"""
    new = _valid_name(new)
    old = (old or "").strip()
    if old == new:
        return {"files": []}
    lib = engine.library
    with engine.lock:
        srcs = sorted(p for p in lib.cards_dir.glob("*.png") if p.stem.split("@")[0] == old)
        if not srcs:
            raise ValueError(f"{old} は登録されていません")
        dsts = _next_paths(lib.cards_dir, new, len(srcs))
        for s, d in zip(srcs, dsts):
            s.rename(d)
        lib.reload()
        try:   # 音・映像の割り当て（effects.json）も新しい名前へ（新しい名前に割り当てがなければ）
            data = json.loads(engine.effects_path.read_text(encoding="utf-8"))
            if old in data and new not in data:
                data[new] = data.pop(old)
                engine.effects_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except (FileNotFoundError, json.JSONDecodeError):
            pass
    engine.emit(type="info", text=f"{old} の名前を {new} に変えました（読み込み直し）")
    return {"files": [d.name for d in dsts]}


# ---- 上下の向きと「絵だけ」の画像 ------------------------------------------------------------------
# 登録カード（assets/cards、上下を正しくそろえてある）の平均の並び（上に名前の帯と星・真ん中に絵・下に文字の欄）と
# 比べて、受け箱の画像が上下逆かを決める。同じ山の中は互いの向きをそろえ、山全体の向きは多数決（名前が分かった
# 画像は照合の向きを強く信じる）。登録の時は上を向けて保存する。カード名は真ん中の絵で決まるので、登録画面には
# 絵の部分だけを見せる（絵の窓の縁を、決まった位置の近くで探して切る）。
_art_cache: dict[tuple, bytes] = {}
_tpl: dict = {}


def _layout_vec(im):
    g = cv2.cvtColor(cv2.resize(im, (20, 29), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(np.float32)
    v = np.concatenate([g[..., 0].ravel(), 0.5 * g[..., 1].ravel(), 0.5 * g[..., 2].ravel()])
    return (v - v.mean()) / (v.std() + 1e-6)


def _layout_tpl(engine):
    # 登録カードのフォルダを見直すのは 10 秒に 1 回まで（前は画像 1 枚ごとに全ファイルを stat していて、受け箱の一覧に 1 分かかった）
    if _tpl.get("t") is not None and time.time() - _tpl.get("checked", 0) < 10:
        return _tpl["t"]
    d = engine.library.cards_dir
    files = sorted(f for f in d.glob("*.png") if not f.stem.startswith("_back")) if d.exists() else []
    key = tuple((f.name, f.stat().st_mtime) for f in files)
    _tpl["checked"] = time.time()
    if _tpl.get("key") != key:
        _up_cache.clear()
        vs = [_layout_vec(im) for im in (osdep.imread(str(f)) for f in files) if im is not None]
        _tpl.update(key=key, t=np.mean(vs, axis=0) if vs else None)
    return _tpl["t"]


_up_cache: dict[str, float] = {}   # 受け箱の画像 id → upright_score（見本が変わったら消す）


def upright_score(engine, img) -> float:
    """正なら今の向きで上向き、負なら上下逆（大きさは確からしさ）。"""
    t = _layout_tpl(engine)
    if t is None:
        return 0.0
    return float((_layout_vec(img) * t).mean() - (_layout_vec(cv2.rotate(img, cv2.ROTATE_180)) * t).mean())


def stack_flips(engine, box: "Inbox", items: list[dict]) -> list[bool]:
    """山の画像それぞれを上向きにするには 180° 回すか。"""
    if not items:
        return []
    ref = box._features(items[0]["id"])
    rel, votes = [], 0.0
    for it in items:
        f = box._features(it["id"])
        r = False
        if ref is not None and f is not None and it is not items[0]:
            straight = sum(w * float(np.dot(x.astype(np.float32), y.astype(np.float32))) for w, x, y in zip(WEIGHTS, f[0], ref[0]))
            rot = sum(w * float(np.dot(x.astype(np.float32), y.astype(np.float32))) for w, x, y in zip(WEIGHTS, f[1], ref[0]))
            r = rot > straight   # 1 枚目と逆向き
        rel.append(r)
        cand = it.get("name") if it.get("recognized") else it.get("candidate")
        if cand and cand != "_back" and (it.get("recognized") or float(it.get("score") or 0) >= 0.42):
            # 照合で登録カード（上向きにそろえてある）と比べた向き。名前が決まったものは強く、近い候補は少し
            v = (-1.0 if it.get("flipped") else 1.0) * (0.3 if it.get("recognized") else 0.1)
        else:
            _layout_tpl(engine)   # 見本が変わっていれば _up_cache を消す
            v = _up_cache.get(it["id"])
            if v is None:
                img = osdep.imread(str(box.dir / f"{it['id']}.png"))
                v = _up_cache[it["id"]] = upright_score(engine, img) if img is not None else 0.0
        votes += -v if r else v   # 1 枚目の向きに直して足す
    flip0 = votes < 0
    return [flip0 != r for r in rel]


def _art_rect(img):
    """上向きにしたカードの画像で、絵の窓の位置（決まった位置 ART_BOX の近くで、縁の線がいちばん強い所）。"""
    from .recognizer import ART_BOX
    W, H = 236, 344
    g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32), (3, 3), 0)
    gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)); gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
    x0, y0, x1, y1 = (int(v * n) for v, n in zip(ART_BOX, (W, H, W, H)))
    rp = np.median(gy[:, x0 + 10:x1 - 10], axis=1)
    cp = np.median(gx[y0 + 10:y1 - 10, :], axis=0)
    dy, dx = int(0.06 * H), int(0.06 * W)
    def best(prof, a, b, d, n):
        bs, ba, bb = -1, a, b
        for s_ in range(-d, d + 1):
            for k in (-3, -2, -1, 0, 1, 2, 3):   # 大きさの違いは少しだけ
                aa, b2 = a + s_, b + s_ + k * 2
                if aa < 1 or b2 >= n - 1:
                    continue
                v = prof[aa] + prof[b2]
                if v > bs:
                    bs, ba, bb = v, aa, b2
        return ba, bb
    yy0, yy1 = best(rp, y0, y1, dy, H)
    xx0, xx1 = best(cp, x0, x1, dx, W)
    h, w = img.shape[:2]
    return int(xx0 / W * w), int(yy0 / H * h), int(xx1 / W * w), int(yy1 / H * h)


def art_png(engine, iid: str, flip: bool) -> bytes | None:
    key = (iid, flip)
    if key in _art_cache:
        return _art_cache[key]
    p = get(engine)[0].path(iid)
    img = osdep.imread(str(p)) if p else None
    if img is None:
        return None
    if flip:
        img = cv2.rotate(img, cv2.ROTATE_180)
    x0, y0, x1, y1 = _art_rect(img)
    ok, buf = cv2.imencode(".png", img[y0:y1, x0:x1])
    if not ok:
        return None
    if len(_art_cache) > 4000:
        _art_cache.clear()
    _art_cache[key] = buf.tobytes()
    return _art_cache[key]
