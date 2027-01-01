"""カードのデータ（static/carddb.json、scripts/build_carddb.py で作る）を名前で引く。

1 枚 = name・en・kind（monster/spell/trap）・mkind・attr（光闇地水炎風）・race（〇〇族）・level・atk・def・st（魔法・罠の種類）・
summary（効果の要点）・rules（battle.py が使う: equip・field・aura・scale・battle・attacks・pierce・rocket・lock）。
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from .cardfx import norm

PATH = Path(__file__).resolve().parent / "static" / "carddb.json"
_lock = threading.Lock()
_cards: dict = {}
_index: dict[str, str] = {}
_mtime = 0.0


def _load() -> None:
    global _cards, _index, _mtime
    try:
        m = PATH.stat().st_mtime
    except OSError:
        return
    if m == _mtime:
        return
    with _lock:
        try:
            d = json.loads(PATH.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[carddb] 読めません: {e}", flush=True)
            return
        _cards = d.get("cards", {})
        _index = {norm(k): v for k, v in d.get("alias", {}).items()}
        for k in _cards:
            _index.setdefault(norm(k), k)
        _mtime = m


# トークン（カードではないので carddb.json には無い。effect.json の tokens が盤面に出す）
TOKENS = {
    "羊トークン": {"name": "羊トークン", "kind": "monster", "mkind": "token", "attr": "地", "race": "獣族", "level": 1,
                  "atk": 0, "def": 0, "token": True, "summary": "スケープ・ゴートで出る羊のトークン（攻 0・守 0）。"},
    "クリボートークン": {"name": "クリボートークン", "kind": "monster", "mkind": "token", "attr": "闇", "race": "悪魔族",
                       "level": 1, "atk": 300, "def": 200, "token": True,
                       "summary": "増殖で出るクリボーのトークン（攻 300・守 200）。"},
}


def get(name: str | None) -> dict | None:
    """登録名・日本語名・英語名からカードのデータ。分からなければ None。"""
    if not name or name == "_back":
        return None
    if name in TOKENS:
        return TOKENS[name]
    _load()
    key = _index.get(norm(name))
    return _cards.get(key) if key else None


def all_cards() -> dict:
    _load()
    return _cards


def short(name: str | None, n: int = 7) -> str:
    """ボタンに出す短い名前（青眼の白龍 → 青眼の白龍、ブルーアイズ・アルティメット・ドラゴン → ブルーアイズ・アル…）。"""
    d = get(name)
    s = (d or {}).get("name") or name or "?"
    s = s.split("－")[0].strip() or s
    return s if len(s) <= n else s[:n - 1] + "…"
