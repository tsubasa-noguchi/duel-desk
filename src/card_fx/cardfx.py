"""カード別の追加演出の表（static/cardfx.json）を読み、カード名から演出を引く・対象のマスを決める・音を作る。

表の 1 件: "演出の名前": {
  "names": [カード名（「・」・空白・長音の有無は問わない）], "dur": 秒, "tgt": 対象の決め方（下の TARGETS）,
  "snd": [[開始秒, fxsound の部品, {引数}], ...] か 既にある音の名前（"dragon" など）, "big": 仕上げの迫力 0〜1.5,
  "fx": [[開始秒, cardfx.js の部品, {引数}], ...]（bespoke なら stage.html の専用の演出）}
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

STATIC = Path(__file__).resolve().parent / "static"
TABLE_PATH = STATIC / "cardfx.json"
_lock = threading.Lock()
_table: dict = {}
_index: dict[str, str] = {}
_mtime = 0.0


def norm(name: str | None) -> str:
    return "".join(ch for ch in (name or "") if ch not in "・･ 　-ー－―「」").lower()


def table() -> dict:
    """表（変わっていれば読み直す）。"""
    global _table, _index, _mtime
    try:
        m = TABLE_PATH.stat().st_mtime
    except OSError:
        return _table
    if m != _mtime:
        with _lock:
            try:
                cards = json.loads(TABLE_PATH.read_text())["cards"]
            except Exception as e:
                print(f"[cardfx] 表を読めません: {e}", flush=True)
                return _table
            _table, _mtime = cards, m
            _index = {norm(n): fx for fx, d in cards.items() for n in d.get("names", [])}
    return _table


def special_of(name: str | None) -> str | None:
    table()
    return _index.get(norm(name)) if name else None


def sound_key(fx: str) -> str:
    """演出の音の名前（SoundBank）。表で既にある音を名前で指していればそれ。"""
    snd = table().get(fx, {}).get("snd")
    return snd if isinstance(snd, str) else f"cfx_{fx}"


def render_sounds(bank, only: list[str] | None = None) -> int:
    """表の音（"snd" が部品の並び）を作って bank.sounds に入れる。assets/sounds/cfx_<名前>.* があればそちらを使う。"""
    from .fxsound import render
    n = 0
    for fx, d in list(table().items()):
        if only and fx not in only:
            continue
        snd = d.get("snd")
        key = f"cfx_{fx}"
        if not isinstance(snd, list) or (key in bank.sounds and not only):
            continue
        try:
            data = render(snd, float(d.get("dur", 3.0)), seed=sum(map(ord, fx)) % 1000, big=float(d.get("big", 0.6)))
        except Exception as e:
            print(f"[cardfx] 音を作れません {fx}: {e}", flush=True)
            continue
        with bank._lock:
            bank.sounds[key] = data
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
