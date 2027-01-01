"""カード別の演出（effects/）を読み、カード名から演出を引く・対象のマスを決める・音を作る。

  effects/cards/<演出の名前>/effect.json    カードの演出（ほかの人が足すのはここ）
  effects/system/<演出の名前>/effect.json   攻撃・破壊などの共通の演出
  effects/examples/<演出の名前>/             書き方のお手本
  assets/effects/<演出の名前>/effect.json   自分だけの演出（公開しない）。同じカードがあればこちらを使う

フォルダを置くだけで読み込む（起動したままでも 1 秒以内に読み直す）。書き方は effects/README.md。
同じカードの別案（"variant": true）は、assets/effects/use.json に {"カード名": "演出の名前"} と書いた時だけ使う。
壊れた effect.json はその 1 つだけを飛ばし、ほかの演出は動く。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIRS = [ROOT / "effects" / "examples", ROOT / "effects" / "system", ROOT / "effects" / "cards", ROOT / "assets" / "effects"]   # 後ろが優先
SOUND_EXT = (".wav", ".mp3", ".ogg", ".flac")
ID_RE = re.compile(r"[a-z0-9_]+\Z")
USE = ROOT / "assets" / "effects" / "use.json"
_lock = threading.Lock()
_table: dict = {}
_index: dict[str, str] = {}
_folders: dict[str, Path] = {}
_sig: tuple | None = None
_checked = 0.0
_rev = 0
_made: dict[str, str] = {}   # 作った音の元（書き直したら作り直す）


def norm(name: str | None) -> str:
    return "".join(ch for ch in (name or "") if ch not in "・･ 　-ー－―「」").lower()


def _scan() -> tuple:
    """今ある演出のファイルと更新時刻。"""
    out = []
    for base in DIRS:
        for p in sorted(base.glob("*/effect.js*")):
            try:
                out.append((str(p), p.stat().st_mtime_ns))
            except OSError:
                pass   # 見ている間に消えた
    if USE.exists():
        out.append((str(USE), USE.stat().st_mtime_ns))
    return tuple(out)


def _choices(cards: dict) -> dict[str, str]:
    """自分で選んだ演出（use.json）。"""
    if not USE.exists():
        return {}
    try:
        d = json.loads(USE.read_text(encoding="utf-8"))
        bad = [v for v in d.values() if v not in cards]
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print(f"[effects] use.json は使えません: {e}", flush=True)
        return {}
    if bad:
        print(f"[effects] use.json の演出が見つかりません: {', '.join(map(str, bad))}", flush=True)
    return {norm(k): v for k, v in d.items() if v in cards}


def read_effect(folder: Path) -> dict:
    """effect.json を 1 つ読む。形がおかしければ ValueError。"""
    d = json.loads((folder / "effect.json").read_text(encoding="utf-8"))
    if not isinstance(d, dict):
        raise ValueError("{ } で囲んだ形にしてください")
    if not ID_RE.match(folder.name):
        raise ValueError("フォルダの名前は、半角の小文字・数字・_ だけにしてください")
    dur = d.setdefault("dur", 3.0)
    if isinstance(dur, bool) or not isinstance(dur, (int, float)) or not 0 < dur <= 30:
        raise ValueError("dur（長さ）は 0〜30 秒の数にしてください")
    names = d.setdefault("names", [])
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError('names（カード名）は ["カード名"] の形にしてください')
    d.setdefault("snd", [])
    for key in ("fx", "snd"):
        rows = d.setdefault(key, [])
        if key == "snd" and isinstance(rows, str):
            continue
        ok = isinstance(rows, list) and all(
            isinstance(r, list) and len(r) in (2, 3) and isinstance(r[0], (int, float)) and isinstance(r[1], str)
            and (len(r) == 2 or isinstance(r[2], dict)) for r in rows)
        if not ok:
            raise ValueError(f'{key} は [[開始秒, "部品", {{引数}}], ...] の形にしてください')
        d[key] = [[r[0], r[1], r[2] if len(r) == 3 else {}] for r in rows]
    if (folder / "effect.js").exists():
        d["js"] = True
    return d


def table() -> dict:
    """演出の表（ファイルが変わっていれば読み直す）。"""
    global _table, _index, _folders, _sig, _checked, _rev
    now = time.monotonic()
    if _sig is not None and now - _checked < 1.0:
        return _table
    with _lock:
        if _sig is not None and now - _checked < 1.0:
            return _table
        sig = _scan()
        _checked = time.monotonic()
        if sig == _sig:
            return _table
        cards, index, folders = {}, {}, {}
        for base in DIRS:
            for p in sorted(base.glob("*/effect.json")):
                try:
                    d = read_effect(p.parent)
                except (OSError, ValueError) as e:
                    print(f"[effects] {p.parent.name} は使えません: {e}", flush=True)
                    continue
                cards[p.parent.name], folders[p.parent.name] = d, p.parent
                if not d.get("variant"):
                    index.update({norm(n): p.parent.name for n in d["names"]})
        index.update(_choices(cards))
        _table, _index, _folders, _sig = cards, index, folders, sig
        _rev += 1
    return _table


def rev() -> int:
    """読み直した回数（ステージが、表を取り直すかどうかを決める）。"""
    table()
    return _rev


def special_of(name: str | None) -> str | None:
    table()
    return _index.get(norm(name)) if name else None


def script(fx: str) -> str | None:
    """effect.js を、ほかの演出と名前がぶつからないように包んで返す。"""
    if not table().get(fx, {}).get("js"):
        return None
    try:
        src = (_folders[fx] / "effect.js").read_text(encoding="utf-8")
    except (OSError, KeyError, UnicodeDecodeError):
        return None
    return f'(function (part) {{ "use strict";\n{src}\n}})(cfxPartFor({json.dumps(fx)}));\n'


def sound_key(fx: str) -> str:
    """演出の音の名前（SoundBank）。表で既にある音を名前で指していればそれ。"""
    snd = table().get(fx, {}).get("snd")
    return snd if isinstance(snd, str) else f"cfx_{fx}"


def sound_file(fx: str) -> Path | None:
    """演出のフォルダに置いた音（sound.wav など）。"""
    table()
    f = _folders.get(fx)
    return next((f / f"sound{e}" for e in SOUND_EXT if (f / f"sound{e}").exists()), None) if f else None


def _sound_src(fx: str, d: dict) -> str:
    p = sound_file(fx)
    return f"{p}:{p.stat().st_mtime_ns}" if p else json.dumps([d.get("snd"), d.get("dur"), d.get("big")])


def sound_stale(fx: str) -> bool:
    """作った後で、音の書き方や sound.* が変わったか。"""
    return fx in _made and _made[fx] != _sound_src(fx, table().get(fx, {}))


def make_sound(fx: str, d: dict):
    """演出の音（48kHz・2ch）。フォルダの sound.* があればそれ、無ければ "snd" の部品から作る。"""
    from .fxsound import render
    p = sound_file(fx)
    if p is None:
        return render(d["snd"], float(d["dur"]), seed=sum(map(ord, fx)) % 1000, big=float(d.get("big", 0.6)))
    import soundfile as sf
    from .audio import _to_stream_format
    data, sr = sf.read(p, dtype="float32", always_2d=True)
    return _to_stream_format(data, sr)


def render_sounds(bank, only: list[str] | None = None) -> int:
    """表の音を作って bank.sounds に入れる。assets/sounds/cfx_<名前>.* があればそちらを使う。"""
    n = 0
    for fx, d in list(table().items()):
        if only and fx not in only:
            continue
        snd = d.get("snd")
        key = f"cfx_{fx}"
        if not isinstance(snd, list) or (key in bank.sounds and not only):
            continue
        try:
            data = make_sound(fx, d)
        except Exception as e:
            print(f"[effects] 音を作れません {fx}: {e}", flush=True)
            continue
        with bank._lock:
            bank.sounds[key] = data
        _made[fx] = _sound_src(fx, d)
        n += 1
    return n


# ---- 対象のマス ------------------------------------------------------------------------------
def targets(engine, rule: str | None, src: int | None) -> list[int]:
    """対象のマス（カメラ側の番号）。rule: "opp_last_monster"（相手が最後に出したモンスター）/ "own_last_monster" /
    "opp_monsters" / "own_monsters" / "all_monsters" / "opp_last_st" / "opp_st" / "all_st" / "opp_set"（相手の裏向き）/
    "own_gy" / "opp_gy" / "both_gy" / "own_deck" / "opp_deck" / "both_deck" / "own_empty_monster:4"（空いている自分の
    モンスターゾーン、最大 4）/ "opp_empty_monster:4"。複数は「,」でつなぐ。"""
    g = engine.grid_det
    if not rule or g is None or src is None:
        return []
    R, C = g.model.rows, g.model.cols
    me = owner(engine, src)
    cells = range(R * C)
    toks = getattr(engine, "tokens", {})
    occ = lambda k: (bool(g.occupied[k]) or k in toks) and k != src   # トークンもモンスター
    when = lambda k: engine._card_t.get(k, 0.0)
    out: list[int] = []
    for part in rule.split(","):
        r, _, num = part.strip().partition(":")
        lim = int(num) if num.isdigit() else 99
        side, _, what = r.partition("_")
        if side == "both":
            sides = (1, 2)
        elif side == "all":
            sides, what = (1, 2), what
        else:
            sides = (me,) if side == "own" else (3 - me,)
        last = what.startswith("last_")
        what = what.removeprefix("last_")
        zone = {"monster": "monster", "monsters": "monster", "st": "st", "set": None, "gy": "gy", "deck": "deck",
                "empty": "monster"}.get(what.split("_")[0], what)
        pick = []
        for k in cells:
            if owner(engine, k) not in sides:
                continue
            z = engine.zone_of(k)
            if what == "set":
                if occ(k) and g.names[k] == "_back" and z in ("monster", "st"):
                    pick.append(k)
            elif what.startswith("empty"):
                if z == "monster" and not g.occupied[k] and k not in toks and k != src:
                    pick.append(k)
            elif what in ("gy", "deck"):
                if z == zone:
                    pick.append(k)
            elif z == zone and occ(k):
                pick.append(k)
        if last:
            pick = sorted(pick, key=when, reverse=True)[:1]
            if not pick and what in ("monster", "monsters"):
                pick = []
        elif what.startswith("empty"):
            pick = pick[:lim]
        else:
            pick = sorted(pick, key=when, reverse=True)[:lim]
        out += [k for k in pick if k not in out]
    return out


def owner(engine, cell: int) -> int:
    """そのマスの持ち主（ステージの下半分 = 1、上半分 = 2）。"""
    g = engine.grid_det
    R, C = g.model.rows, g.model.cols
    return 1 if engine.stage_cell(cell) // C >= R / 2 else 2
