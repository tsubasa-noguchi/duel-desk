"""カード別の演出の表（src/card_fx/static/cardfx.json）を作る。カードの絵と名前のイメージに合わせて 1 枚ずつ組んである。

  python scripts/build_cardfx.py

1 件 = card(演出の名前, [カード名...], 長さ秒, fx=[(開始秒, 部品, {引数})...], snd=[(開始秒, 音の部品, {引数})...], tgt=対象, big=迫力)
- fx の部品は static/cardfx.js の LAYERS（at: src そのカード / tgt 対象のマス / board 盤面の真ん中 / own・opp 自分・相手の陣地 /
  ownband・oppband 自分・相手側の端）。色は CFX_COL の名前か "r,g,b"
- snd の部品は src/card_fx/fxsound.py の PARTS（gain で音量）
- tgt は src/card_fx/cardfx.py の targets（opp_last_monster など）
モンスターは召喚の演出（光・剣盾）の後、魔法・罠は発動の演出の後に重ねて出る。
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "card_fx" / "static" / "cardfx.json"
CARDS: dict = {}


def card(fx_id, names, dur, fx=(), snd=(), tgt=None, big=0.6, **extra):
    d = {"names": list(names), "dur": dur, "big": big,
         "fx": [[round(t, 3), n, p] for t, n, p in fx],
         "snd": snd if isinstance(snd, str) else [[round(t, 3), n, p] for t, n, p in snd]}   # 文字なら既にある音の名前
    if tgt:
        d["tgt"] = tgt
    d.update(extra)
    CARDS[fx_id] = d


# ===== 専用の演出（stage.html の SPECIAL）=====================================================================
CARDS["magical_girl"] = {"names": ["ブラックマジシャンガール", "ブラック・マジシャン・ガール"], "dur": 3.0, "snd": "magical", "bespoke": True, "fx": [],
                         "also": "magical_girl_glam"}
# ブラック・マジシャン・ガールを豪華に（2026-12-19、専用の「マジカル・ハート」に重ねて出す。engine._special_fx の also）:
# 桃色と金のスポットライトが盤面を走り、ウインクときらっ・星の杖がくるり → 1.5 秒 投げキッスの唇がハートの尾を引いて
# 相手側へ → 相手の陣地でハートが弾ける。仕草と小物だけで可愛く・色っぽく（カードの絵は写さない）
card("magical_girl_glam", [], 3.6, big=0.7, fx=[
    (0.0, "rays", {"d": 3.4, "c": "pink", "r": 3.0}),
    (0.0, "streaks", {"d": 1.2, "at": "board", "c": "pink", "n": 10, "width": 5.0}),
    (0.0, "kiss", {"d": 3.5, "kiss": 1.5}),
    (0.2, "parts", {"d": 3.2, "shape": "twinkle", "c": ["gold", "pink", "white"], "n": 30, "spread": 2.0, "rise": 0.5, "size": 0.05, "stagger": 2.4}),
    (2.4, "parts", {"d": 1.2, "at": "opp", "shape": "heart", "c": ["pink", "magenta", "white"], "n": 24, "spread": 2.2, "rise": 0.6, "size": 0.08, "stagger": 0.1, "spin": 3}),
    (2.4, "rings", {"d": 0.8, "at": "opp", "c": "pink", "n": 2, "gap": 0.12, "r": 1.8}),
], snd=[(0.3, "chime", {"root": 1568, "n": 2, "gain": 0.45}), (0.6, "whoosh", {"dur": 0.5, "lo": 800, "hi": 4000, "gain": 0.35}),
        (1.5, "pop", {"f": 900, "gain": 0.5}), (1.55, "sparkle", {"dur": 0.9, "gain": 0.4}), (2.4, "bells", {"dur": 1.0, "gain": 0.5}), (2.4, "pop", {"f": 700, "gain": 0.4})])
# ブルーアイズ: 暗くなって稲妻 → 白い竜の全身が現れて羽ばたき咆哮 → 口に光を溜めて → 相手側の端まで光線（音は audio.make_dragon_sound）
card("white_dragon", ["ブルーアイズ・ホワイトドラゴン", "青眼の白龍"], 4.4, big=1.2, fx=[
    (0.0, "dim", {"d": 4.4, "a": 0.6}),
    (0.0, "bolts", {"d": 0.8, "c": "sky", "n": 7, "len": 1.4}),
    (0.15, "dragon", {"d": 4.25, "kind": "white", "size": 1.75, "breath": 2.75, "breathDur": 1.3}),
    (0.8, "rings", {"d": 1.3, "c": "ice", "n": 3, "gap": 0.3, "r": 3.0}),
    (0.8, "shake", {"d": 1.2, "px": 10}),
    (2.1, "orb", {"d": 0.85, "c": "blue", "c2": "ice", "fwd": 1.1, "r": 0.22, "grow": 0.7}),
    (2.1, "bolts", {"d": 0.8, "c": "sky", "n": 5, "len": 0.8, "r0": 0.3}),
    (2.9, "beam", {"d": 1.45, "c": "blue", "c2": "ice", "w": 0.5, "from": 1.1}),
    (2.9, "flash", {"d": 0.4, "c": "210,235,255", "a": 0.4}),
    (2.9, "shake", {"d": 0.8, "px": 14}),
    (3.05, "boom", {"d": 1.2, "at": "oppband", "c": "blue", "c2": "white", "r": 1.3}),
], snd="dragon")

# ===== 竜・大物（ブルーアイズと同じくらいの迫力）==============================================================
card("red_eyes", ["レッドアイズブラックドラゴン", "Red-Eyes Black Dragon", "真紅眼の黒竜"], 4.6, big=1.2, fx=[
    (0.0, "dim", {"d": 4.6, "a": 0.6, "c": "20,0,8"}),
    (0.0, "eyes", {"d": 1.6, "c": "red", "size": 0.2, "gap": 0.32, "fwd": 0.15}),
    (0.0, "parts", {"d": 4.4, "shape": "ember", "c": ["red", "fire", "orange"], "n": 40, "from": "area", "area": 3.2, "rise": 1.6, "life": 2.2, "stagger": 2.2, "size": 0.07}),
    (0.3, "dragon", {"d": 4.3, "kind": "black", "size": 1.7, "breath": 2.85, "breathDur": 0.6}),
    (0.7, "shake", {"d": 1.3, "px": 10}),
    (0.75, "rings", {"d": 1.4, "c": "red", "n": 3, "gap": 0.35, "r": 3.0}),
    (2.0, "orb", {"d": 0.9, "c": "red", "c2": "fire", "fwd": 1.05, "r": 0.28}),
    (2.85, "shot", {"d": 0.55, "fly": 0.55, "to": "opp", "start": 0.45, "c": "red", "c2": "orange", "size": 0.38, "arc": 0.1}),
    (3.35, "flash", {"d": 0.35, "c": "255,90,40", "a": 0.55}),
    (3.35, "shake", {"d": 0.4, "px": 16}),
    (3.35, "boom", {"d": 1.2, "at": "opp", "c": "red", "c2": "orange", "r": 1.6}),
    (3.4, "flames", {"d": 1.2, "at": "opp", "c": "darkred", "c2": "orange", "h": 0.8, "wmul": 2.4, "hmul": 1.2}),
], snd=[
    (0.0, "rumble", {"dur": 1.2, "gain": 0.7}), (0.0, "fire", {"dur": 1.0, "gain": 0.4}),
    (0.5, "whoosh", {"dur": 0.5, "lo": 150, "hi": 900, "gain": 0.6}), (0.85, "whoosh", {"dur": 0.5, "lo": 150, "hi": 900, "gain": 0.5}),
    (0.7, "roar", {"dur": 1.4, "pitch": 70, "rasp": 0.9, "seed": 5, "gain": 1.0}),
    (2.0, "charge", {"dur": 0.85, "f0": 120, "f1": 700, "gain": 0.6}), (2.0, "fire", {"dur": 0.9, "gain": 0.5}),
    (2.85, "fireball", {"dur": 0.55, "gain": 0.8}),
    (3.35, "boom", {"dur": 1.3, "f_hi": 110, "gain": 1.2}), (3.4, "fire", {"dur": 1.2, "gain": 0.6}),
])

card("dark_magician", ["ブラックマジシャン", "ブラック・マジシャン"], 4.4, big=1.0, fx=[
    (0.0, "dim", {"d": 4.4, "a": 0.55, "c": "12,0,28"}),
    (0.0, "circle", {"d": 4.2, "c": "violet", "r": 1.05, "n": 5, "spin": 0.5}),
    (0.25, "circle", {"d": 3.9, "c": "purple", "r": 0.65, "n": 6, "spin": -0.9}),
    (0.3, "parts", {"d": 3.8, "shape": "twinkle", "c": ["violet", "purple", "white"], "n": 30, "from": "edge", "rise": 1.2, "life": 1.6, "stagger": 2.0, "size": 0.06}),
    (0.6, "aura", {"d": 3.6, "c": "purple", "r": 1.3, "a": 0.55}),
    (0.8, "mist", {"d": 3.4, "c": "dark", "area": 2.4, "a": 0.6}),
    (1.2, "slash", {"d": 0.6, "c": "violet", "n": 1, "ang": -0.9, "len": 1.8, "w": 0.1}),
    (1.6, "orb", {"d": 1.2, "c": "purple", "c2": "violet", "fwd": 0.95, "r": 0.34}),
    (1.7, "bolts", {"d": 1.1, "c": "violet", "n": 7, "r0": 0.7}),
    (2.8, "spiral", {"d": 0.6, "at": "opp", "c": "violet", "c2": "green", "r": 1.0, "spin": 8}),
    (2.8, "beam", {"d": 1.2, "c": "purple", "c2": "violet", "w": 0.5}),
    (2.8, "flash", {"d": 0.3, "c": "200,140,255", "a": 0.45}),
    (2.8, "shake", {"d": 0.4, "px": 12}),
    (3.0, "rings", {"d": 1.2, "at": "opp", "c": "violet", "n": 3, "gap": 0.2, "r": 2.2}),
    (3.0, "parts", {"d": 1.4, "at": "opp", "shape": "star", "c": ["violet", "white"], "n": 24, "spread": 1.6, "rise": 0.6, "size": 0.07, "life": 1.2, "stagger": 0.1}),
], snd=[
    (0.0, "darkpad", {"dur": 3.0, "root": 49, "gain": 0.6}), (0.0, "choir", {"dur": 2.6, "root": 196, "minor": True, "gain": 0.5}),
    (0.3, "sparkle", {"dur": 1.6, "n": 18, "gain": 0.35}),
    (1.2, "whoosh", {"dur": 0.4, "lo": 800, "hi": 5000, "gain": 0.6}),
    (1.6, "charge", {"dur": 1.2, "f0": 200, "f1": 1600, "gain": 0.7}), (1.7, "crackle", {"dur": 1.0, "dens": 40, "gain": 0.4}),
    (2.8, "zap", {"dur": 0.6, "f0": 2600, "f1": 180, "gain": 0.8}), (2.8, "beam", {"dur": 1.4, "base": 196, "gain": 0.8}),
    (2.85, "boom", {"dur": 1.4, "f_hi": 150, "crack": 0.5, "gain": 0.9}),
])

card("ultimate_dragon", ["ブルーアイズ・アルティメット・ドラゴン", "青眼の究極竜"], 6.2, big=1.5, fx=[
    (0.0, "dim", {"d": 6.2, "a": 0.7, "c": "2,6,22"}),
    (0.0, "bolts", {"d": 1.0, "c": "sky", "n": 14, "len": 1.6}),
    (0.0, "rings", {"d": 0.8, "c": "ice", "n": 2, "gap": 0.3, "r": 3.5, "w": 0.03}),
    (0.4, "dragon", {"d": 5.8, "kind": "ultimate", "size": 1.9, "breath": 4.1, "breathDur": 1.9}),
    (0.5, "aura", {"d": 5.6, "c": "blue", "r": 1.1, "a": 0.35, "pulse": 5}),
    (1.0, "shake", {"d": 2.2, "px": 14}),
    (1.0, "rings", {"d": 2.2, "c": "ice", "n": 5, "gap": 0.4, "r": 4.0}),
    (1.0, "parts", {"d": 4.8, "shape": "twinkle", "c": ["ice", "white", "sky"], "n": 50, "from": "area", "area": 3.6, "rise": 1.2, "life": 2.0, "stagger": 3.0, "size": 0.06}),
    (3.0, "orb", {"d": 1.1, "c": "blue", "c2": "ice", "fwd": 0.95, "side": -0.8, "r": 0.2}),
    (3.0, "orb", {"d": 1.1, "c": "blue", "c2": "ice", "fwd": 1.3, "side": 0.0, "r": 0.24}),
    (3.0, "orb", {"d": 1.1, "c": "blue", "c2": "ice", "fwd": 0.95, "side": 0.8, "r": 0.2}),
    (3.1, "bolts", {"d": 1.0, "c": "sky", "n": 10, "r0": 0.8, "len": 1.4}),
    (4.1, "flash", {"d": 0.4, "c": "235,248,255", "a": 0.6}),
    (4.1, "shake", {"d": 0.9, "px": 22}),
    (4.1, "beam", {"d": 1.9, "c": "blue", "c2": "ice", "w": 0.38, "ox": -0.8, "ang": 0.12, "from": 0.95}),
    (4.1, "beam", {"d": 1.9, "c": "blue", "c2": "ice", "w": 0.5, "ox": 0.0, "ang": 0.0, "from": 1.3}),
    (4.1, "beam", {"d": 1.9, "c": "blue", "c2": "ice", "w": 0.38, "ox": 0.8, "ang": -0.12, "from": 0.95}),
    (4.3, "boom", {"d": 1.6, "at": "opp", "c": "blue", "c2": "white", "r": 2.2}),
    (4.3, "rings", {"d": 1.6, "at": "opp", "c": "white", "n": 4, "gap": 0.2, "r": 3.5}),
], snd=[
    (0.0, "thunder", {"dur": 1.4, "gain": 0.8}), (0.0, "rumble", {"dur": 2.0, "gain": 0.8}),
    (0.4, "whoosh", {"dur": 0.6, "lo": 120, "hi": 800, "gain": 0.8}), (0.75, "whoosh", {"dur": 0.6, "lo": 120, "hi": 800, "gain": 0.7}),
    (1.0, "roar", {"dur": 1.6, "pitch": 80, "rasp": 0.5, "seed": 11, "gain": 0.9}),
    (1.25, "roar", {"dur": 1.5, "pitch": 105, "rasp": 0.6, "seed": 12, "gain": 0.7}),
    (1.5, "roar", {"dur": 1.4, "pitch": 62, "rasp": 0.7, "seed": 13, "gain": 0.8}),
    (3.0, "charge", {"dur": 1.1, "f0": 150, "f1": 2000, "gain": 0.8}), (3.1, "crackle", {"dur": 1.0, "dens": 70, "gain": 0.5}),
    (4.1, "boom", {"dur": 2.0, "f_hi": 160, "f_lo": 22, "crack": 0.9, "gain": 1.5}),
    (4.1, "beam", {"dur": 2.0, "base": 165, "gain": 1.0}), (4.2, "beam", {"dur": 1.8, "base": 247, "gain": 0.6}),
    (4.3, "rumble", {"dur": 1.8, "gain": 0.8}),
])

# ===== モンスター ============================================================================================
card("kuriboh", ["クリボー"], 2.6, fx=[
    (0.0, "parts", {"d": 2.5, "shape": "fluff", "c": ["150,100,60", "190,140,90", "120,80,50"], "n": 10, "spread": 1.4, "rise": 0.2, "size": 0.16, "life": 2.0, "stagger": 0.5, "wob": 9, "wobA": 0.08, "blend": "source-over"}),
    (0.0, "parts", {"d": 2.4, "shape": "heart", "c": ["pink", "255,200,220"], "n": 12, "rise": 0.9, "size": 0.06, "stagger": 1.2}),
    (0.1, "rings", {"d": 0.8, "c": "255,220,180", "n": 2, "gap": 0.25, "r": 1.2, "w": 0.03}),
    (0.2, "parts", {"d": 2.2, "shape": "twinkle", "c": ["white", "yellow"], "n": 16, "from": "edge", "rise": 0.6, "size": 0.05, "stagger": 1.2}),
], snd=[(0.0, "pop", {"f": 700}), (0.2, "chirp", {"f": 1600}), (0.45, "pop", {"f": 900}), (0.6, "chirp", {"f": 2000}), (0.9, "boing", {"f": 360, "gain": 0.6}), (0.2, "sparkle", {"dur": 1.4, "n": 14, "gain": 0.4})])

card("hayabusa", ["はやぶさの騎士", "隼の騎士"], 2.4, tgt="opp_last_monster", fx=[
    (0.0, "streaks", {"d": 0.9, "c": "sky", "n": 20}),
    (0.0, "parts", {"d": 1.6, "shape": "feather", "c": ["white", "sky"], "n": 14, "rise": 0.7, "size": 0.09, "stagger": 0.6}),
    (0.5, "slash", {"d": 0.9, "at": "tgt", "c": "sky", "n": 2, "gap": 0.15, "len": 1.6}),
    (0.85, "slash", {"d": 0.9, "at": "tgt", "c": "white", "n": 2, "gap": 0.12, "ang": 0.2, "len": 1.3}),
    (0.6, "frame", {"d": 1.2, "at": "tgt", "c": "sky", "hz": 18}),
], snd=[(0.0, "whoosh", {"dur": 0.5, "lo": 800, "hi": 6000}), (0.5, "slash", {"pitch": 3400}), (0.65, "slash", {"pitch": 3000}), (0.85, "slash", {"pitch": 3600}), (0.97, "slash", {"pitch": 2800})])

card("mimic_illusion", ["ものマネ幻想士"], 2.6, fx=[
    (0.0, "icon", {"d": 2.4, "name": "mask", "c": "silver", "h": "violet", "size": 0.5, "motion": "wobble"}),
    (0.1, "mist", {"d": 2.4, "c": "violet", "area": 2.2, "a": 0.5}),
    (0.3, "icon", {"d": 1.8, "name": "mask", "c": "violet", "size": 0.35, "dx": -1.1, "motion": "float"}),
    (0.45, "icon", {"d": 1.8, "name": "mask", "c": "violet", "size": 0.35, "dx": 1.1, "motion": "float"}),
    (0.5, "parts", {"d": 2.0, "shape": "twinkle", "c": ["violet", "white"], "n": 18, "from": "area", "area": 2.4, "rise": 0.5, "size": 0.05, "stagger": 1.0}),
], snd=[(0.0, "zap", {"f0": 600, "f1": 1600, "dur": 0.5}), (0.3, "bells", {"dur": 0.9, "root": 1400, "gain": 0.5}), (0.2, "sparkle", {"dur": 1.6, "gain": 0.5}), (0.0, "ghost", {"dur": 1.8, "gain": 0.4})])

card("axe_raider", ["アックスレイダー"], 2.4, fx=[
    (0.0, "icon", {"d": 0.9, "name": "axe", "c": "silver", "h": "orange", "size": 0.6, "fwd": 0.3, "motion": "spin", "spin": -9}),
    (0.55, "slash", {"d": 0.7, "c": "orange", "n": 1, "ang": 1.2, "len": 2.0, "w": 0.18}),
    (0.75, "crack", {"d": 1.5, "c2": "orange", "len": 1.8, "ang": 1.4}),
    (0.75, "shake", {"d": 0.4, "px": 8}),
    (0.75, "parts", {"d": 1.4, "shape": "rock", "c": ["brown", "sand"], "n": 16, "rise": 0.2, "spread": 1.4, "size": 0.07, "stagger": 0.1}),
], snd=[(0.0, "whoosh", {"dur": 0.6, "lo": 200, "hi": 1500}), (0.6, "slash", {"pitch": 1800}), (0.75, "stomp", {}), (0.8, "rocks", {"dur": 0.8, "n": 10, "gain": 0.6})])

card("armor_lizard", ["アーマーリザード"], 2.4, fx=[
    (0.0, "aura", {"d": 2.2, "c": "teal", "r": 1.0}),
    (0.0, "parts", {"d": 2.2, "shape": "hex", "c": ["teal", "silver"], "n": 22, "from": "edge", "rise": 0.4, "size": 0.07, "stagger": 0.8}),
    (0.3, "icon", {"d": 1.8, "name": "shield", "c": "teal", "size": 0.55, "motion": "pop"}),
    (0.6, "rings", {"d": 1.0, "c": "silver", "n": 2, "r": 1.4}),
], snd=[(0.0, "rumble", {"dur": 0.8, "gain": 0.5}), (0.3, "clang", {"pitch": 520}), (0.35, "shield", {"gain": 0.7}), (0.5, "slime", {"dur": 0.6, "gain": 0.3})])

card("kaiser_seahorse", ["カイザー・シーホース", "カイザーシーホース"], 2.8, fx=[
    (0.0, "waves", {"d": 2.6, "c": "cyan", "c2": "ice", "w": 3.4}),
    (0.0, "parts", {"d": 2.6, "shape": "bubble", "c": ["ice", "cyan"], "n": 26, "from": "area", "area": 2.6, "rise": 1.1, "size": 0.05, "stagger": 1.4}),
    (0.6, "icon", {"d": 1.6, "name": "sword", "c": "gold", "h": "cyan", "size": 0.55, "fwd": 0.4, "motion": "float"}),
    (0.9, "rings", {"d": 1.2, "c": "cyan", "n": 3, "r": 1.8}),
], snd=[(0.0, "water", {"dur": 2.2}), (0.6, "fanfare", {"root": 440, "gain": 0.6}), (0.8, "chime", {"root": 1046, "gain": 0.4})])

card("chaos_bot", ["カオスボット"], 2.4, fx=[
    (0.0, "gears", {"d": 2.3, "c": "silver"}),
    (0.2, "bolts", {"d": 1.6, "c": "cyan", "n": 7}),
    (0.4, "parts", {"d": 1.8, "shape": "bolt", "c": ["cyan", "yellow"], "n": 14, "spread": 1.3, "rise": 0.4, "size": 0.07, "stagger": 0.8}),
], snd=[(0.0, "machine", {"dur": 2.0}), (0.2, "crackle", {"dur": 1.4, "dens": 50, "gain": 0.6}), (0.5, "laser", {"gain": 0.5})])

card("karate_man", ["カラテマン"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "flames", {"d": 2.4, "c": "red", "c2": "orange", "h": 0.45}),
    (0.0, "aura", {"d": 2.4, "c": "red", "r": 1.1}),
    (0.6, "rings", {"d": 0.5, "at": "tgt", "c": "orange", "n": 1, "r": 1.2, "w": 0.08}),
    (0.9, "rings", {"d": 0.5, "at": "tgt", "c": "orange", "n": 1, "r": 1.4, "w": 0.08}),
    (1.2, "rings", {"d": 0.6, "at": "tgt", "c": "red", "n": 1, "r": 1.8, "w": 0.12}),
    (1.2, "parts", {"d": 1.0, "at": "tgt", "shape": "star", "c": ["yellow", "orange"], "n": 12, "spread": 1.2, "rise": 0.2, "size": 0.07, "stagger": 0.05}),
    (1.2, "shake", {"d": 0.3, "px": 8}),
], snd=[(0.0, "fire", {"dur": 1.0, "gain": 0.5}), (0.6, "punch", {}), (0.9, "punch", {}), (1.2, "punch", {}), (1.2, "boom", {"dur": 0.6, "f_hi": 160, "gain": 0.6})])

card("gadget_soldier", ["ガジェット・ソルジャー", "ガジェットソルジャー"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "gears", {"d": 2.4, "c": "red", "spread": 1.2}),
    (0.4, "target", {"d": 1.0, "at": "tgt", "c": "red"}),
    (0.9, "shot", {"d": 0.35, "fly": 0.35, "c": "yellow", "c2": "orange", "size": 0.12}),
    (1.05, "shot", {"d": 0.35, "fly": 0.35, "c": "yellow", "c2": "orange", "size": 0.12, "arc": 0.1}),
    (1.2, "shot", {"d": 0.35, "fly": 0.35, "c": "yellow", "c2": "orange", "size": 0.12, "arc": -0.1}),
    (1.3, "boom", {"d": 0.9, "at": "tgt", "c": "orange", "r": 0.9}),
], snd=[(0.0, "machine", {"dur": 1.2, "f": 70}), (0.4, "laser", {"f0": 900, "f1": 1300, "dur": 0.4, "gain": 0.4}), (0.9, "laser", {}), (1.05, "laser", {}), (1.2, "laser", {}), (1.3, "boom", {"dur": 0.9, "gain": 0.7})])

card("garoozis", ["ガルーザス"], 2.4, tgt="opp_last_monster", fx=[
    (0.0, "aura", {"d": 2.2, "c": "orange", "r": 1.1}),
    (0.0, "flames", {"d": 1.6, "c": "fire", "c2": "yellow", "h": 0.4}),
    (0.6, "slash", {"d": 0.7, "at": "tgt", "c": "orange", "n": 1, "ang": 1.1, "len": 1.8, "w": 0.18}),
    (0.7, "parts", {"d": 1.2, "at": "tgt", "shape": "ember", "c": ["fire", "yellow"], "n": 18, "spread": 1.2, "rise": 0.5, "size": 0.06, "stagger": 0.1}),
], snd=[(0.0, "roar", {"dur": 0.9, "pitch": 120, "rasp": 0.6, "gain": 0.8}), (0.6, "whoosh", {"dur": 0.3, "lo": 300, "hi": 2000}), (0.7, "slash", {"pitch": 1600}), (0.75, "fire", {"dur": 0.8, "gain": 0.5})])

card("gargoyle", ["ガーゴイル・パワード", "ガーゴイルパワード"], 3.0, fx=[
    # 2026-12-19: 翼のないモンスターなので翼をやめた。石像が目を覚まして力がみなぎる: 地面にオレンジに光る割れ目が走る →
    # 目が光る → 石の殻が弾けて岩が飛び散り、灰色の衝撃波と、オレンジと灰の力のオーラ
    (0.0, "dim", {"d": 3.0, "a": 0.45, "c": "12,10,8"}),
    (0.0, "crack", {"d": 2.6, "len": 2.2, "ang": 0.4, "c2": "orange", "seed": 17}),
    (0.15, "crack", {"d": 2.45, "len": 1.8, "ang": -0.9, "c2": "orange", "seed": 29}),
    (0.3, "crack", {"d": 2.3, "len": 1.5, "ang": 1.6, "c2": "fire", "seed": 41}),
    (0.5, "eyes", {"d": 2.2, "c": "orange", "size": 0.1, "gap": 0.18, "fwd": 0.1}),
    (1.0, "shake", {"d": 0.4, "px": 12}),
    (1.0, "rings", {"d": 1.0, "c": "gray", "n": 2, "gap": 0.15, "r": 2.0}),
    (1.0, "parts", {"d": 1.6, "shape": "rock", "c": ["gray", "silver", "brown"], "n": 22, "spread": 1.8, "rise": 0.3, "size": 0.06, "stagger": 0.1, "spin": 5}),
    (1.0, "aura", {"d": 1.9, "c": "orange", "r": 1.0}),
], snd=[(0.0, "rumble", {"dur": 1.2, "gain": 0.6}), (0.0, "rocks", {"dur": 0.9, "n": 5, "gain": 0.4}), (0.5, "roar", {"dur": 0.6, "pitch": 110, "rasp": 0.9, "gain": 0.4}),
        (1.0, "boom", {"dur": 0.8, "f_hi": 130, "gain": 0.8}), (1.0, "rocks", {"dur": 1.2, "n": 12, "gain": 0.6}), (1.1, "roar", {"dur": 1.0, "pitch": 140, "rasp": 0.8, "gain": 0.6})])

card("critter", ["クリッター"], 2.6, tgt="own_deck", fx=[
    (0.0, "dim", {"d": 2.6, "a": 0.35}),
    (0.0, "eyes", {"d": 2.4, "c": "yellow", "size": 0.08, "gap": 0.22, "fwd": 0.0}),
    (0.15, "eyes", {"d": 2.2, "c": "yellow", "size": 0.08, "gap": 0.001, "fwd": 0.2}),
    (0.6, "swap", {"d": 1.6, "c": "yellow", "c2": "gold", "shape": "card"}),
    (0.5, "frame", {"d": 1.6, "at": "tgt", "c": "yellow"}),
], snd=[(0.0, "ghost", {"dur": 1.6, "gain": 0.5}), (0.2, "chirp", {"f": 900}), (0.6, "whoosh", {"dur": 0.5}), (1.0, "chime", {"root": 660, "n": 3, "gain": 0.5})])

# 墓地へ送られた時に効果が出るモンスターの、召喚した時の演出（名前はつけない: engine が <id>_summon を使う。2026-12-19）
card("critter_summon", [], 2.4, fx=[
    # 暗がりに黄色い目が 3 つ、ぱちぱちと瞬いて、毛玉の小さな影がちょこまか走り回る
    (0.0, "dim", {"d": 2.4, "a": 0.4}),
    (0.0, "eyes", {"d": 2.2, "c": "yellow", "size": 0.09, "gap": 0.24, "fwd": 0.0}),
    (0.25, "eyes", {"d": 2.0, "c": "yellow", "size": 0.09, "gap": 0.001, "fwd": 0.22}),
    (0.5, "parts", {"d": 1.6, "shape": "spark", "c": ["yellow", "brown"], "n": 16, "spread": 1.2, "rise": 0.2, "size": 0.04, "stagger": 0.8}),
    (0.4, "rings", {"d": 0.8, "c": "yellow", "n": 2, "gap": 0.15, "r": 1.2}),
], snd=[(0.0, "chirp", {"f": 1100}), (0.25, "chirp", {"f": 900}), (0.5, "squeak", {"gain": 0.5}), (0.8, "chirp", {"f": 1300}), (1.0, "boing", {"gain": 0.4})])

card("witch_black_forest_summon", [], 2.6, fx=[
    # 黒い森の霧の中から魔女: 暗い緑の霧と木の枝のような影が伸び、紫と緑の光がきらめいて、笑い声
    (0.0, "dim", {"d": 2.6, "a": 0.45, "c": "5,15,10"}),
    (0.0, "mist", {"d": 2.4, "c": "40,80,50", "area": 1.6, "a": 0.6, "rise": 0.2}),
    (0.1, "tendrils", {"d": 2.0, "c": "20,40,20", "c2": "violet", "n": 6, "len": 1.1}),
    (0.4, "parts", {"d": 2.0, "shape": "twinkle", "c": ["violet", "green"], "n": 22, "rise": 1.0, "size": 0.05, "stagger": 1.0}),
    (0.5, "aura", {"d": 1.8, "c": "violet", "r": 0.9}),
], snd=[(0.0, "darkpad", {"dur": 2.2, "root": 65, "gain": 0.5}), (0.0, "wind", {"dur": 1.6, "gain": 0.4}), (0.4, "laugh", {"dur": 1.0, "f": 380, "gain": 0.55}), (0.6, "sparkle", {"dur": 1.2, "gain": 0.4})])

card("command_knight", ["コマンド・ナイト", "コマンドナイト"], 2.8, tgt="own_monsters", fx=[
    (0.0, "icon", {"d": 2.6, "name": "sword", "c": "silver", "h": "gold", "size": 0.65, "fwd": 0.1, "motion": "pop"}),
    (0.15, "icon", {"d": 2.45, "name": "shield", "c": "red", "h": "gold", "size": 0.4, "motion": "pop"}),
    (0.4, "rays", {"d": 2.2, "c": "gold", "r": 1.8}),
    (0.8, "arrows", {"d": 1.8, "at": "tgt", "c": "gold"}),
    (0.8, "frame", {"d": 1.6, "at": "tgt", "c": "gold"}),
], snd=[(0.0, "fanfare", {"root": 392}), (0.3, "clang", {"pitch": 1200, "gain": 0.5}), (0.8, "chime", {"root": 784, "gain": 0.6})])

card("goblin_assault", ["ゴブリン突撃部隊"], 2.8, fx=[
    (0.0, "streaks", {"d": 1.8, "c": "sand", "n": 24, "width": 2.4}),
    (0.0, "mist", {"d": 2.6, "c": "sand", "area": 2.6, "a": 0.5, "rise": -0.4}),
    (0.1, "parts", {"d": 2.4, "shape": "rock", "c": ["brown", "sand"], "n": 22, "from": "area", "area": 2.4, "rise": 1.4, "size": 0.05, "stagger": 1.2}),
    (0.3, "shake", {"d": 1.6, "px": 6}),
], snd=[(0.0, "drums", {"dur": 2.0, "bpm": 420}), (0.0, "rumble", {"dur": 2.0, "gain": 0.6}), (0.5, "laugh", {"dur": 0.8, "f": 330, "gain": 0.4})])

card("cyber_pod", ["サイバーポッド"], 3.2, tgt="all_monsters", big=0.9, fx=[
    (0.0, "gears", {"d": 1.4, "c": "cyan"}),
    (0.0, "rays", {"d": 1.4, "c": "cyan", "r": 2.6, "n": 8, "spin": 2.5}),
    (0.6, "target", {"d": 1.0, "at": "tgt", "c": "red"}),
    (1.5, "boom", {"d": 1.4, "at": "tgt", "c": "orange", "r": 1.0}),
    (1.5, "flash", {"d": 0.3, "a": 0.4}),
    (1.5, "shake", {"d": 0.5, "px": 12}),
], snd=[(0.0, "machine", {"dur": 1.4, "f": 80}), (0.6, "laser", {"f0": 600, "f1": 1600, "gain": 0.5}), (1.0, "laser", {"f0": 600, "f1": 1600, "gain": 0.5}), (1.5, "boom", {"dur": 1.5, "gain": 1.2})])

card("thousand_dragon", ["サウザンドドラゴン", "サウザンド・ドラゴン"], 3.2, big=0.9, fx=[
    (0.0, "icon", {"d": 2.0, "name": "clock", "c": "gold", "size": 0.8, "motion": "pop"}),
    (0.0, "vortex", {"d": 2.0, "c": "gold", "c2": "sand", "core": False, "dir": -1, "r": 1.6}),
    (0.4, "parts", {"d": 2.6, "shape": "smoke", "c": ["sand", "gray"], "n": 16, "from": "edge", "rise": 0.8, "size": 0.2, "stagger": 1.2, "grow": 1.5}),
    (1.2, "wings", {"d": 2.0, "c": "orange", "c2": "gold", "bone": "gold", "span": 1.4}),
    (1.6, "rings", {"d": 1.4, "c": "gold", "n": 3, "r": 2.5}),
], snd=[(0.0, "clock", {"dur": 1.8}), (1.2, "roar", {"dur": 1.2, "pitch": 70, "rasp": 1.0, "gain": 0.8}), (1.6, "boom", {"dur": 1.2, "f_hi": 90, "crack": 0.3, "gain": 0.6})])

card("silver_fang", ["シルバーフォング", "シルバー・フォング"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "dim", {"d": 2.8, "a": 0.35}),
    (0.0, "icon", {"d": 2.0, "name": "moon", "c": "ice", "size": 0.35, "fwd": 1.1, "motion": "float"}),
    (0.0, "aura", {"d": 2.6, "c": "silver", "r": 1.0, "a": 0.3}),
    (1.2, "claw", {"d": 1.2, "at": "tgt", "c": "ice"}),
    (1.2, "frame", {"d": 1.0, "at": "tgt", "c": "ice", "hz": 20}),
], snd=[(0.0, "howl", {"dur": 1.6}), (1.2, "slash", {"pitch": 2600}), (1.25, "slash", {"pitch": 2400})])

card("tiger_axe", ["タイガーアックス", "タイガー・アックス"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "aura", {"d": 2.4, "c": "orange", "r": 1.1}),
    (0.0, "streaks", {"d": 0.8, "c": "orange", "n": 14}),
    (0.6, "claw", {"d": 1.0, "at": "tgt", "c": "orange", "ang": -0.4}),
    (0.9, "slash", {"d": 0.8, "at": "tgt", "c": "silver", "n": 1, "ang": 0.9, "len": 1.8, "w": 0.16}),
], snd=[(0.0, "roar", {"dur": 0.9, "pitch": 150, "rasp": 0.7, "gain": 0.8}), (0.6, "slash", {"pitch": 2200}), (0.9, "slash", {"pitch": 1500})])

# デビル・フランケンを召喚した時（効果は帯の「効果発動」で別に出す。名前なし: engine.summon_special が <id>_summon を使う）:
# 実験室の雷: 暗くなって緑の稲妻がカードに落ち、電気の輪と火花、ボルトのような目が光って起き上がる
# サイコ・ショッカーがいる間に罠を表にした（2026-12-19）: 罠は使えない。出すのはショッカーのマス（src）から対象＝罠のマス（tgt）へ。
# ショッカーの目が光り、紫の電撃が罠へ飛んで、鎖が巻き付き、赤い × で斬られて「無効」。名前なし（engine._trap_negated が出す）
card("trap_negated", [], 2.8, tgt=None, big=0.6, fx=[
    (0.0, "eyes", {"d": 1.4, "c": "red", "size": 0.1, "gap": 0.22, "fwd": 0.0}),
    (0.0, "aura", {"d": 1.6, "c": "violet", "r": 0.8}),
    (0.2, "shot", {"d": 0.45, "fly": 0.45, "c": "violet", "c2": "white", "size": 0.18, "shape": "orb", "arc": 0.0}),
    (0.6, "bolts", {"d": 0.8, "at": "tgt", "c": "violet", "n": 5, "len": 0.7}),
    (0.6, "chains", {"d": 2.1, "at": "tgt", "c": "violet", "n": 2}),
    (0.95, "slash", {"d": 0.6, "at": "tgt", "n": 1, "ang": 0.8, "len": 1.2, "w": 0.14, "c": "crimson"}),
    (1.08, "slash", {"d": 0.6, "at": "tgt", "n": 1, "ang": -0.8, "len": 1.2, "w": 0.14, "c": "crimson"}),
    (1.1, "label", {"d": 1.6, "at": "tgt", "text": "無効", "size": 0.36, "c": "255,90,90", "fwd": 0.0, "here": True}),
    (1.1, "parts", {"d": 1.0, "at": "tgt", "shape": "spark", "c": ["violet", "white"], "n": 18, "spread": 1.0, "rise": 0.1, "size": 0.04, "stagger": 0.2}),
], snd=[(0.15, "zap", {"dur": 0.5, "gain": 0.6}), (0.6, "chains", {"dur": 0.8, "gain": 0.6}), (0.95, "slash", {"gain": 0.8}),
        (1.08, "slash", {"gain": 0.8}), (1.1, "clang", {"gain": 0.6}), (1.2, "darkpad", {"dur": 1.4, "root": 49, "gain": 0.4})])

card("devil_franken_summon", [], 2.8, big=0.7, fx=[
    (0.0, "dim", {"d": 2.8, "a": 0.45, "c": "0,15,5"}),
    (0.1, "bolts", {"d": 0.6, "c": "lime", "n": 5, "len": 1.4}),
    (0.55, "bolts", {"d": 0.6, "c": "lime", "n": 6, "len": 1.2}),
    (0.15, "flash", {"d": 0.25, "c": "lime", "a": 0.5}),
    (0.6, "rings", {"d": 1.0, "c": "lime", "n": 3, "gap": 0.12, "r": 1.5}),
    (0.6, "parts", {"d": 1.6, "shape": "spark", "c": ["lime", "white"], "n": 26, "spread": 1.6, "rise": 0.3, "size": 0.05, "stagger": 0.5}),
    (0.9, "eyes", {"d": 1.8, "c": "lime", "size": 0.11, "gap": 0.26, "fwd": 0.0}),
    (0.6, "shake", {"d": 0.4, "px": 10}),
], snd=[(0.1, "zap", {"dur": 0.5, "gain": 0.6}), (0.55, "thunder", {"dur": 1.2, "gain": 0.6}), (1.0, "roar", {"dur": 0.9, "pitch": 70, "rasp": 1.2, "seed": 33, "gain": 0.5})])

card("devil_franken", ["デビルフランケン", "デビル・フランケン"], 5.2, big=1.1, fx=[
    # 2026-12-19: 融合モンスターを出す効果なので融合を主役に。帯の「効果発動」で出す（召喚では出さない）。
    # 緑の電撃と、持ち主の帯から赤い雫（5000 払う）→ 0.6 秒 持ち主の融合デッキのマスが紫に光って渦、カードが 1 枚飛び出して
    # 自分の陣地へ → 1.3 秒 大きな融合の渦（橙と青の光が吸い込まれて紫に混ざる）→ 3.0 秒 白く弾けて紫の光の柱・衝撃波・揺れ
    (0.0, "dim", {"d": 5.2, "a": 0.6, "c": "14,4,24"}),
    (0.0, "bolts", {"d": 1.4, "c": "lime", "n": 10, "len": 1.4}),
    (0.0, "aura", {"d": 1.6, "c": "lime", "r": 1.0, "pulse": 20}),
    (0.1, "parts", {"d": 1.4, "at": "ownband", "shape": "drop", "c": "red", "n": 14, "from": "area", "area": 2.0, "rise": 0.8, "size": 0.06, "stagger": 0.6}),
    (0.6, "zone", {"d": 2.6, "at": "ownext", "c": "purple", "c2": "violet", "hz": 8}),
    (0.6, "vortex", {"d": 2.4, "at": "ownext", "c": "purple", "c2": "violet", "r": 0.8, "spin": 6}),
    (1.0, "cards", {"d": 0.7, "from": "ownext", "to": "own", "n": 1, "c": "violet"}),
    (1.3, "vortex", {"d": 2.1, "at": "own", "c": "purple", "c2": "violet", "r": 2.2, "spin": 4, "arms": 6}),
    (1.3, "fuse", {"d": 2.8, "at": "own", "r": 1.8, "n": 3, "burst": 1.7}),
    (3.0, "flash", {"d": 0.4, "c": "240,220,255", "a": 0.6}),
    (3.0, "shake", {"d": 0.9, "px": 18}),
    (3.0, "rings", {"d": 1.3, "at": "own", "c": "violet", "n": 3, "gap": 0.15, "r": 3.0}),
    (3.0, "pillar", {"d": 1.8, "at": "own", "c": "violet", "w": 0.9}),
    (3.0, "rays", {"d": 2.0, "at": "own", "c": "violet", "r": 2.6}),
    (3.1, "parts", {"d": 1.8, "at": "own", "shape": "spark", "c": ["violet", "white", "orange", "blue"], "n": 34, "spread": 2.2, "rise": 0.6, "size": 0.05, "stagger": 0.4}),
], snd=[(0.0, "thunder", {"dur": 1.4, "gain": 0.8}), (0.1, "crackle", {"dur": 1.2, "dens": 80, "gain": 0.5}), (0.2, "drip", {"gain": 0.4}),
        (0.6, "vortex", {"dur": 2.4, "gain": 0.6}), (1.0, "whoosh", {"dur": 0.6, "gain": 0.5}),
        (1.3, "charge", {"dur": 1.7, "gain": 0.6}), (1.3, "darkpad", {"dur": 1.8, "root": 49, "gain": 0.5}),
        (3.0, "boom", {"dur": 1.6, "f_hi": 150, "gain": 1.0}), (3.0, "choir", {"dur": 2.0, "root": 262, "gain": 0.6}), (3.05, "chime", {"root": 784, "gain": 0.5}),
        (3.1, "sparkle", {"dur": 1.6, "gain": 0.5})])

card("needle_worm", ["ニードルワーム", "ニードル・ワーム"], 2.6, tgt="opp_deck", fx=[
    (0.0, "tendrils", {"d": 1.6, "c": "brown", "c2": "sand", "n": 3, "len": 0.8}),
    (0.5, "shot", {"d": 0.6, "fly": 0.6, "c": "sand", "c2": "white", "size": 0.1, "arc": 0.2}),
    (1.1, "parts", {"d": 1.4, "at": "tgt", "shape": "card", "c": ["silver", "white"], "n": 5, "spread": 1.0, "rise": -0.4, "size": 0.18, "stagger": 0.3}),
    (1.1, "rings", {"d": 0.8, "at": "tgt", "c": "sand", "n": 2, "r": 1.0}),
], snd=[(0.0, "slime", {"dur": 1.0}), (0.5, "whoosh", {"dur": 0.6, "lo": 1500, "hi": 7000}), (1.1, "crackle", {"dur": 0.6, "dens": 60})])

card("buster_blader", ["バスターブレイダー", "バスター・ブレイダー"], 3.2, tgt="opp_monsters", big=1.0, fx=[
    (0.0, "aura", {"d": 3.0, "c": "gold", "r": 1.3}),
    (0.0, "icon", {"d": 1.5, "name": "sword", "c": "silver", "h": "gold", "size": 0.9, "fwd": 0.2, "motion": "pop"}),
    (0.0, "rays", {"d": 1.6, "c": "gold", "r": 2.0}),
    (1.2, "slash", {"d": 1.0, "c": "gold", "n": 1, "ang": 1.4, "len": 3.6, "w": 0.3}),
    (1.4, "slash", {"d": 1.0, "at": "tgt", "c": "gold", "n": 2, "gap": 0.1, "len": 1.5}),
    (1.4, "shake", {"d": 0.4, "px": 10}),
    (1.5, "frame", {"d": 1.4, "at": "tgt", "c": "orange"}),
], snd=[(0.0, "clang", {"pitch": 700}), (0.1, "chime", {"root": 523, "gain": 0.5}), (1.15, "whoosh", {"dur": 0.4, "lo": 200, "hi": 1800}), (1.25, "slash", {"pitch": 1400}), (1.4, "boom", {"dur": 1.0, "f_hi": 140, "crack": 0.3, "gain": 0.7})])

card("baphomet", ["バフォメット"], 3.0, big=0.8, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.55, "c": "15,0,20"}),
    (0.0, "circle", {"d": 2.8, "c": "red", "r": 1.0, "n": 5, "spin": -0.4}),
    (0.4, "eyes", {"d": 2.2, "c": "red", "size": 0.14, "gap": 0.3, "fwd": 0.2}),
    (0.4, "mist", {"d": 2.4, "c": "dark", "area": 2.6, "a": 0.6}),
    (0.8, "parts", {"d": 2.0, "shape": "ember", "c": ["red", "darkred"], "n": 24, "from": "edge", "rise": 1.0, "size": 0.05, "stagger": 1.0}),
], snd=[(0.0, "darkpad", {"dur": 2.6, "root": 46}), (0.4, "roar", {"dur": 1.0, "pitch": 160, "rasp": 1.0, "seed": 30, "gain": 0.6}), (0.8, "choir", {"dur": 1.8, "root": 147, "minor": True, "gain": 0.5})])

card("panther", ["パンサー"], 2.4, tgt="opp_last_monster", fx=[
    (0.0, "streaks", {"d": 0.7, "c": "orange", "n": 16}),
    (0.0, "eyes", {"d": 1.0, "c": "yellow", "size": 0.08, "gap": 0.18}),
    (0.5, "claw", {"d": 1.0, "at": "tgt", "c": "orange"}),
    (0.7, "claw", {"d": 1.0, "at": "tgt", "c": "yellow", "ang": 0.5}),
], snd=[(0.0, "roar", {"dur": 0.7, "pitch": 170, "rasp": 0.8, "gain": 0.7}), (0.5, "slash", {"pitch": 2600}), (0.7, "slash", {"pitch": 2300})])

card("blood_vors", ["ブラッド・ヴォルス", "ブラッドヴォルス"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "aura", {"d": 2.4, "c": "blood", "r": 1.1}),
    (0.0, "icon", {"d": 1.2, "name": "axe", "c": "silver", "h": "blood", "size": 0.55, "fwd": 0.3, "motion": "wobble"}),
    (0.7, "slash", {"d": 0.8, "at": "tgt", "c": "blood", "n": 2, "gap": 0.12, "len": 1.7, "w": 0.16}),
    (0.8, "parts", {"d": 1.4, "at": "tgt", "shape": "drop", "c": ["blood", "red"], "n": 14, "spread": 1.2, "rise": -0.5, "size": 0.05, "stagger": 0.1}),
], snd=[(0.0, "laugh", {"dur": 0.8, "f": 180, "gain": 0.5}), (0.7, "slash", {"pitch": 1500}), (0.82, "slash", {"pitch": 1300}), (0.85, "drip", {"dur": 0.8, "gain": 0.4})])

card("baby_dragon", ["ベビードラゴン", "ベビー・ドラゴン"], 2.6, fx=[
    (0.0, "wings", {"d": 2.4, "c": "orange", "c2": "yellow", "span": 0.8, "open": 0.4, "flapHz": 12, "size": 0.7}),
    (0.3, "parts", {"d": 1.6, "shape": "flame", "c": ["orange", "yellow"], "n": 8, "spread": 0.6, "rise": 0.9, "size": 0.08, "stagger": 0.8}),
    (0.5, "parts", {"d": 1.8, "shape": "heart", "c": ["pink", "orange"], "n": 8, "rise": 0.8, "size": 0.05, "stagger": 1.0}),
    (0.0, "rings", {"d": 0.8, "c": "yellow", "n": 2, "r": 1.0, "w": 0.03}),
], snd=[(0.0, "whoosh", {"dur": 0.3, "lo": 400, "hi": 2000, "gain": 0.4}), (0.25, "chirp", {"f": 1400}), (0.5, "roar", {"dur": 0.5, "pitch": 330, "rasp": 0.3, "seed": 40, "gain": 0.6}), (0.6, "fire", {"dur": 0.5, "gain": 0.3}), (0.9, "pop", {"f": 1200, "gain": 0.4})])

card("penguin_soldier", ["ペンギン・ソルジャー", "ペンギンソルジャー"], 2.8, tgt="opp_monsters:2", fx=[
    (0.0, "parts", {"d": 2.6, "shape": "snow", "c": ["white", "ice"], "n": 30, "from": "sky", "area": 3.2, "rise": 3.0, "size": 0.05, "stagger": 1.4, "life": 1.6}),
    (0.0, "aura", {"d": 2.4, "c": "ice", "r": 1.0}),
    (0.6, "shot", {"d": 0.6, "fly": 0.6, "c": "ice", "c2": "white", "size": 0.16, "arc": 0.3, "shape": "snow"}),
    (1.2, "rings", {"d": 1.0, "at": "tgt", "c": "ice", "n": 2, "r": 1.0}),
    (1.2, "cards", {"d": 1.2, "from": "tgt1", "to": "oppband", "n": 1, "c": "ice"}),
], snd=[(0.0, "ice", {"dur": 1.0}), (0.3, "squeak", {"dur": 0.5, "n": 2, "gain": 0.5}), (0.6, "whoosh", {"dur": 0.6, "lo": 500, "hi": 4000}), (1.2, "ice", {"dur": 0.8, "gain": 0.7})])

card("magnet_valkyrion", ["マグネットバルキリオン", "磁石の戦士マグネット・バルキリオン"], 5.2, big=1.2, fx=[
    # 2026-12-19 に派手に作り直した: 磁力の線と 3 つの部品が渦を巻いて集まる → 1.3・1.6・1.9 秒に「ガシャン」と合体 →
    # 巨大な戦士が現れ目が光る → 3.0 秒に大剣を相手側へ振り抜く（金の三日月の斬撃・閃光・揺れ・相手側の端で爆発）
    (0.0, "dim", {"d": 5.2, "a": 0.6, "c": "6,6,20"}),
    (0.0, "bolts", {"d": 1.9, "c": "yellow", "n": 6, "len": 1.6}),
    (0.0, "magna", {"d": 5.1, "size": 1.7, "snap": 1.3, "slash": 3.0}),
    (1.3, "shake", {"d": 0.25, "px": 10}), (1.6, "shake", {"d": 0.25, "px": 12}), (1.9, "shake", {"d": 0.35, "px": 16}),
    (1.9, "flash", {"d": 0.35, "c": "255,240,180", "a": 0.55}),
    (1.9, "rings", {"d": 1.2, "c": "gold", "n": 3, "gap": 0.15, "r": 3.0}),
    (2.0, "rays", {"d": 3.0, "c": "gold", "r": 2.8}),
    (2.0, "parts", {"d": 2.4, "shape": "spark", "c": ["yellow", "gold", "white"], "n": 30, "spread": 1.8, "rise": 0.6, "size": 0.04, "stagger": 1.4}),
    (3.0, "flash", {"d": 0.3, "c": "255,250,220", "a": 0.6}),
    (3.0, "shake", {"d": 0.8, "px": 20}),
    (3.4, "boom", {"d": 1.3, "at": "oppband", "c": "gold", "c2": "white", "r": 1.4}),
], snd=[(0.0, "psychic", {"dur": 1.3, "gain": 0.5}), (0.0, "charge", {"dur": 1.3, "gain": 0.45}), (0.2, "crackle", {"dur": 1.6, "dens": 50, "gain": 0.4}),
        (1.3, "clang", {"pitch": 300}), (1.3, "boom", {"dur": 0.5, "f_hi": 120, "gain": 0.6}),
        (1.6, "clang", {"pitch": 380}), (1.6, "boom", {"dur": 0.5, "f_hi": 120, "gain": 0.65}),
        (1.9, "clang", {"pitch": 470}), (1.9, "boom", {"dur": 1.2, "f_hi": 150, "gain": 0.9}),
        (2.0, "fanfare", {"root": 466, "gain": 0.6}), (2.3, "machine", {"dur": 0.6, "gain": 0.4}),
        (2.9, "whoosh", {"dur": 0.5, "gain": 0.7}), (3.0, "slash", {"gain": 0.9}), (3.4, "boom", {"dur": 1.4, "f_hi": 160, "gain": 0.9})])

card("magic_lamp", ["マジック・ランプ", "マジックランプ"], 2.8, fx=[
    (0.0, "icon", {"d": 2.6, "name": "lamp", "c": "gold", "size": 0.45, "motion": "wobble"}),
    (0.4, "mist", {"d": 2.4, "c": "violet", "area": 1.4, "a": 0.6, "rise": 1.2, "n": 10}),
    (0.5, "parts", {"d": 2.2, "shape": "twinkle", "c": ["gold", "white"], "n": 18, "rise": 1.2, "size": 0.05, "stagger": 1.0}),
], snd=[(0.0, "clang", {"pitch": 1500, "gain": 0.4}), (0.4, "wind", {"dur": 1.6, "gain": 0.6}), (0.5, "sparkle", {"dur": 1.6, "gain": 0.6}), (0.8, "laugh", {"dur": 0.8, "f": 200, "gain": 0.3})])

card("la_jinn", ["ランプの魔精・ラ・ジーン", "ランプの魔精ラジーン"], 3.2, big=0.8, fx=[
    (0.0, "icon", {"d": 1.0, "name": "lamp", "c": "gold", "size": 0.4, "motion": "pop"}),
    (0.3, "mist", {"d": 2.9, "c": "blue", "area": 2.2, "a": 0.6, "rise": 1.5, "n": 16}),
    (0.6, "vortex", {"d": 2.2, "c": "violet", "c2": "blue", "core": False, "r": 1.6, "spin": 2}),
    (0.8, "parts", {"d": 2.4, "shape": "coin", "c": ["gold", "yellow"], "n": 16, "spread": 1.4, "rise": 0.4, "size": 0.07, "stagger": 1.0}),
    (1.0, "rays", {"d": 2.0, "c": "gold", "r": 2.0}),
], snd=[(0.0, "clang", {"pitch": 1500, "gain": 0.4}), (0.3, "wind", {"dur": 2.2}), (0.6, "choir", {"dur": 2.0, "root": 233, "gain": 0.6}), (0.9, "coins", {"dur": 1.4, "gain": 0.5}), (1.1, "laugh", {"dur": 1.0, "f": 150, "gain": 0.5})])

card("minotaurus", ["ミノタウロス"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "mist", {"d": 2.2, "c": "sand", "area": 1.6, "a": 0.5}),
    (0.0, "eyes", {"d": 1.2, "c": "red", "size": 0.1, "gap": 0.22}),
    (0.5, "streaks", {"d": 0.8, "c": "sand", "n": 16}),
    (0.9, "rings", {"d": 0.8, "at": "tgt", "c": "orange", "n": 2, "r": 1.6, "w": 0.1}),
    (0.9, "shake", {"d": 0.5, "px": 10}),
    (0.9, "parts", {"d": 1.2, "at": "tgt", "shape": "rock", "c": ["brown", "sand"], "n": 14, "spread": 1.2, "rise": 0.3, "size": 0.06, "stagger": 0.1}),
], snd=[(0.0, "roar", {"dur": 1.0, "pitch": 95, "rasp": 1.0, "seed": 50, "gain": 0.8}), (0.5, "gallop", {"dur": 0.5, "gain": 0.6}), (0.9, "stomp", {}), (0.9, "boom", {"dur": 0.7, "f_hi": 100, "gain": 0.6})])

card("milus_radiant", ["ミリス・レディエント", "ミリスレディエント"], 2.6, tgt="all_monsters", fx=[
    (0.0, "rays", {"d": 2.4, "c": "yellow", "r": 2.0}),
    (0.0, "aura", {"d": 2.4, "c": "gold", "r": 1.2}),
    (0.4, "parts", {"d": 2.0, "shape": "twinkle", "c": ["yellow", "white"], "n": 20, "rise": 1.0, "size": 0.05, "stagger": 1.0}),
    (0.8, "arrows", {"d": 1.6, "at": "tgt", "c": "yellow"}),
], snd=[(0.0, "chime", {"root": 880}), (0.4, "sparkle", {"dur": 1.6, "gain": 0.6}), (0.8, "chirp", {"f": 1500, "gain": 0.4})])

card("swordsman_landstar", ["ランドスターの剣士", "ランドスター の剣士"], 2.4, tgt="opp_last_monster", fx=[
    (0.0, "parts", {"d": 2.0, "shape": "star", "c": ["yellow", "white"], "n": 12, "rise": 0.7, "size": 0.05, "stagger": 0.8}),
    (0.5, "slash", {"d": 0.8, "at": "tgt", "c": "yellow", "n": 3, "gap": 0.1, "len": 1.0, "w": 0.08}),
], snd=[(0.0, "chime", {"root": 1175, "n": 4, "gain": 0.5}), (0.5, "slash", {"pitch": 3800, "gain": 0.7}), (0.6, "slash", {"pitch": 4200, "gain": 0.7}), (0.7, "slash", {"pitch": 3500, "gain": 0.7})])

card("louise", ["ルイーズ"], 2.4, fx=[
    (0.0, "parts", {"d": 2.2, "shape": "leaf", "c": ["green", "lime"], "n": 18, "from": "area", "area": 2.4, "rise": -0.8, "size": 0.06, "stagger": 1.0, "spin": 3}),
    (0.2, "aura", {"d": 2.0, "c": "green", "r": 1.0}),
    (0.5, "icon", {"d": 1.6, "name": "shield", "c": "green", "h": "lime", "size": 0.45, "motion": "pop"}),
], snd=[(0.0, "wind", {"dur": 1.6, "gain": 0.5}), (0.5, "roar", {"dur": 0.6, "pitch": 220, "rasp": 0.5, "gain": 0.5}), (0.6, "shield", {"gain": 0.6})])

card("rocket_warrior", ["ロケット戦士"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "icon", {"d": 0.8, "name": "rocket", "c": "silver", "h": "orange", "size": 0.5, "motion": "pop"}),
    (0.0, "parts", {"d": 1.0, "shape": "smoke", "c": ["gray", "white"], "n": 12, "rise": -0.6, "size": 0.2, "spread": 0.5, "grow": 2, "stagger": 0.6}),
    (0.6, "shot", {"d": 0.5, "fly": 0.5, "c": "orange", "c2": "silver", "size": 0.25, "shape": "rocket"}),
    (1.1, "boom", {"d": 1.2, "at": "tgt", "c": "orange", "r": 1.0}),
    (1.1, "shake", {"d": 0.4, "px": 8}),
], snd=[(0.0, "fire", {"dur": 0.8, "gain": 0.6}), (0.6, "whoosh", {"dur": 0.5, "lo": 300, "hi": 3000}), (1.1, "boom", {"dur": 1.2, "gain": 0.9})])

card("lord_of_dragons", ["ロード・オブ・ドラゴン－ドラゴンの支配者－", "ロード・オブ・ドラゴンードラゴンの支配者ー", "ロードオブドラゴン"], 3.0, tgt="own_monsters", fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.4}),
    (0.0, "icon", {"d": 2.6, "name": "flute", "c": "gold", "size": 0.45, "fwd": 0.3, "motion": "float"}),
    (0.3, "parts", {"d": 2.4, "shape": "note", "c": ["gold", "violet"], "n": 14, "rise": 1.2, "size": 0.08, "stagger": 1.4}),
    (0.6, "circle", {"d": 2.2, "c": "violet", "r": 0.9, "n": 7}),
    (1.2, "dome", {"d": 1.6, "at": "tgt", "c": "violet", "r": 0.8}),
], snd=[(0.0, "notes", {"dur": 1.8, "root": 880, "seq": [0, 3, 7, 10, 7, 12, 15], "step": 0.2}), (0.6, "choir", {"dur": 1.8, "root": 220, "minor": True, "gain": 0.5}), (1.2, "shield", {"gain": 0.5})])

card("wyvern_warrior", ["ワイバーンの戦士", "ワイバーンの戦士「"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "wings", {"d": 2.0, "c": "green", "c2": "lime", "span": 1.0, "open": 0.4}),
    (0.0, "streaks", {"d": 0.9, "c": "lime", "n": 16}),
    (0.7, "slash", {"d": 0.8, "at": "tgt", "c": "green", "n": 2, "gap": 0.12, "len": 1.6}),
], snd=[(0.0, "whoosh", {"dur": 0.5, "lo": 150, "hi": 1200}), (0.3, "roar", {"dur": 0.6, "pitch": 200, "rasp": 0.6, "gain": 0.6}), (0.7, "slash", {"pitch": 2500}), (0.82, "slash", {"pitch": 2200})])

# ドラゴンに乗るワイバーン（融合、風）: 橙の子竜の翼が羽ばたき、風が渦巻いて舞い上がる → ワイバーンの戦士が剣を掲げ、
# 子竜が相手側へ急降下して、すれ違いざまに剣で X の字に斬る（相手が最後に出したモンスター）
card("dragon_wyvern", ["ドラゴンに乗るワイバーン"], 3.4, tgt="opp_last_monster", big=0.8, fx=[
    (0.0, "streaks", {"d": 1.0, "c": "lime", "n": 18}),
    (0.0, "wings", {"d": 2.6, "c": "orange", "c2": "gold", "span": 1.15, "open": 0.3}),
    (0.2, "tornado", {"d": 1.1, "c": "lime", "c2": "white", "h": 1.3}),
    (0.5, "swords", {"d": 1.2, "c": "silver", "n": 1}),
    (1.3, "shot", {"d": 0.5, "fly": 0.5, "c": "orange", "c2": "white", "size": 0.3, "shape": "orb", "arc": 0.25}),
    (1.8, "slash", {"d": 0.7, "at": "tgt", "n": 1, "ang": 0.8, "len": 1.6, "w": 0.22, "c": "white"}),
    (1.95, "slash", {"d": 0.7, "at": "tgt", "n": 1, "ang": -0.8, "len": 1.6, "w": 0.22, "c": "lime"}),
    (1.95, "parts", {"d": 0.9, "at": "tgt", "shape": "spark", "c": ["lime", "white", "orange"], "n": 20, "spread": 1.2, "rise": 0.2, "size": 0.05, "stagger": 0.15}),
    (1.95, "rings", {"d": 0.7, "at": "tgt", "c": "lime", "n": 2, "gap": 0.1, "r": 1.2}),
], snd=[(0.0, "wind", {"dur": 1.2, "gain": 0.5}), (0.2, "whoosh", {"dur": 0.6, "lo": 200, "hi": 1600}),
        (0.6, "roar", {"dur": 0.7, "pitch": 230, "rasp": 0.5, "seed": 21, "gain": 0.55}), (1.3, "whoosh", {"dur": 0.5, "lo": 400, "hi": 3000}),
        (1.8, "slash", {"pitch": 2600}), (1.95, "slash", {"pitch": 2200})])

card("vampire_lord", ["ヴァンパイア・ロード", "ヴァンパイアロード"], 3.0, tgt="opp_deck", fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.5, "c": "20,0,10"}),
    (0.0, "wings", {"d": 2.6, "kind": "bat", "c": "darkred", "c2": "blood", "bone": "red", "span": 1.2}),
    (0.0, "eyes", {"d": 1.6, "c": "red", "size": 0.08, "gap": 0.16}),
    (0.3, "parts", {"d": 2.4, "shape": "bat", "c": ["black", "60,0,20"], "n": 20, "spread": 2.0, "rise": 1.0, "size": 0.1, "stagger": 0.8, "blend": "source-over", "wob": 12, "wobA": 0.1}),
    (0.8, "mist", {"d": 2.0, "at": "tgt", "c": "blood", "area": 1.0, "a": 0.6}),
], snd=[(0.0, "darkpad", {"dur": 2.4, "root": 52, "gain": 0.6}), (0.3, "swarm", {"dur": 1.8, "f": 90}), (0.4, "laugh", {"dur": 1.0, "f": 140, "gain": 0.5})])

card("psycho_shocker", ["人造人間－サイコ・ショッカー", "人造人間ーサイコショッカー", "人造人間サイコショッカー"], 3.0, tgt="all_st", big=0.8, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.4, "c": "10,0,25"}),
    (0.0, "aura", {"d": 2.8, "c": "magenta", "r": 1.3, "pulse": 14}),
    (0.0, "rings", {"d": 2.6, "c": "magenta", "n": 6, "gap": 0.35, "r": 4.0, "w": 0.03}),
    (0.3, "bolts", {"d": 2.4, "c": "violet", "n": 12}),
    (0.8, "frame", {"d": 2.0, "at": "tgt", "c": "magenta", "hz": 16}),
    (0.8, "bolts", {"d": 1.8, "at": "tgt", "c": "magenta", "n": 4, "r0": 0.3, "len": 0.6}),
], snd=[(0.0, "psychic", {"dur": 2.4}), (0.3, "crackle", {"dur": 2.0, "dens": 50, "gain": 0.5}), (0.8, "laser", {"dur": 0.5, "gain": 0.4})])

card("man_eater_bug", ["人食い虫"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "parts", {"d": 1.0, "shape": "bug", "c": ["green", "lime"], "n": 14, "spread": 0.6, "rise": 0.3, "size": 0.06, "stagger": 0.4}),
    (0.5, "shot", {"d": 0.6, "fly": 0.6, "c": "green", "c2": "lime", "size": 0.14, "arc": 0.4, "shape": "bug"}),
    (1.0, "parts", {"d": 1.6, "at": "tgt", "shape": "bug", "c": ["green", "lime", "toxic"], "n": 24, "from": "edge", "rise": 0.2, "size": 0.06, "stagger": 0.4, "wob": 14}),
    (1.0, "frame", {"d": 1.6, "at": "tgt", "c": "green", "hz": 20}),
], snd=[(0.0, "swarm", {"dur": 2.4, "f": 220}), (1.0, "slime", {"dur": 1.2, "gain": 0.7}), (1.2, "crackle", {"dur": 0.8, "dens": 40, "gain": 0.4})])

card("gilasaurus", ["俊足のギラザウルス"], 2.4, fx=[
    (0.0, "streaks", {"d": 1.6, "c": "sand", "n": 26, "width": 2.0}),
    (0.0, "mist", {"d": 2.2, "c": "sand", "area": 1.8, "a": 0.5, "rise": -0.5}),
    (0.5, "stomp", {}),
], snd=[(0.0, "gallop", {"dur": 1.2}), (0.3, "roar", {"dur": 0.8, "pitch": 160, "rasp": 0.7, "seed": 60, "gain": 0.7})])
CARDS["gilasaurus"]["fx"] = [x for x in CARDS["gilasaurus"]["fx"] if x[1] != "stomp"] + [[0.5, "shake", {"d": 0.6, "px": 6}]]

card("hypnosis", ["催眠術", "催眠"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "spiral", {"d": 2.4, "at": "tgt", "c": "magenta", "c2": "violet", "r": 0.8}),
    (0.0, "parts", {"d": 2.2, "at": "tgt", "shape": "zzz", "c": ["violet", "white"], "n": 8, "rise": 1.0, "size": 0.06, "stagger": 1.0}),
    (0.5, "frame", {"d": 1.8, "at": "tgt", "c": "violet", "hz": 4}),
], snd=[(0.0, "psychic", {"dur": 2.0, "gain": 0.6}), (0.2, "notes", {"dur": 1.6, "root": 660, "seq": [0, 3, 0, 3, 0, 3], "step": 0.25, "gain": 0.5})])

card("warrior_of_sun", ["太陽の戦士"], 2.6, fx=[
    (0.0, "icon", {"d": 2.4, "name": "sun", "c": "orange", "h": "yellow", "size": 0.55, "fwd": 0.6, "motion": "pop"}),
    (0.0, "rays", {"d": 2.4, "c": "yellow", "r": 2.4, "n": 18}),
    (0.4, "aura", {"d": 2.0, "c": "orange", "r": 1.2}),
], snd=[(0.0, "chime", {"root": 659}), (0.2, "fanfare", {"root": 523, "gain": 0.6}), (0.4, "fire", {"dur": 1.2, "gain": 0.3})])

card("giant_soldier_of_stone", ["岩石の巨兵"], 2.6, fx=[
    (0.0, "shake", {"d": 0.8, "px": 8}),
    (0.0, "crack", {"d": 1.6, "c2": "sand", "len": 2.2, "ang": 0.2}),
    (0.0, "parts", {"d": 2.4, "shape": "rock", "c": ["gray", "brown", "sand"], "n": 20, "spread": 1.6, "rise": 0.5, "size": 0.08, "stagger": 0.4}),
    (0.4, "icon", {"d": 2.0, "name": "shield", "c": "gray", "h": "sand", "size": 0.5, "motion": "drop"}),
], snd=[(0.0, "stomp", {}), (0.0, "rocks", {"dur": 1.4}), (0.4, "rumble", {"dur": 1.2, "gain": 0.6}), (0.75, "clang", {"pitch": 300, "gain": 0.5})])

card("ogre_rock", ["岩窟魔人オーガロック"], 2.8, big=0.8, fx=[
    (0.0, "shake", {"d": 1.2, "px": 10}),
    (0.0, "crack", {"d": 2.0, "c2": "orange", "len": 2.6, "ang": -0.2}),
    (0.1, "eyes", {"d": 2.0, "c": "orange", "size": 0.12, "gap": 0.25}),
    (0.2, "parts", {"d": 2.4, "shape": "rock", "c": ["gray", "brown"], "n": 26, "spread": 2.0, "rise": 0.4, "size": 0.1, "stagger": 0.5}),
    (0.3, "rings", {"d": 1.2, "c": "sand", "n": 2, "r": 2.2, "w": 0.08}),
], snd=[(0.0, "stomp", {}), (0.1, "roar", {"dur": 1.2, "pitch": 70, "rasp": 1.2, "seed": 70, "gain": 0.9}), (0.2, "rocks", {"dur": 1.6, "n": 18}), (0.3, "rumble", {"dur": 1.6})])

card("giant_rat", ["巨大ネズミ"], 2.4, tgt="own_deck", fx=[
    (0.0, "parts", {"d": 2.2, "shape": "rat", "c": ["200,190,180", "170,130,90"], "n": 14, "from": "area", "area": 2.4, "rise": 0.2, "spread": 2.0, "size": 0.13, "stagger": 0.8, "wob": 16, "wobA": 0.05, "blend": "source-over"}),
    (0.6, "frame", {"d": 1.4, "at": "tgt", "c": "gray"}),
], snd=[(0.0, "squeak", {"dur": 1.6, "n": 7}), (0.2, "drums", {"dur": 1.0, "bpm": 700, "gain": 0.3})])

card("fairy_summoner", ["幻想召喚師"], 3.0, fx=[
    (0.0, "circle", {"d": 2.8, "c": "violet", "r": 1.0, "n": 6}),
    (0.6, "pillar", {"d": 2.0, "c": "violet", "c2": "white", "w": 0.5}),
    (0.6, "parts", {"d": 2.2, "shape": "twinkle", "c": ["violet", "white", "pink"], "n": 24, "rise": 1.4, "size": 0.05, "stagger": 1.0}),
], snd=[(0.0, "choir", {"dur": 2.2, "root": 262}), (0.6, "zap", {"f0": 400, "f1": 2000, "dur": 0.6}), (0.7, "sparkle", {"dur": 1.6})])

card("gazelle", ["幻獣王ガゼル"], 2.6, fx=[
    (0.0, "aura", {"d": 2.4, "c": "gold", "r": 1.2}),
    (0.0, "rays", {"d": 2.0, "c": "orange", "r": 1.8}),
    (0.3, "streaks", {"d": 1.0, "c": "gold", "n": 14}),
    (0.4, "rings", {"d": 1.0, "c": "gold", "n": 2, "r": 1.8}),
], snd=[(0.0, "roar", {"dur": 1.2, "pitch": 110, "rasp": 0.6, "seed": 80, "gain": 0.9}), (0.3, "gallop", {"dur": 1.0, "gain": 0.5})])

card("mystical_elf_goddess", ["心眼の女神"], 2.8, fx=[
    (0.0, "rays", {"d": 2.6, "c": "white", "r": 2.0}),
    (0.0, "icon", {"d": 2.4, "name": "eye", "c": "gold", "h": "white", "size": 0.5, "fwd": 0.6, "motion": "pop"}),
    (0.3, "wings", {"d": 2.4, "kind": "angel", "c": "white", "c2": "gold", "span": 1.3}),
    (0.6, "parts", {"d": 2.0, "shape": "feather", "c": ["white", "gold"], "n": 14, "from": "sky", "area": 2.4, "rise": 2.0, "size": 0.07, "stagger": 1.0}),
], snd=[(0.0, "choir", {"dur": 2.4, "root": 294}), (0.3, "chime", {"root": 1175, "gain": 0.5}), (0.6, "sparkle", {"dur": 1.6, "gain": 0.5})])

card("archfiend_scout", ["悪魔の偵察者"], 2.6, tgt="opp_st", fx=[
    (0.0, "dim", {"d": 2.6, "a": 0.4}),
    (0.0, "eyes", {"d": 2.4, "c": "red", "size": 0.1, "gap": 0.2}),
    (0.5, "rays", {"d": 1.6, "c": "red", "r": 2.5, "n": 3, "spin": 1.2}),
    (0.8, "frame", {"d": 1.6, "at": "tgt", "c": "red", "hz": 8}),
], snd=[(0.0, "darkpad", {"dur": 2.0, "root": 58}), (0.3, "laugh", {"dur": 0.8, "f": 200, "gain": 0.5}), (0.8, "laser", {"dur": 0.5, "f0": 500, "f1": 900, "gain": 0.4})])

card("time_wizard", ["時の魔術師", "時の魔術師"], 3.2, tgt="opp_monsters", big=0.8, fx=[
    (0.0, "icon", {"d": 3.0, "name": "clock", "c": "gold", "h": "violet", "size": 0.75, "motion": "pop"}),
    (0.2, "vortex", {"d": 2.4, "c": "violet", "c2": "gold", "core": False, "r": 1.6, "spin": 6}),
    (0.4, "parts", {"d": 1.6, "shape": "twinkle", "c": ["gold", "violet"], "n": 16, "rise": 0.8, "size": 0.05, "stagger": 0.8}),
    (1.8, "flash", {"d": 0.3, "c": "255,240,200", "a": 0.4}),
    (1.8, "boom", {"d": 1.2, "at": "tgt", "c": "violet", "c2": "gold", "r": 0.9}),
], snd=[(0.0, "clock", {"dur": 1.8, "rate": 10}), (0.2, "vortex", {"dur": 1.6, "gain": 0.5}), (1.8, "boom", {"dur": 1.2, "f_hi": 140, "gain": 0.8}), (1.9, "chime", {"root": 784, "gain": 0.4})])

card("lucifer_sleep", ["暗黒の眠りを誘うルシファー", "眠りを誘うルシファー"], 3.0, tgt="opp_last_monster", fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.5, "c": "8,0,30"}),
    (0.0, "wings", {"d": 2.8, "kind": "angel", "c": "dark", "c2": "violet", "span": 1.2}),
    (0.4, "icon", {"d": 2.2, "name": "moon", "c": "violet", "size": 0.3, "fwd": 1.0, "motion": "float"}),
    (0.6, "mist", {"d": 2.4, "at": "tgt", "c": "violet", "area": 1.2, "a": 0.6}),
    (0.8, "parts", {"d": 2.0, "at": "tgt", "shape": "zzz", "c": ["violet", "white"], "n": 8, "rise": 0.9, "size": 0.06, "stagger": 1.0}),
], snd=[(0.0, "darkpad", {"dur": 2.6, "root": 62}), (0.3, "notes", {"dur": 2.0, "root": 523, "seq": [7, 3, 0, 3, -2, 0], "step": 0.3, "gain": 0.6}), (0.6, "wind", {"dur": 1.6, "gain": 0.3})])

card("gilfer_demon_summon", [], 3.0, big=0.8, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.55, "c": "15,0,10"}),
    (0.0, "flames", {"d": 2.8, "c": "dark", "c2": "purple", "h": 0.7}),
    (0.2, "eyes", {"d": 2.4, "c": "red", "size": 0.14, "gap": 0.3, "fwd": 0.2}),
    (0.3, "wings", {"d": 2.6, "kind": "bat", "c": "dark", "c2": "purple", "bone": "violet", "span": 1.6}),
    (0.6, "tendrils", {"d": 2.0, "c": "dark", "c2": "purple", "n": 5}),
], snd=[(0.0, "darkpad", {"dur": 2.6, "root": 44}), (0.2, "roar", {"dur": 1.3, "pitch": 75, "rasp": 1.1, "seed": 90}), (0.5, "fire", {"dur": 1.6, "gain": 0.4})])

card("gilfer_demon", ["暗黒魔族ギルファー・デーモン", "暗黒魔族ギルファー デーモン", "ギルファーデーモン"], 3.0, tgt="opp_last_monster", big=0.8, fx=[
    # 墓地へ送られた時: 墓地から闇の手が伸びて相手のモンスターに取り付き（装備）、攻撃力を下げる
    (0.0, "dim", {"d": 3.0, "a": 0.5, "c": "15,0,10"}),
    (0.0, "eyes", {"d": 1.6, "c": "red", "size": 0.12, "gap": 0.28, "fwd": 0.0}),
    (0.3, "shot", {"d": 0.8, "fly": 0.8, "c": "purple", "c2": "dark", "size": 0.25, "shape": "skull", "arc": 0.3}),
    (1.1, "tendrils", {"d": 1.8, "at": "tgt", "c": "dark", "c2": "purple", "n": 5, "len": 0.8}),
    (1.1, "mist", {"d": 1.8, "at": "tgt", "c": "darkred", "area": 1.0, "a": 0.5}),
    (1.3, "arrows", {"d": 1.4, "at": "tgt", "c": "red", "down": True}),
], snd=[(0.0, "darkpad", {"dur": 2.6, "root": 44, "gain": 0.5}), (0.3, "whoosh", {"dur": 0.8, "gain": 0.5}), (1.1, "roar", {"dur": 1.0, "pitch": 75, "rasp": 1.1, "seed": 90, "gain": 0.6})])

card("chimera", ["有翼幻獣キマイラ"], 3.2, big=0.9, fx=[
    (0.0, "wings", {"d": 3.0, "kind": "angel", "c": "orange", "c2": "gold", "span": 1.7}),
    (0.2, "aura", {"d": 2.8, "c": "orange", "r": 1.3}),
    (0.4, "rings", {"d": 1.4, "c": "gold", "n": 3, "r": 2.6}),
    (0.4, "shake", {"d": 0.8, "px": 8}),
    (0.6, "parts", {"d": 2.2, "shape": "feather", "c": ["orange", "gold", "white"], "n": 18, "spread": 1.8, "rise": 0.6, "size": 0.08, "stagger": 0.8}),
], snd=[(0.0, "whoosh", {"dur": 0.6, "lo": 150, "hi": 900}), (0.4, "roar", {"dur": 1.2, "pitch": 120, "rasp": 0.7, "seed": 100}), (0.55, "roar", {"dur": 1.1, "pitch": 85, "rasp": 0.9, "seed": 101, "gain": 0.8})])

card("battle_ultimator", ["格闘戦士アルティメーター"], 2.6, tgt="opp_last_monster", fx=[
    (0.0, "aura", {"d": 2.4, "c": "red", "r": 1.0}),
    (0.4, "rings", {"d": 0.3, "at": "tgt", "c": "white", "n": 1, "r": 0.8, "w": 0.06}),
    (0.6, "rings", {"d": 0.3, "at": "tgt", "c": "white", "n": 1, "r": 0.8, "w": 0.06}),
    (0.8, "rings", {"d": 0.3, "at": "tgt", "c": "white", "n": 1, "r": 0.8, "w": 0.06}),
    (1.0, "rings", {"d": 0.6, "at": "tgt", "c": "orange", "n": 2, "r": 1.6, "w": 0.1}),
    (1.0, "parts", {"d": 1.0, "at": "tgt", "shape": "star", "c": ["yellow", "white"], "n": 14, "spread": 1.2, "rise": 0.2, "size": 0.07, "stagger": 0.05}),
    (1.0, "shake", {"d": 0.3, "px": 8}),
], snd=[(0.4, "punch", {}), (0.6, "punch", {}), (0.8, "punch", {}), (1.0, "punch", {}), (1.0, "boom", {"dur": 0.6, "f_hi": 180, "gain": 0.6})])

card("panther_warrior", ["漆黒の豹戦士パンサーウォーリアー"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "dim", {"d": 2.8, "a": 0.35}),
    (0.0, "eyes", {"d": 1.4, "c": "yellow", "size": 0.09, "gap": 0.2}),
    (0.4, "streaks", {"d": 0.8, "c": "violet", "n": 16}),
    (0.9, "slash", {"d": 0.9, "at": "tgt", "c": "violet", "n": 2, "gap": 0.1, "len": 1.8, "w": 0.15}),
    (0.9, "claw", {"d": 1.0, "at": "tgt", "c": "white", "ang": 0.6}),
], snd=[(0.0, "roar", {"dur": 0.8, "pitch": 140, "rasp": 0.8, "seed": 110, "gain": 0.7}), (0.4, "whoosh", {"dur": 0.4, "lo": 500, "hi": 3500}), (0.9, "slash", {"pitch": 1900}), (1.0, "slash", {"pitch": 2400})])

card("gaia_knight", ["疾風の暗黒騎士ガイア", "暗黒騎士ガイア"], 3.0, tgt="opp_last_monster", big=0.9, fx=[
    (0.0, "streaks", {"d": 1.4, "c": "violet", "n": 26, "width": 1.8}),
    (0.0, "tornado", {"d": 1.6, "c": "violet", "c2": "white", "h": 1.4}),
    (0.2, "mist", {"d": 2.0, "c": "dark", "area": 1.8, "a": 0.5}),
    (1.1, "shot", {"d": 0.35, "fly": 0.35, "c": "violet", "c2": "white", "size": 0.2}),
    (1.45, "slash", {"d": 0.9, "at": "tgt", "c": "white", "n": 1, "ang": 0.0, "len": 2.2, "w": 0.2}),
    (1.45, "rings", {"d": 0.8, "at": "tgt", "c": "violet", "n": 2, "r": 1.6}),
    (1.45, "shake", {"d": 0.4, "px": 10}),
], snd=[(0.0, "gallop", {"dur": 1.4}), (0.0, "wind", {"dur": 1.6, "gain": 0.6}), (1.1, "whoosh", {"dur": 0.4, "lo": 300, "hi": 4000}), (1.45, "slash", {"pitch": 1700}), (1.45, "boom", {"dur": 1.0, "f_hi": 130, "crack": 0.3, "gain": 0.7})])

card("vassago", ["破壊神　ヴァサーゴ", "破壊神ヴァサーゴ"], 3.0, big=0.8, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.55}),
    (0.0, "vortex", {"d": 2.6, "c": "dark", "c2": "red", "r": 1.6}),
    (0.3, "eyes", {"d": 2.2, "c": "red", "size": 0.12, "gap": 0.26, "fwd": 0.1}),
    (0.6, "tendrils", {"d": 2.0, "c": "black", "c2": "red", "n": 7, "fan": 0.5}),
    (0.6, "shake", {"d": 0.6, "px": 6}),
], snd=[(0.0, "vortex", {"dur": 2.0, "gain": 0.6}), (0.3, "darkpad", {"dur": 2.4, "root": 41}), (0.6, "laugh", {"dur": 1.0, "f": 120, "gain": 0.6})])

for nm, c1, c2, sd in (("magnet_alpha", "yellow", "gold", 120), ("magnet_beta", "red", "orange", 121), ("magnet_gamma", "green", "lime", 122)):
    label = {"magnet_alpha": ["磁石の戦士α", "磁石の戦士アルファ"], "magnet_beta": ["磁石の戦士β", "磁石の戦士ベータ"], "magnet_gamma": ["磁石の戦士γ", "磁石の戦士ガンマ"]}[nm]
    card(nm, label, 2.6, fx=[
        (0.0, "icon", {"d": 2.4, "name": "magnet", "c": c1, "size": 0.45, "fwd": 0.4, "motion": "pop"}),
        (0.2, "field", {"d": 2.2, "c": c1, "c2": c2, "w": 1.6}),
        (0.4, "bolts", {"d": 1.8, "c": c1, "n": 5}),
        (0.5, "parts", {"d": 1.8, "shape": "spark", "c": [c1, "white"], "n": 18, "from": "edge", "rise": 0.4, "size": 0.04, "stagger": 1.0}),
    ], snd=[(0.0, "clang", {"pitch": 500 + (sd - 120) * 120}), (0.2, "psychic", {"dur": 1.6, "gain": 0.5}), (0.4, "crackle", {"dur": 1.2, "dens": 30, "gain": 0.4})])

card("elf_swordsman", ["翻弄するエルフの剣士"], 2.6, fx=[
    (0.0, "parts", {"d": 2.4, "shape": "leaf", "c": ["green", "lime"], "n": 20, "spread": 1.6, "rise": 0.6, "size": 0.06, "stagger": 1.0, "spin": 4}),
    (0.3, "slash", {"d": 0.7, "c": "lime", "n": 3, "gap": 0.15, "len": 1.4, "w": 0.08}),
    (0.6, "dome", {"d": 1.6, "c": "green", "r": 0.9}),
], snd=[(0.0, "wind", {"dur": 1.6, "gain": 0.5}), (0.3, "slash", {"pitch": 3600, "gain": 0.6}), (0.45, "clang", {"pitch": 1800, "gain": 0.5}), (0.6, "slash", {"pitch": 4000, "gain": 0.6}), (0.7, "shield", {"gain": 0.4})])

card("worm_beast", ["邪悪なるワーム・ビースト", "邪悪なるワームビースト"], 2.6, fx=[
    (0.0, "tendrils", {"d": 2.4, "c": "70,90,30", "c2": "toxic", "n": 5, "len": 1.2}),
    (0.2, "parts", {"d": 2.2, "shape": "drop", "c": ["toxic", "lime"], "n": 16, "spread": 1.2, "rise": -0.6, "size": 0.05, "stagger": 1.0}),
    (0.0, "mist", {"d": 2.4, "c": "70,110,30", "area": 1.8, "a": 0.5}),
], snd=[(0.0, "slime", {"dur": 2.0}), (0.2, "roar", {"dur": 0.9, "pitch": 140, "rasp": 1.2, "seed": 130, "gain": 0.6})])

card("gearfried", ["鉄の騎士　ギア・フリード", "鉄の騎士ギア・フリード", "鉄の騎士ギアフリード"], 2.6, fx=[
    (0.0, "icon", {"d": 2.4, "name": "shield", "c": "silver", "h": "white", "size": 0.55, "motion": "pop"}),
    (0.3, "rings", {"d": 1.2, "c": "silver", "n": 3, "r": 1.6}),
    (0.3, "parts", {"d": 1.8, "shape": "spark", "c": ["white", "silver", "yellow"], "n": 20, "spread": 1.4, "rise": 0.4, "size": 0.04, "stagger": 0.3}),
], snd=[(0.0, "clang", {"pitch": 650}), (0.3, "clang", {"pitch": 820, "gain": 0.7}), (0.35, "shield", {"gain": 0.6})])

card("iron_golem", ["鉄腕ゴーレム"], 2.6, fx=[
    (0.0, "shake", {"d": 0.8, "px": 10}),
    (0.0, "rings", {"d": 1.0, "c": "silver", "n": 2, "r": 2.0, "w": 0.1}),
    (0.0, "parts", {"d": 2.0, "shape": "gear", "c": ["silver", "gray"], "n": 10, "spread": 1.4, "rise": 0.3, "size": 0.08, "stagger": 0.3}),
    (0.4, "aura", {"d": 2.0, "c": "silver", "r": 1.0, "a": 0.3}),
], snd=[(0.0, "stomp", {}), (0.0, "clang", {"pitch": 280}), (0.3, "machine", {"dur": 1.4, "f": 45, "gain": 0.6})])

card("saggi_clown", ["闇・道化師のサギー", "闇道化師のサギー"], 2.8, fx=[
    (0.0, "icon", {"d": 2.6, "name": "mask", "c": "white", "h": "violet", "size": 0.5, "motion": "wobble"}),
    (0.2, "parts", {"d": 2.4, "shape": "card", "c": ["violet", "red", "white"], "n": 14, "spread": 1.8, "rise": 0.6, "size": 0.14, "stagger": 0.8, "spin": 3}),
    (0.3, "parts", {"d": 2.2, "shape": "star", "c": ["yellow", "magenta"], "n": 16, "spread": 1.6, "rise": 0.8, "size": 0.05, "stagger": 1.0}),
], snd=[(0.0, "bells", {"dur": 1.4}), (0.2, "laugh", {"dur": 1.0, "f": 300, "gain": 0.6}), (0.4, "sparkle", {"dur": 1.4, "gain": 0.4})])

card("witch_black_forest", ["黒き森のウィッチ"], 2.8, tgt="own_deck", fx=[
    (0.0, "dim", {"d": 2.8, "a": 0.4, "c": "5,15,10"}),
    (0.0, "tendrils", {"d": 2.2, "c": "20,40,20", "c2": "green", "n": 6, "len": 1.2}),
    (0.3, "parts", {"d": 2.2, "shape": "twinkle", "c": ["toxic", "violet"], "n": 20, "rise": 1.0, "size": 0.05, "stagger": 1.0}),
    (1.0, "swap", {"d": 1.6, "c": "green", "c2": "violet", "shape": "card"}),
], snd=[(0.0, "darkpad", {"dur": 2.4, "root": 65}), (0.3, "laugh", {"dur": 1.0, "f": 380, "gain": 0.5}), (1.0, "sparkle", {"dur": 1.2, "gain": 0.5})])

card("replenish", ["補充要員", "補充要因"], 2.6, tgt="own_gy", fx=[
    (0.0, "pillar", {"d": 1.6, "at": "tgt", "c": "gold", "w": 0.4}),
    (0.3, "cards", {"d": 1.6, "from": "tgt1", "to": "ownband", "n": 3, "c": "gold"}),
    (0.3, "parts", {"d": 1.8, "at": "tgt", "shape": "twinkle", "c": ["gold", "white"], "n": 14, "rise": 1.0, "size": 0.05, "stagger": 0.8}),
], snd=[(0.0, "chime", {"root": 698}), (0.3, "whoosh", {"dur": 0.5}), (0.5, "whoosh", {"dur": 0.5}), (0.7, "whoosh", {"dur": 0.5})])

# ===== 魔法 ==================================================================================================
card("black_luster_ritual", ["カオスー黒魔術の儀式", "カオス－黒魔術の儀式", "カオス-黒魔術の儀式"], 3.0, big=0.9, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.55, "c": "10,0,20"}),
    (0.0, "circle", {"d": 2.8, "c": "violet", "r": 1.2, "n": 5}),
    (0.2, "circle", {"d": 2.6, "c": "gold", "r": 0.75, "n": 6, "spin": -1}),
    (0.8, "pillar", {"d": 1.8, "c": "violet", "w": 0.6}),
    (0.8, "parts", {"d": 2.0, "shape": "flame", "c": ["violet", "purple"], "n": 10, "from": "edge", "rise": 0.6, "size": 0.07, "stagger": 1.0}),
], snd=[(0.0, "choir", {"dur": 2.6, "root": 175, "minor": True}), (0.0, "darkpad", {"dur": 2.6, "root": 44, "gain": 0.6}), (0.8, "zap", {"f0": 300, "f1": 1800, "dur": 0.7, "gain": 0.6}), (0.8, "boom", {"dur": 1.2, "f_hi": 90, "crack": 0.2, "gain": 0.5})])

card("gaia_power", ["ガイアパワー"], 3.0, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.3, "c": "0,30,5"}),
    (0.0, "crack", {"d": 2.0, "c2": "lime", "len": 3.6, "at": "board"}),
    (0.2, "tendrils", {"d": 2.6, "at": "board", "c": "40,90,30", "c2": "lime", "n": 9, "fan": 0.7, "len": 2.2}),
    (0.3, "parts", {"d": 2.6, "at": "board", "shape": "leaf", "c": ["green", "lime"], "n": 36, "from": "area", "area": 5.0, "rise": 1.2, "size": 0.07, "stagger": 1.6, "spin": 3}),
    (0.6, "rays", {"d": 2.2, "at": "board", "c": "lime", "r": 4.0, "n": 16}),
], snd=[(0.0, "rumble", {"dur": 1.6}), (0.3, "wind", {"dur": 2.2, "gain": 0.6}), (0.6, "chime", {"root": 523, "gain": 0.5}), (0.6, "choir", {"dur": 2.0, "root": 196, "gain": 0.4})])

card("cross_soul", ["クロス・ソウル", "クロスソウル"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "frame", {"d": 2.0, "at": "tgt", "c": "violet"}),
    (0.3, "swap", {"d": 2.0, "c": "violet", "c2": "white", "shape": "star"}),
    (0.8, "pillar", {"d": 1.6, "at": "tgt", "c": "violet", "w": 0.35}),
], snd=[(0.0, "ghost", {"dur": 2.0}), (0.3, "zap", {"f0": 600, "f1": 1400}), (0.8, "choir", {"dur": 1.6, "root": 247, "minor": True, "gain": 0.5})])

card("mystical_space_typhoon", ["サイクロン"], 2.6, tgt="opp_last_st", fx=[
    (0.0, "tornado", {"d": 0.9, "c": "lime", "c2": "white", "h": 1.6}),
    (0.6, "shot", {"d": 0.6, "fly": 0.6, "c": "lime", "c2": "white", "size": 0.25, "shape": "twinkle", "spin": 10}),
    (1.2, "tornado", {"d": 1.3, "at": "tgt", "c": "lime", "c2": "white", "h": 1.4}),
    (1.3, "parts", {"d": 1.2, "at": "tgt", "shape": "card", "c": ["white", "silver"], "n": 6, "spread": 1.6, "rise": 0.8, "size": 0.12, "stagger": 0.1, "spin": 6}),
], snd=[(0.0, "wind", {"dur": 2.4}), (1.25, "glass", {"gain": 0.7})])

card("scapegoat", ["スケープ・ゴート", "スケープゴート"], 2.8, tgt="own_empty_monster:4", fx=[
    (0.0, "parts", {"d": 1.0, "shape": "fluff", "c": ["pink", "sky", "yellow", "white"], "n": 4, "spread": 0.8, "rise": 0.2, "size": 0.12, "stagger": 0.2, "blend": "source-over"}),
    (0.4, "rings", {"d": 0.8, "at": "tgt", "c": "pink", "n": 1, "r": 0.9}),
    (0.45, "parts", {"d": 2.2, "at": "tgt", "shape": "goat", "c": ["pink", "sky", "yellow", "white"], "n": 1, "spread": 0.01, "rise": 0.0, "size": 0.32, "stagger": 0.0, "life": 2.2, "wob": 8, "wobA": 0.03, "blend": "source-over"}),
], snd=[(0.4, "pop", {"f": 800}), (0.55, "pop", {"f": 950}), (0.7, "pop", {"f": 700}), (0.85, "pop", {"f": 1100}), (0.6, "chirp", {"f": 900, "gain": 0.6}), (0.9, "chirp", {"f": 1100, "gain": 0.6})])

card("axe_of_despair", ["デーモンの斧"], 2.6, tgt="own_last_monster", fx=[
    (0.0, "dim", {"d": 2.6, "a": 0.35}),
    (0.0, "icon", {"d": 1.6, "at": "tgt", "name": "axe", "c": "dark", "h": "red", "size": 0.6, "motion": "drop"}),
    (0.4, "flames", {"d": 2.0, "at": "tgt", "c": "dark", "c2": "red", "h": 0.5}),
    (0.4, "arrows", {"d": 1.8, "at": "tgt", "c": "red"}),
], snd=[(0.0, "darkpad", {"dur": 2.0, "root": 49}), (0.35, "clang", {"pitch": 350}), (0.4, "fire", {"dur": 1.2, "gain": 0.5})])

card("hurricane", ["ハリケーン"], 3.2, tgt="all_st", fx=[
    # 両方の魔法・罠ゾーンのマス全部が水色に光り（左から順に）、それぞれのマスで小さな竜巻が巻いて、カードが吹き飛ぶ
    (0.0, "streaks", {"d": 2.8, "at": "board", "c": "white", "n": 22, "width": 5.0}),
    (0.0, "zone", {"d": 3.0, "at": "zst", "c": "sky", "c2": "white", "stagger": 0.4, "hz": 9}),
    (0.3, "tornado", {"d": 2.4, "at": "zst", "c": "sky", "c2": "white", "h": 1.0}),
    (0.9, "parts", {"d": 2.0, "at": "tgt", "shape": "card", "c": ["white", "sky"], "n": 2, "spread": 0.6, "rise": 1.0, "size": 0.14, "stagger": 0.2, "spin": 8}),
], snd=[(0.0, "wind", {"dur": 3.0}), (0.0, "whoosh", {"dur": 0.8, "lo": 200, "hi": 2000}), (0.3, "whoosh", {"dur": 0.9, "lo": 300, "hi": 2600}), (0.9, "whoosh", {"dur": 0.8, "lo": 400, "hi": 3000})])

card("dark_hole", ["ブラックホール", "ブラック・ホール"], 3.6, tgt="all_monsters", big=1.0, fx=[
    # 盤面の真ん中に渦。両方のモンスターゾーンのマス全部が紫に光り、そこから光の線が渦へ吸い込まれ、カードも吸い込まれる
    (0.0, "dim", {"d": 3.6, "a": 0.6}),
    (0.0, "vortex", {"d": 3.4, "at": "board", "c": "purple", "c2": "violet", "r": 2.2, "spin": 4, "arms": 6}),
    (0.2, "zone", {"d": 2.8, "at": "zmon", "c": "purple", "c2": "violet", "hz": 11}),
    (0.5, "pull", {"d": 2.3, "at": "zmon", "c": "violet", "c2": "white", "n": 4, "speed": 1.4}),
    (1.3, "parts", {"d": 1.8, "at": "board", "shape": "card", "c": ["white", "violet"], "n": 10, "from": "area", "area": 4.0, "rise": 0.0, "spread": -1, "size": 0.15, "stagger": 0.6, "spin": 6}),
    (2.8, "flash", {"d": 0.4, "c": "120,60,200", "a": 0.5}),
    (2.8, "shake", {"d": 0.6, "px": 10}),
], snd=[(0.0, "vortex", {"dur": 3.0}), (0.0, "darkpad", {"dur": 3.2, "root": 36}), (2.8, "boom", {"dur": 1.2, "f_hi": 70, "f_lo": 20, "crack": 0.2})])

card("meteor_strike", ["メテオ・ストライク", "メテオストライク"], 2.6, tgt="own_last_monster", fx=[
    (0.0, "aura", {"d": 2.4, "at": "tgt", "c": "orange", "r": 1.0}),
    (0.0, "meteor", {"d": 1.6, "at": "oppband", "c": "fire", "fall": 0.7, "size": 0.3, "r": 1.0}),
    (0.3, "arrows", {"d": 1.6, "at": "tgt", "c": "orange"}),
], snd=[(0.0, "whoosh", {"dur": 0.7, "lo": 200, "hi": 1500}), (0.7, "boom", {"dur": 1.2}), (0.7, "fire", {"dur": 1.0, "gain": 0.5})])

card("meteor", ["メテオ", "メテオ・ブラック・ドラゴン"], 3.0, tgt="opp_monsters", big=1.0, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.45, "c": "25,5,0"}),
    (0.0, "meteor", {"d": 1.8, "at": "tgt", "c": "fire", "fall": 0.8, "size": 0.4, "r": 1.3}),
    (0.15, "meteor", {"d": 1.8, "at": "opp", "c": "red", "fall": 0.9, "size": 0.3, "r": 1.1, "dir": -1}),
    (0.8, "shake", {"d": 0.8, "px": 14}),
    (0.8, "flames", {"d": 1.8, "at": "tgt", "c": "red", "c2": "orange", "h": 0.6}),
], snd=[(0.0, "whoosh", {"dur": 0.9, "lo": 150, "hi": 1200}), (0.8, "boom", {"dur": 1.6, "gain": 1.2}), (0.95, "boom", {"dur": 1.2, "f_hi": 100, "gain": 0.8}), (0.9, "fire", {"dur": 1.4, "gain": 0.6})])

card("swords_of_revealing_light", ["光の護封剣"], 3.0, tgt="opp_monsters", big=0.8, fx=[
    (0.0, "rays", {"d": 2.8, "at": "opp", "c": "gold", "r": 3.0}),
    (0.0, "swords", {"d": 2.8, "at": "opp", "c": "gold", "n": 5, "spread": 0.75, "size": 0.5}),
    (0.6, "dome", {"d": 2.2, "at": "tgt", "c": "gold", "r": 0.7}),
    (0.4, "parts", {"d": 2.4, "at": "opp", "shape": "twinkle", "c": ["gold", "white"], "n": 24, "from": "area", "area": 4.0, "rise": 0.8, "size": 0.05, "stagger": 1.2}),
], snd=[(0.0, "chime", {"root": 1046}), (0.1, "clang", {"pitch": 1400, "gain": 0.5}), (0.2, "clang", {"pitch": 1500, "gain": 0.5}), (0.3, "clang", {"pitch": 1300, "gain": 0.5}), (0.4, "clang", {"pitch": 1600, "gain": 0.5}), (0.6, "shield", {"gain": 0.6}), (0.6, "choir", {"dur": 2.0, "root": 330, "gain": 0.5})])

card("shield_and_sword", ["右手に盾を左手に剣を"], 2.8, tgt="all_monsters", fx=[
    (0.0, "icon", {"d": 2.6, "name": "shield", "c": "blue", "size": 0.4, "dx": -0.5, "motion": "spin", "spin": 4}),
    (0.0, "icon", {"d": 2.6, "name": "sword", "c": "red", "size": 0.45, "dx": 0.5, "motion": "spin", "spin": -4}),
    (0.6, "swap", {"d": 1.8, "c": "red", "c2": "blue"}),
    (0.6, "frame", {"d": 1.8, "at": "tgt", "c": "violet", "hz": 6}),
], snd=[(0.0, "clang", {"pitch": 900}), (0.3, "clang", {"pitch": 600}), (0.6, "zap", {"f0": 500, "f1": 1500}), (1.0, "zap", {"f0": 1500, "f1": 500})])

card("fissure", ["地割れ"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "shake", {"d": 1.0, "px": 10}),
    (0.0, "crack", {"d": 2.6, "at": "tgt", "c2": "orange", "len": 3.0, "ang": 0.15}),
    (0.4, "hole", {"d": 2.2, "at": "tgt", "c": "brown"}),
    (0.4, "parts", {"d": 1.6, "at": "tgt", "shape": "rock", "c": ["brown", "sand"], "n": 18, "spread": 1.4, "rise": 0.4, "size": 0.07, "stagger": 0.2}),
], snd=[(0.0, "rumble", {"dur": 1.8}), (0.0, "rocks", {"dur": 1.4}), (0.5, "fall", {"dur": 1.4, "gain": 0.6})])

card("multiply", ["増殖"], 2.8, tgt="own_empty_monster:4", fx=[
    (0.0, "parts", {"d": 0.8, "shape": "fluff", "c": ["150,100,60", "190,140,90"], "n": 6, "spread": 1.0, "rise": 0.2, "size": 0.12, "stagger": 0.1, "blend": "source-over"}),
    (0.4, "shot", {"d": 0.5, "fly": 0.5, "c": "190,140,90", "c2": "150,100,60", "size": 0.14, "shape": "fluff", "arc": 0.4}),
    (0.9, "parts", {"d": 1.8, "at": "tgt", "shape": "fluff", "c": ["150,100,60", "190,140,90"], "n": 1, "spread": 0.01, "rise": 0.0, "size": 0.25, "life": 1.8, "stagger": 0.0, "wob": 9, "wobA": 0.04, "blend": "source-over"}),
    (0.9, "rings", {"d": 0.6, "at": "tgt", "c": "255,220,180", "n": 1, "r": 0.8}),
], snd=[(0.0, "chirp", {"f": 1600}), (0.4, "pop", {"f": 700}), (0.9, "pop", {"f": 800}), (0.95, "pop", {"f": 950}), (1.0, "pop", {"f": 1100}), (1.05, "pop", {"f": 1250}), (1.1, "chirp", {"f": 2000})])

card("heavy_storm", ["大嵐"], 3.6, tgt="all_st", big=0.9, fx=[
    # 2026-12-19: 両方の魔法・罠ゾーン全部が対象と分かるように。盤面が暗くなり雨と大きな竜巻 → 両方の魔法・罠ゾーンの
    # マス全部が青白く脈打って光り（zone）→ 全部のマスに順に稲妻が落ち（0.7・1.5 秒）、カードが吹き飛ぶ。
    # ハリケーン（水色・マスごとの小さな竜巻）と見分けやすいよう、こちらは嵐（雨・稲妻・濃い青）
    (0.0, "dim", {"d": 3.6, "a": 0.6, "c": "5,10,25"}),
    (0.0, "parts", {"d": 3.4, "at": "board", "shape": "drop", "c": ["sky", "white"], "n": 70, "from": "sky", "area": 6.0, "rise": 4.0, "size": 0.04, "life": 0.8, "stagger": 2.6}),
    (0.0, "tornado", {"d": 3.4, "at": "board", "c": "sky", "c2": "white", "h": 3.2}),
    (0.2, "zone", {"d": 3.2, "at": "zst", "c": "blue", "c2": "white", "stagger": 0.35, "hz": 6}),
    (0.7, "bolts", {"d": 0.6, "at": "zst", "c": "ice", "n": 1, "r0": 0.0, "len": 1.4}),
    (1.5, "bolts", {"d": 0.6, "at": "zst", "c": "white", "n": 1, "r0": 0.0, "len": 1.4, "seed": 9}),
    (0.7, "flash", {"d": 0.2, "a": 0.4}), (1.5, "flash", {"d": 0.2, "a": 0.35}),
    (0.7, "shake", {"d": 0.3, "px": 10}), (1.5, "shake", {"d": 0.3, "px": 10}),
    (1.0, "parts", {"d": 2.2, "at": "tgt", "shape": "card", "c": ["white", "silver"], "n": 3, "spread": 1.2, "rise": 1.0, "size": 0.13, "stagger": 0.2, "spin": 8}),
], snd=[(0.0, "wind", {"dur": 3.4}), (0.0, "water", {"dur": 3.2, "gain": 0.5}), (0.7, "thunder", {"dur": 1.2, "gain": 0.9}), (1.5, "thunder", {"dur": 1.4, "gain": 0.8})])

card("graceful_dice", ["天使のサイコロ"], 4.4, tgt="own_monsters", dice=True, fx=[
    # 小さな天使が飛んできてサイコロを振る（0.9 秒に投げ、stage の tableRoll で 3D のサイコロが転がる。出た目は engine が決める）
    (0.0, "dicer", {"d": 4.2, "kind": "angel", "size": 0.95, "throw": 0.9}),
    (0.0, "aura", {"d": 1.2, "c": "gold", "r": 1.0}),
    (2.9, "arrows", {"d": 1.4, "at": "tgt", "c": "gold"}),
    (2.9, "parts", {"d": 1.4, "at": "tgt", "shape": "twinkle", "c": ["gold", "white"], "n": 8, "rise": 0.8, "size": 0.05, "stagger": 0.4}),
], snd=[(0.0, "whoosh", {"dur": 0.5, "lo": 600, "hi": 3000, "gain": 0.4}), (0.0, "chime", {"root": 1318, "n": 4, "gain": 0.5}),
        (2.85, "chime", {"root": 1046}), (2.9, "sparkle", {"dur": 1.4, "gain": 0.6})])

card("pot_of_greed", ["強欲な壺"], 2.8, tgt="own_deck", fx=[
    (0.0, "icon", {"d": 1.6, "name": "pot", "c": "green", "h": "lime", "size": 0.6, "motion": "wobble"}),
    (0.0, "rays", {"d": 1.6, "c": "lime", "r": 1.6}),
    (0.9, "parts", {"d": 1.0, "shape": "rock", "c": ["green", "lime"], "n": 16, "spread": 1.6, "rise": 0.3, "size": 0.06, "stagger": 0.05}),
    (0.9, "flash", {"d": 0.2, "c": "200,255,200", "a": 0.3}),
    (1.2, "cards", {"d": 1.4, "from": "tgt1", "to": "ownband", "n": 2, "c": "lime"}),
], snd=[(0.0, "laugh", {"dur": 0.8, "f": 160, "gain": 0.6}), (0.0, "chime", {"root": 523, "n": 4, "gain": 0.5}), (0.9, "glass", {"gain": 0.6}), (1.2, "whoosh", {"dur": 0.5}), (1.4, "whoosh", {"dur": 0.5})])

card("graceful_charity", ["天使の施し"], 2.8, tgt="own_deck", fx=[
    (0.0, "rays", {"d": 2.6, "c": "white", "r": 2.0}),
    (0.0, "wings", {"d": 2.6, "kind": "angel", "c": "white", "c2": "gold", "span": 1.4}),
    (0.3, "parts", {"d": 2.4, "shape": "feather", "c": ["white", "gold"], "n": 16, "from": "sky", "area": 2.6, "rise": 2.4, "size": 0.07, "stagger": 1.2}),
    (0.8, "cards", {"d": 1.6, "from": "tgt1", "to": "ownband", "n": 3, "c": "gold"}),
], snd=[(0.0, "choir", {"dur": 2.4, "root": 330}), (0.2, "chime", {"root": 1175, "gain": 0.5}), (0.8, "whoosh", {"dur": 0.5}), (1.0, "whoosh", {"dur": 0.5}), (1.2, "whoosh", {"dur": 0.5})])

card("megamorph", ["巨大化"], 2.6, tgt="own_last_monster", fx=[
    (0.0, "rings", {"d": 1.4, "at": "tgt", "c": "orange", "n": 3, "gap": 0.25, "r0": 0.3, "r": 1.4}),
    (0.2, "arrows", {"d": 2.2, "at": "tgt", "c": "orange"}),
    (0.2, "aura", {"d": 2.2, "at": "tgt", "c": "red", "r": 1.4, "pulse": 6}),
], snd=[(0.0, "charge", {"dur": 1.2, "f0": 100, "f1": 600}), (1.1, "boom", {"dur": 0.8, "f_hi": 100, "crack": 0.2, "gain": 0.6})])

card("snatch_steal", ["強奪"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "frame", {"d": 2.4, "at": "tgt", "c": "orange"}),
    (0.2, "shot", {"d": 0.6, "fly": 0.6, "c": "orange", "c2": "sand", "size": 0.3, "shape": "hand"}),
    (0.8, "chains", {"d": 1.8, "at": "tgt", "c": "gold", "n": 2}),
    (1.2, "swap", {"d": 1.4, "c": "orange", "c2": "gold"}),
], snd=[(0.0, "whoosh", {"dur": 0.6}), (0.8, "chains", {"dur": 0.8}), (1.2, "laugh", {"dur": 0.8, "f": 240, "gain": 0.4})])

card("change_of_heart", ["心変わり"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "frame", {"d": 2.4, "at": "tgt", "c": "pink"}),
    (0.2, "parts", {"d": 1.6, "at": "tgt", "shape": "heart", "c": ["pink", "magenta"], "n": 10, "rise": 0.8, "size": 0.06, "stagger": 0.6}),
    (0.6, "swap", {"d": 2.0, "c": "pink", "c2": "violet", "shape": "heart"}),
], snd=[(0.0, "heartbeat", {}), (0.6, "zap", {"f0": 500, "f1": 1500, "gain": 0.5}), (1.0, "chime", {"root": 880, "gain": 0.5})])

card("apostle", ["抹殺の使徒", "撲滅の使徒"], 3.2, tgt="opp_set", fx=[
    # 2026-12-19: 羽はイメージに合わないのでやめた。伏せカードに赤い照準 → 鋼の大剣が真上から降って突き刺さる →
    # 刃が「×」の字に斬り裂き（撲滅＝×で消す）、伏せカードが砕け散る。色は鋼と深紅
    (0.0, "dim", {"d": 3.2, "a": 0.5, "c": "12,4,8"}),
    (0.0, "target", {"d": 1.0, "at": "tgt", "c": "crimson"}),
    (0.45, "swords", {"d": 1.6, "at": "tgt", "n": 1, "spread": 0, "size": 0.7, "c": "silver"}),
    (0.7, "shake", {"d": 0.3, "px": 12}),
    (0.7, "flash", {"d": 0.2, "c": "255,230,230", "a": 0.35}),
    (1.15, "slash", {"d": 0.7, "at": "tgt", "n": 2, "gap": 0.14, "ang": 0.8, "len": 1.7, "w": 0.16, "c": "crimson"}),
    (1.15, "shake", {"d": 0.4, "px": 14}),
    (1.5, "parts", {"d": 1.4, "at": "tgt", "shape": "card", "c": ["silver", "crimson", "white"], "n": 10, "spread": 1.6, "rise": 0.5, "size": 0.09, "stagger": 0.05, "spin": 8}),
    (1.5, "rings", {"d": 0.8, "at": "tgt", "c": "crimson", "n": 2, "gap": 0.12, "r": 1.4}),
], snd=[(0.0, "darkpad", {"dur": 1.2, "root": 55, "gain": 0.4}), (0.45, "whoosh", {"dur": 0.3, "gain": 0.6}), (0.7, "clang", {"pitch": 220}),
        (0.7, "boom", {"dur": 0.5, "f_hi": 120, "gain": 0.6}), (1.15, "slash", {"gain": 0.9}), (1.29, "slash", {"gain": 0.9}),
        (1.5, "glass", {"gain": 0.8})])

card("premature_burial", ["早すぎた埋葬"], 3.0, tgt="own_gy", fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.4, "c": "10,0,15"}),
    (0.0, "parts", {"d": 1.0, "at": "ownband", "shape": "drop", "c": "red", "n": 8, "from": "area", "area": 1.6, "rise": -0.6, "size": 0.06, "stagger": 0.5}),
    (0.4, "icon", {"d": 2.4, "at": "tgt", "name": "coffin", "c": "brown", "h": "violet", "size": 0.5, "motion": "float"}),
    (0.8, "mist", {"d": 2.0, "at": "tgt", "c": "violet", "area": 1.2, "a": 0.6, "rise": 0.6}),
    (1.2, "swap", {"d": 1.6, "c": "violet", "c2": "red"}),
], snd=[(0.0, "drip", {"dur": 0.8}), (0.4, "creak", {}), (0.8, "ghost", {"dur": 1.8, "gain": 0.6}), (1.2, "zap", {"f0": 300, "f1": 1200, "gain": 0.5})])

card("dark_magic_box", ["死のマジックボックス", "死のマジック・ボックス"], 3.0, tgt="opp_last_monster", fx=[
    (0.0, "icon", {"d": 2.6, "at": "tgt", "name": "box", "c": "purple", "h": "violet", "size": 0.55, "motion": "drop"}),
    (0.6, "swords", {"d": 1.6, "at": "tgt", "c": "silver", "n": 4, "spread": 0.3, "size": 0.35}),
    (1.6, "boom", {"d": 1.0, "at": "tgt", "c": "violet", "r": 0.9}),
    (1.8, "swap", {"d": 1.2, "c": "violet", "c2": "gold"}),
], snd=[(0.0, "creak", {}), (0.35, "clang", {"pitch": 300}), (0.6, "slash", {"pitch": 2200}), (0.7, "slash", {"pitch": 2000}), (0.8, "slash", {"pitch": 2400}), (0.9, "slash", {"pitch": 1800}), (1.6, "boom", {"dur": 1.0, "gain": 0.7}), (1.8, "bells", {"dur": 0.8, "gain": 0.4})])

card("tribute_to_the_doomed", ["死者への手向け"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "dim", {"d": 2.8, "a": 0.4}),
    (0.0, "icon", {"d": 2.0, "at": "tgt", "name": "wreath", "c": "green", "h": "pink", "size": 0.6, "motion": "drop"}),
    (0.6, "tendrils", {"d": 1.6, "at": "tgt", "c": "dark", "c2": "green", "n": 6, "fan": 1.0, "len": 0.8}),
    (1.6, "boom", {"d": 1.0, "at": "tgt", "c": "dark", "c2": "violet", "r": 0.8}),
], snd=[(0.0, "choir", {"dur": 1.6, "root": 220, "minor": True}), (0.6, "slime", {"dur": 1.0, "gain": 0.5}), (1.6, "boom", {"dur": 1.0, "f_hi": 100, "gain": 0.6})])

card("monster_reborn", ["死者蘇生"], 3.0, tgt="own_gy", big=0.8, fx=[
    (0.0, "icon", {"d": 2.8, "name": "ankh", "c": "gold", "h": "white", "size": 0.55, "motion": "float"}),
    (0.0, "rays", {"d": 2.8, "c": "gold", "r": 2.2}),
    (0.5, "pillar", {"d": 2.2, "at": "tgt", "c": "gold", "w": 0.5}),
    (0.8, "parts", {"d": 2.0, "at": "tgt", "shape": "twinkle", "c": ["gold", "white"], "n": 18, "rise": 1.4, "size": 0.05, "stagger": 0.8}),
    (1.2, "swap", {"d": 1.6, "c": "gold", "c2": "white"}),
], snd=[(0.0, "choir", {"dur": 2.6, "root": 262}), (0.5, "zap", {"f0": 300, "f1": 2000, "dur": 0.8, "gain": 0.6}), (0.8, "sparkle", {"dur": 1.8, "gain": 0.6})])

card("shallow_grave", ["浅すぎた墓穴"], 2.8, tgt="both_gy", fx=[
    (0.0, "dim", {"d": 2.8, "a": 0.4}),
    (0.0, "icon", {"d": 2.4, "at": "tgt", "name": "tombstone", "c": "gray", "h": "violet", "size": 0.45, "motion": "float"}),
    (0.4, "mist", {"d": 2.2, "at": "tgt", "c": "violet", "area": 1.2, "a": 0.6}),
    (0.6, "tendrils", {"d": 1.8, "at": "tgt", "c": "dark", "c2": "violet", "n": 4, "len": 0.8}),
], snd=[(0.0, "creak", {}), (0.3, "ghost", {"dur": 2.0}), (0.6, "rocks", {"dur": 0.8, "n": 6, "gain": 0.4})])

card("black_dust", ["疫病ウイルスブラックダスト", "疫病ウィルス ブラックダスト"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "mist", {"d": 2.6, "at": "tgt", "c": "40,60,20", "area": 1.4, "a": 0.7}),
    (0.0, "parts", {"d": 2.6, "at": "tgt", "shape": "virus", "c": ["toxic", "violet"], "n": 16, "from": "area", "area": 1.4, "rise": 0.3, "size": 0.07, "stagger": 1.0}),
    (0.6, "frame", {"d": 2.0, "at": "tgt", "c": "toxic", "hz": 4}),
    (0.8, "arrows", {"d": 1.6, "at": "tgt", "c": "violet", "down": True}),
], snd=[(0.0, "slime", {"dur": 1.6}), (0.2, "swarm", {"dur": 1.8, "f": 120, "gain": 0.5}), (0.8, "darkpad", {"dur": 1.6, "root": 60, "gain": 0.5})])

card("polymerization", ["融合"], 2.6, fx=[
    (0.0, "vortex", {"d": 2.4, "c": "violet", "c2": "orange", "core": "violet", "r": 1.4, "spin": 5}),
    (0.0, "shot", {"d": 0.8, "fly": 0.8, "to": "board", "c": "orange", "size": 0.15}),
    (0.6, "parts", {"d": 1.8, "shape": "twinkle", "c": ["violet", "orange", "white"], "n": 20, "spread": -1, "rise": 0.0, "size": 0.05, "stagger": 0.8}),
    (1.6, "flash", {"d": 0.3, "c": "220,180,255", "a": 0.35}),
], snd=[(0.0, "vortex", {"dur": 1.6}), (0.3, "psychic", {"dur": 1.2, "gain": 0.5}), (1.6, "boom", {"dur": 1.0, "f_hi": 140, "gain": 0.7}), (1.6, "chime", {"root": 988, "gain": 0.5})])
CARDS["polymerization"]["fx"] = [x for x in CARDS["polymerization"]["fx"] if x[1] != "shot"]

card("fusion_sage", ["融合賢者"], 2.6, tgt="own_deck", fx=[
    (0.0, "icon", {"d": 2.4, "name": "book", "c": "violet", "h": "gold", "size": 0.5, "motion": "float"}),
    (0.2, "circle", {"d": 2.2, "c": "violet", "r": 0.8, "n": 6}),
    (0.8, "cards", {"d": 1.4, "from": "tgt1", "to": "ownband", "n": 1, "c": "violet"}),
], snd=[(0.0, "chime", {"root": 698}), (0.2, "choir", {"dur": 1.8, "root": 233, "gain": 0.4}), (0.8, "whoosh", {"dur": 0.5})])

card("remove_trap_magic", ["魔法除去"], 2.6, tgt="opp_last_st", fx=[
    (0.0, "target", {"d": 0.9, "at": "tgt", "c": "green"}),
    (0.5, "shot", {"d": 0.5, "fly": 0.5, "c": "green", "c2": "white", "size": 0.18}),
    (1.0, "slash", {"d": 0.8, "at": "tgt", "c": "green", "n": 2, "gap": 0.0, "len": 1.4}),
    (1.0, "parts", {"d": 1.4, "at": "tgt", "shape": "card", "c": ["white", "green"], "n": 6, "spread": 1.4, "rise": 0.6, "size": 0.1, "stagger": 0.1, "spin": 6}),
], snd=[(0.0, "laser", {"dur": 0.4, "f0": 800, "f1": 1200, "gain": 0.4}), (0.5, "zap", {}), (1.0, "glass", {"gain": 0.7})])

card("chaos_magician", ["マジシャン・オブ・ブラック・カオス", "マジシャンオブブラックカオス"], 4.2, big=1.0, fx=[
    (0.0, "dim", {"d": 4.2, "a": 0.6, "c": "8,0,18"}),
    (0.0, "vortex", {"d": 4.0, "c": "purple", "c2": "lime", "r": 1.8, "spin": 2.5, "arms": 6}),
    (0.2, "circle", {"d": 3.8, "c": "violet", "r": 1.1, "n": 7, "spin": -0.7}),
    (0.4, "bolts", {"d": 3.0, "c": "lime", "n": 12, "len": 1.5}),
    (0.6, "mist", {"d": 3.4, "c": "dark", "area": 3.0, "a": 0.7}),
    (0.8, "parts", {"d": 3.2, "shape": "twinkle", "c": ["lime", "violet", "white"], "n": 30, "from": "area", "area": 3.0, "rise": 1.0, "size": 0.05, "stagger": 2.0}),
    (1.6, "orb", {"d": 1.2, "c": "purple", "c2": "lime", "fwd": 0.95, "r": 0.32}),
    (2.8, "flash", {"d": 0.3, "c": "180,255,140", "a": 0.4}),
    (2.8, "shake", {"d": 0.5, "px": 12}),
    (2.8, "spiral", {"d": 1.2, "at": "opp", "c": "lime", "c2": "purple", "r": 1.2, "spin": 7}),
    (2.8, "beam", {"d": 1.3, "c": "purple", "c2": "lime", "w": 0.45}),
    (3.0, "boom", {"d": 1.1, "at": "opp", "c": "purple", "c2": "lime", "r": 1.4}),
], snd=[
    (0.0, "vortex", {"dur": 2.2, "gain": 0.6}), (0.0, "darkpad", {"dur": 3.0, "root": 41, "gain": 0.6}),
    (0.4, "thunder", {"dur": 1.2, "gain": 0.6}), (0.6, "choir", {"dur": 2.4, "root": 165, "minor": True, "gain": 0.5}),
    (1.6, "charge", {"dur": 1.2, "f0": 150, "f1": 1400, "gain": 0.7}), (1.7, "crackle", {"dur": 1.1, "dens": 60, "gain": 0.5}),
    (2.8, "zap", {"dur": 0.6, "f0": 2200, "f1": 150, "gain": 0.8}), (2.8, "beam", {"dur": 1.3, "base": 175, "gain": 0.8}),
    (2.9, "boom", {"dur": 1.3, "f_hi": 140, "crack": 0.5, "gain": 0.9}), (3.0, "laugh", {"dur": 0.8, "f": 150, "gain": 0.4}),
])

card("card_destruction", ["手札抹殺"], 3.0, tgt="both_gy", fx=[
    (0.0, "flames", {"d": 1.6, "at": "ownband", "c": "dark", "c2": "violet", "h": 0.6, "wmul": 4.0, "hmul": 0.4}),
    (0.0, "flames", {"d": 1.6, "at": "oppband", "c": "dark", "c2": "violet", "h": 0.6, "wmul": 4.0, "hmul": 0.4}),
    (0.2, "parts", {"d": 1.6, "at": "ownband", "shape": "card", "c": ["white", "violet"], "n": 5, "from": "area", "area": 2.4, "rise": 0.8, "size": 0.14, "stagger": 0.4, "spin": 6}),
    (0.2, "parts", {"d": 1.6, "at": "oppband", "shape": "card", "c": ["white", "violet"], "n": 5, "from": "area", "area": 2.4, "rise": 0.8, "size": 0.14, "stagger": 0.4, "spin": 6}),
    (0.9, "pillar", {"d": 1.4, "at": "tgt", "c": "violet", "w": 0.4}),
    (1.5, "rays", {"d": 1.4, "at": "board", "c": "white", "r": 2.4, "a": 0.25}),
    (1.6, "parts", {"d": 1.4, "at": "ownband", "shape": "card", "c": ["gold", "white"], "n": 5, "from": "area", "area": 2.4, "rise": -0.4, "size": 0.12, "stagger": 0.4}),
    (1.6, "parts", {"d": 1.4, "at": "oppband", "shape": "card", "c": ["gold", "white"], "n": 5, "from": "area", "area": 2.4, "rise": -0.4, "size": 0.12, "stagger": 0.4}),
], snd=[(0.0, "fire", {"dur": 1.4, "gain": 0.6}), (0.2, "whoosh", {"dur": 0.8, "lo": 300, "hi": 3000}), (0.9, "ghost", {"dur": 1.0, "gain": 0.5}), (1.5, "chime", {"root": 784, "gain": 0.6}), (1.6, "whoosh", {"dur": 0.6}), (1.8, "whoosh", {"dur": 0.6})])

# ===== 罠 ===================================================================================================
card("shift", ["シフトチェンジ"], 2.4, tgt="own_monsters:2", fx=[
    (0.0, "frame", {"d": 2.2, "at": "tgt", "c": "sky"}),
    (0.3, "swap", {"d": 1.8, "c": "sky", "c2": "white"}),
], snd=[(0.0, "zap", {"f0": 600, "f1": 1600}), (0.4, "whoosh", {"dur": 0.5}), (0.8, "chime", {"root": 880, "n": 3, "gain": 0.5})])

card("forcefield", ["フォースフィールド"], 2.6, fx=[
    (0.0, "dome", {"d": 2.4, "at": "own", "c": "cyan", "r": 2.4}),
    (0.0, "rings", {"d": 1.2, "at": "own", "c": "cyan", "n": 3, "r": 2.4}),
    (0.6, "bolts", {"d": 1.6, "at": "own", "c": "cyan", "n": 6, "r0": 1.8, "len": 0.8}),
], snd=[(0.0, "shield", {}), (0.2, "psychic", {"dur": 1.8, "gain": 0.5}), (0.6, "crackle", {"dur": 1.2, "dens": 40, "gain": 0.4})])

card("elf_blessing", ["ホーリー・エルフの祝福", "ホーリーエルフの祝福"], 2.8, fx=[
    (0.0, "rays", {"d": 2.6, "at": "own", "c": "white", "r": 3.0}),
    (0.0, "wings", {"d": 2.4, "kind": "angel", "c": "white", "c2": "sky", "span": 1.2}),
    (0.3, "parts", {"d": 2.4, "at": "ownband", "shape": "twinkle", "c": ["white", "sky", "gold"], "n": 26, "from": "area", "area": 3.0, "rise": 1.0, "size": 0.05, "stagger": 1.2}),
    (0.6, "arrows", {"d": 1.8, "at": "ownband", "c": "lime"}),
], snd=[(0.0, "choir", {"dur": 2.4, "root": 349}), (0.3, "chime", {"root": 1046}), (0.6, "sparkle", {"dur": 1.8})])

card("magical_hats", ["マジカルシルクハット"], 2.8, tgt="own_monsters,own_empty_monster:3", fx=[
    (0.0, "parts", {"d": 1.0, "shape": "star", "c": ["yellow", "white"], "n": 14, "spread": 1.2, "rise": 0.4, "size": 0.05, "stagger": 0.3}),
    (0.3, "icon", {"d": 2.4, "at": "tgt", "name": "hat", "c": "black", "h": "violet", "size": 0.4, "motion": "drop", "halo": True}),
    (1.0, "swap", {"d": 1.6, "c": "violet", "c2": "yellow", "shape": "star"}),
], snd=[(0.0, "bells", {"dur": 0.8, "gain": 0.5}), (0.6, "pop", {"f": 500}), (0.7, "pop", {"f": 600}), (0.8, "pop", {"f": 700}), (1.0, "whoosh", {"dur": 0.5}), (1.4, "whoosh", {"dur": 0.5})])

card("magic_arm_shield", ["マジックアーム・シールド", "マジックアームシールド"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "gears", {"d": 2.4, "c": "silver", "spread": 0.9}),
    (0.3, "shot", {"d": 0.6, "fly": 0.6, "c": "silver", "c2": "white", "size": 0.3, "shape": "hand"}),
    (0.9, "chains", {"d": 1.6, "at": "tgt", "c": "silver", "n": 1}),
    (1.2, "swap", {"d": 1.4, "c": "silver", "c2": "cyan"}),
], snd=[(0.0, "machine", {"dur": 1.6}), (0.3, "whoosh", {"dur": 0.6}), (0.9, "clang", {"pitch": 700}), (1.0, "chains", {"dur": 0.6, "gain": 0.6})])

card("magic_cylinder", ["マジックシリンダー", "魔法の筒"], 3.0, tgt="opp_last_monster", big=0.9, fx=[
    (0.0, "icon", {"d": 2.8, "name": "cylinder", "c": "violet", "h": "gold", "size": 0.5, "dx": -0.7, "fwd": 0.4, "motion": "pop"}),
    (0.1, "icon", {"d": 2.7, "name": "cylinder", "c": "violet", "h": "gold", "size": 0.5, "dx": 0.7, "fwd": 0.4, "motion": "pop"}),
    (0.5, "shot", {"d": 0.5, "fly": 0.5, "to": "src", "from": "board", "c": "orange", "size": 0.2}),
    (1.2, "shot", {"d": 0.6, "fly": 0.6, "to": "oppband", "c": "violet", "c2": "white", "size": 0.25}),
    (1.8, "boom", {"d": 1.0, "at": "oppband", "c": "violet", "r": 1.0}),
    (1.8, "shake", {"d": 0.4, "px": 10}),
], snd=[(0.0, "clang", {"pitch": 900, "gain": 0.6}), (0.5, "whoosh", {"dur": 0.5}), (1.0, "vortex", {"dur": 0.4, "gain": 0.5}), (1.2, "zap", {"f0": 400, "f1": 1800}), (1.8, "boom", {"dur": 1.0, "gain": 0.9})])

card("magic_jammer", ["マジックジャマー", "マジック・ジャマー"], 2.6, tgt="opp_last_st", fx=[
    (0.0, "dome", {"d": 2.4, "at": "tgt", "c": "red", "r": 0.8}),
    (0.3, "slash", {"d": 1.6, "at": "tgt", "c": "red", "n": 2, "gap": 0.0, "len": 1.2, "w": 0.15}),
    (0.6, "parts", {"d": 1.6, "at": "tgt", "shape": "card", "c": ["white", "red"], "n": 4, "spread": 1.4, "rise": 0.5, "size": 0.1, "stagger": 0.1, "spin": 6}),
], snd=[(0.0, "shield", {}), (0.3, "laser", {"f0": 400, "f1": 200, "dur": 0.6}), (0.6, "glass", {"gain": 0.6})])

card("call_of_the_haunted", ["リビングデッドの呼び声"], 4.0, tgt="own_gy", fx=[
    # 墓場からゾンビが蘇る（2026-12-19。緑ではなく灰と不気味な紫）: 盤面が暗い紫に沈む → 対象の墓地に土の割れ目・墓石・
    # 土から突き出る骨ばった腕 → 1.3 秒からゾンビの上半身が這い上がり、紫の目が光る → 墓地から出したカードへ紫の光が移る
    (0.0, "dim", {"d": 4.0, "a": 0.55, "c": "14,8,22"}),
    (0.0, "mist", {"d": 3.8, "at": "tgt", "c": "120,110,140", "area": 2.0, "a": 0.55, "rise": 0.25, "n": 18}),
    (0.0, "mist", {"d": 3.8, "at": "tgt", "c": "110,50,160", "area": 1.4, "a": 0.45, "rise": 0.35, "seed": 7}),
    (0.05, "zombie", {"d": 3.8, "at": "tgt", "size": 1.0, "n": 5, "rise": 1.3}),
    (1.6, "parts", {"d": 2.0, "at": "tgt", "shape": "skull", "c": ["170,160,190", "purple"], "n": 6, "rise": 1.0, "size": 0.07, "stagger": 0.8}),
    (2.6, "swap", {"d": 1.3, "c": "purple", "c2": "170,160,190"}),
], snd=[(0.0, "ghost", {"dur": 3.2}), (0.1, "rumble", {"dur": 1.4, "gain": 0.6}), (0.3, "creak", {}),
        (0.6, "darkpad", {"dur": 3.0, "root": 49, "gain": 0.55}), (1.3, "creak", {}), (1.5, "roar", {"dur": 1.4, "pitch": 55, "rasp": 0.9, "open_": 0.5, "gain": 0.55})])

card("fake_trap", ["偽物の罠", "偽物のワナ"], 2.4, fx=[
    (0.0, "icon", {"d": 1.0, "name": "box", "c": "red", "size": 0.4, "motion": "wobble"}),
    (0.6, "parts", {"d": 1.6, "shape": "star", "c": ["yellow", "pink", "sky", "lime"], "n": 26, "spread": 1.6, "rise": 0.4, "size": 0.05, "stagger": 0.05, "spin": 4}),
    (0.6, "rings", {"d": 0.6, "c": "yellow", "n": 1, "r": 1.2}),
], snd=[(0.0, "clang", {"pitch": 400}), (0.6, "pop", {"f": 600}), (0.65, "bells", {"dur": 0.8, "gain": 0.6}), (0.7, "laugh", {"dur": 0.6, "f": 320, "gain": 0.4})])

card("graverobber", ["墓荒らし"], 4.4, tgt="opp_gy", fx=[
    # 小人（cardfx.js robber）がカードから相手の墓地へ走り、スコップで掘ってカードを掲げ、笑いながら持ち帰る（2026-12-19）
    (0.0, "dim", {"d": 4.4, "a": 0.35}),
    (0.0, "frame", {"d": 2.6, "at": "tgt", "c": "violet"}),
    (0.0, "robber", {"d": 4.3, "size": 0.75, "walk": 1.1, "dig": 2.4}),
    (2.2, "parts", {"d": 1.0, "at": "tgt", "shape": "twinkle", "c": ["violet", "white"], "n": 10, "rise": 0.6, "size": 0.05}),
], snd=[(0.0, "laugh", {"dur": 0.5, "f": 260, "gain": 0.45}), (0.1, "gallop", {"dur": 1.0, "gain": 0.4}),
        (1.15, "stomp", {"gain": 0.4}), (1.4, "stomp", {"gain": 0.4}), (1.65, "stomp", {"gain": 0.4}), (1.9, "stomp", {"gain": 0.4}),
        (2.3, "chime", {"root": 880, "n": 3, "gain": 0.5}), (2.45, "laugh", {"dur": 0.9, "f": 240, "gain": 0.55}), (2.5, "gallop", {"dur": 1.3, "gain": 0.35})])

card("hand_mirror", ["天使の手鏡"], 2.6, fx=[
    (0.0, "icon", {"d": 2.4, "name": "mirror", "c": "gold", "h": "white", "size": 0.5, "fwd": 0.5, "motion": "pop"}),
    (0.3, "rays", {"d": 2.0, "c": "white", "r": 1.8}),
    (0.8, "beam", {"d": 1.4, "c": "gold", "c2": "white", "w": 0.25, "from": 1.0}),
], snd=[(0.0, "chime", {"root": 1319}), (0.3, "shield", {"gain": 0.5}), (0.8, "zap", {"f0": 800, "f1": 2400}), (0.8, "beam", {"dur": 1.2, "base": 330, "gain": 0.5})])

card("skull_dice", ["悪魔のサイコロ"], 4.4, tgt="opp_monsters", dice=True, fx=[
    # 小悪魔が飛んできてサイコロを振る（0.9 秒に投げる。出た目だけ相手のモンスターの攻守が下がる）
    (0.0, "dim", {"d": 4.4, "a": 0.4, "c": "20,0,10"}),
    (0.0, "dicer", {"d": 4.2, "kind": "devil", "size": 0.95, "throw": 0.9}),
    (2.9, "arrows", {"d": 1.4, "at": "tgt", "c": "red", "down": True}),
    (2.9, "mist", {"d": 1.4, "at": "tgt", "c": "darkred", "area": 1.0, "a": 0.5}),
], snd=[(0.0, "laugh", {"dur": 0.7, "f": 170, "gain": 0.5}), (2.85, "laugh", {"dur": 0.9, "f": 150, "gain": 0.6}),
        (2.9, "darkpad", {"dur": 1.4, "root": 52, "gain": 0.5})])

card("negate_attack", ["攻撃の無力化"], 2.6, fx=[
    (0.0, "vortex", {"d": 2.4, "at": "own", "c": "sky", "c2": "white", "r": 1.8, "core": "black", "spin": 5}),
    (0.0, "shot", {"d": 0.6, "fly": 0.6, "from": "board", "to": "own", "c": "orange", "size": 0.2}),
    (0.6, "rings", {"d": 1.2, "at": "own", "c": "sky", "n": 3, "r": 1.6, "r0": 1.6}),
], snd=[(0.0, "vortex", {"dur": 2.0}), (0.6, "zap", {"f0": 2000, "f1": 150, "dur": 0.8, "gain": 0.6})])

card("crush_card_virus", ["死のデッキ破壊ウイルス", "死のデッキ破壊ウィルス"], 3.0, tgt="opp_monsters,opp_deck", big=0.8, fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.5, "c": "10,15,0"}),
    (0.0, "mist", {"d": 2.8, "at": "opp", "c": "50,70,10", "area": 3.6, "a": 0.6}),
    (0.0, "parts", {"d": 2.8, "at": "opp", "shape": "virus", "c": ["toxic", "violet"], "n": 30, "from": "area", "area": 4.0, "rise": 0.2, "size": 0.08, "stagger": 1.4}),
    (0.8, "frame", {"d": 2.0, "at": "tgt", "c": "toxic", "hz": 5}),
    (1.6, "parts", {"d": 1.2, "at": "tgt", "shape": "card", "c": ["white", "toxic"], "n": 3, "spread": 1.0, "rise": -0.3, "size": 0.12, "stagger": 0.1}),
], snd=[(0.0, "swarm", {"dur": 2.6, "f": 110}), (0.0, "slime", {"dur": 2.0, "gain": 0.6}), (0.8, "darkpad", {"dur": 2.0, "root": 49, "gain": 0.6})])

card("eye_of_truth", ["真実の眼"], 2.6, fx=[
    (0.0, "dim", {"d": 2.6, "a": 0.4}),
    (0.0, "icon", {"d": 2.4, "at": "opp", "name": "eye", "c": "gold", "h": "white", "size": 0.9, "motion": "pop"}),
    (0.4, "rays", {"d": 2.0, "at": "opp", "c": "gold", "r": 3.0, "n": 16}),
], snd=[(0.0, "zap", {"f0": 300, "f1": 900}), (0.3, "choir", {"dur": 2.0, "root": 220}), (0.5, "chime", {"root": 880, "gain": 0.5})])

card("dust_tornado", ["砂塵の大竜巻"], 2.8, tgt="opp_last_st", fx=[
    (0.0, "tornado", {"d": 2.6, "at": "tgt", "c": "sand", "c2": "brown", "h": 2.0}),
    (0.0, "mist", {"d": 2.6, "at": "tgt", "c": "sand", "area": 1.6, "a": 0.5}),
    (0.8, "parts", {"d": 1.6, "at": "tgt", "shape": "card", "c": ["white", "sand"], "n": 4, "spread": 1.4, "rise": 1.0, "size": 0.12, "stagger": 0.1, "spin": 8}),
], snd=[(0.0, "wind", {"dur": 2.4}), (0.0, "rumble", {"dur": 1.6, "gain": 0.5}), (0.8, "glass", {"gain": 0.5})])

card("ring_of_destruction", ["破壊輪"], 3.0, tgt="opp_last_monster", big=1.0, fx=[
    (0.0, "icon", {"d": 1.6, "at": "tgt", "name": "wheel", "c": "silver", "h": "red", "size": 0.6, "motion": "pop"}),
    (0.3, "frame", {"d": 1.3, "at": "tgt", "c": "red", "hz": 16}),
    (1.5, "boom", {"d": 1.4, "at": "tgt", "c": "orange", "c2": "yellow", "r": 1.6}),
    (1.5, "flash", {"d": 0.35, "c": "255,180,100", "a": 0.5}),
    (1.5, "shake", {"d": 0.6, "px": 16}),
    (1.7, "parts", {"d": 1.0, "at": "ownband", "shape": "ember", "c": ["orange", "red"], "n": 10, "from": "area", "area": 2.0, "rise": 0.6, "size": 0.06, "stagger": 0.2}),
    (1.7, "parts", {"d": 1.0, "at": "oppband", "shape": "ember", "c": ["orange", "red"], "n": 10, "from": "area", "area": 2.0, "rise": 0.6, "size": 0.06, "stagger": 0.2}),
], snd=[(0.0, "clang", {"pitch": 600}), (0.3, "clock", {"dur": 1.2, "rate": 10, "gain": 0.6}), (1.5, "boom", {"dur": 1.4, "gain": 1.3}), (1.6, "fire", {"dur": 1.0, "gain": 0.5})])

card("mirror_force", ["聖なるバリア －ミラーフォース－", "聖なるバリアミラーフォース", "聖なるバリアーミラーフォース", "聖なるバリア-ミラーフォース-"], 3.2, tgt="opp_monsters", big=1.0, fx=[
    (0.0, "dome", {"d": 3.0, "at": "own", "c": "sky", "c2": "white", "r": 2.6}),
    (0.0, "flash", {"d": 0.25, "c": "220,240,255", "a": 0.4}),
    (0.3, "rings", {"d": 1.0, "at": "own", "c": "white", "n": 2, "r": 2.6, "r0": 2.4}),
    (0.8, "beam", {"d": 1.4, "to": "tgt", "c": "sky", "c2": "white", "w": 0.3, "from": -1.2}),
    (1.3, "boom", {"d": 1.4, "at": "tgt", "c": "sky", "c2": "white", "r": 1.0}),
    (1.3, "shake", {"d": 0.5, "px": 12}),
    (1.3, "parts", {"d": 1.6, "at": "tgt", "shape": "hex", "c": ["white", "sky"], "n": 10, "spread": 1.6, "rise": 0.4, "size": 0.06, "stagger": 0.1, "spin": 5}),
], snd=[(0.0, "shield", {}), (0.0, "glass", {"gain": 0.5}), (0.8, "zap", {"f0": 600, "f1": 2400}), (0.8, "beam", {"dur": 1.4, "base": 294, "gain": 0.7}), (1.3, "boom", {"dur": 1.4, "gain": 1.0}), (1.3, "glass", {"gain": 0.6})])

card("radiance", ["聖なる輝き"], 2.6, tgt="all_monsters", fx=[
    (0.0, "rays", {"d": 2.4, "at": "board", "c": "white", "r": 4.0, "n": 20, "a": 0.25}),
    (0.0, "flash", {"d": 0.3, "c": "255,255,230", "a": 0.4}),
    (0.3, "frame", {"d": 2.0, "at": "tgt", "c": "gold"}),
    (0.3, "parts", {"d": 2.0, "at": "board", "shape": "twinkle", "c": ["white", "gold"], "n": 30, "from": "area", "area": 5.0, "rise": 0.6, "size": 0.05, "stagger": 1.0}),
], snd=[(0.0, "choir", {"dur": 2.2, "root": 392}), (0.0, "chime", {"root": 1568, "gain": 0.5}), (0.3, "sparkle", {"dur": 1.8})])

card("trap_hole", ["落とし穴"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "frame", {"d": 0.6, "at": "tgt", "c": "red", "hz": 20}),
    (0.3, "shake", {"d": 0.5, "px": 6}),
    (0.3, "hole", {"d": 2.4, "at": "tgt", "c": "brown"}),
    (0.8, "rings", {"d": 0.8, "at": "tgt", "c": "sand", "n": 1, "r": 0.8, "r0": 0.6}),
], snd=[(0.0, "clang", {"pitch": 500, "gain": 0.6}), (0.3, "rocks", {"dur": 0.8, "n": 8}), (0.6, "fall", {"dur": 1.6}), (0.4, "laugh", {"dur": 0.6, "f": 280, "gain": 0.3})])

card("blood_price", ["血の代償"], 2.6, fx=[
    (0.0, "dim", {"d": 2.6, "a": 0.4, "c": "25,0,5"}),
    (0.0, "icon", {"d": 2.4, "name": "scale", "c": "blood", "h": "red", "size": 0.5, "motion": "wobble"}),
    (0.3, "parts", {"d": 2.0, "at": "ownband", "shape": "drop", "c": ["blood", "red"], "n": 14, "from": "area", "area": 2.6, "rise": -0.5, "size": 0.06, "stagger": 1.2}),
    (0.6, "circle", {"d": 1.8, "c": "blood", "r": 0.9, "n": 5}),
], snd=[(0.0, "heartbeat", {"n": 2}), (0.3, "drip", {"dur": 1.4}), (0.6, "choir", {"dur": 1.6, "root": 185, "minor": True, "gain": 0.5})])

card("kunai_with_chain", ["鎖付きブーメラン"], 2.8, tgt="opp_last_monster", fx=[
    (0.0, "shot", {"d": 0.7, "fly": 0.7, "c": "silver", "c2": "white", "size": 0.3, "shape": "boomerang", "spin": 18, "arc": 0.5}),
    (0.7, "chains", {"d": 1.6, "at": "tgt", "c": "silver", "n": 2}),
    (0.7, "frame", {"d": 1.6, "at": "tgt", "c": "sky", "hz": 6}),
    (1.4, "shot", {"d": 0.7, "fly": 0.7, "to": "src", "from": "board", "c": "silver", "c2": "white", "size": 0.25, "shape": "boomerang", "spin": 18, "arc": -0.5}),
], snd=[(0.0, "whoosh", {"dur": 0.7, "lo": 400, "hi": 3000}), (0.7, "chains", {"dur": 0.8}), (0.7, "clang", {"pitch": 900, "gain": 0.5}), (1.4, "whoosh", {"dur": 0.7, "lo": 400, "hi": 3000})])

card("spellbinding_circle", ["闇の呪縛"], 3.0, tgt="opp_last_monster", fx=[
    (0.0, "dim", {"d": 3.0, "a": 0.4, "c": "10,0,20"}),
    (0.0, "circle", {"d": 2.8, "at": "tgt", "c": "violet", "r": 0.9, "n": 5, "spin": 1.0}),
    (0.4, "chains", {"d": 2.4, "at": "tgt", "c": "violet", "c2": "purple", "n": 4}),
    (1.0, "arrows", {"d": 1.8, "at": "tgt", "c": "violet", "down": True}),
], snd=[(0.0, "darkpad", {"dur": 2.6, "root": 52}), (0.4, "chains", {"dur": 1.2}), (0.9, "clang", {"pitch": 400, "gain": 0.6}), (1.0, "choir", {"dur": 1.6, "root": 175, "minor": True, "gain": 0.4})])


# ===== バトル（battle.py が使う。カード名では引かない）=========================================================
# atk_<属性>: 攻撃（対象 = 攻撃先のマス）、atkbig_<属性>: レベル 7 以上、atk_<名前>: そのカードだけの攻撃、
# それぞれ <名前>_direct がダイレクトアタック（相手側の端＝ライフの帯へ）。hit = 当たる秒（ここでライフを減らす）
ATTR_COL = {"light": ("gold", "white"), "dark": ("purple", "violet"), "earth": ("sand", "orange"),
            "water": ("blue", "cyan"), "fire": ("fire", "orange"), "wind": ("green", "lime")}


def _direct(fx):
    """攻撃先のマス（tgt）を、相手側の端（oppband）に置き換える。"""
    out = []
    for t, n, prm in fx:
        q = dict(prm)
        if q.get("at") == "tgt":
            q["at"] = "oppband"
        if q.get("to") == "tgt":
            q["to"] = "oppband"
        if q.get("aim") == "tgt":
            q["aim"] = "oppband"
        out.append((t, n, q))
    return out


def attack(fx_id, dur, hit, fx, snd, big=0.8):
    card(fx_id, [], dur, fx=fx, snd=snd, big=big, hit=hit)
    card(fx_id + "_direct", [], dur + 0.4, big=min(1.5, big + 0.3), hit=hit, fx=_direct(fx) + [
        (0.0, "label", {"d": min(hit, 1.2), "at": "board", "text": "ダイレクトアタック！", "size": 0.3, "c": "gold", "fwd": 0}),
        (hit, "flash", {"d": 0.4, "c": "255,80,60", "a": 0.45}),
        (hit, "shake", {"d": 0.6, "px": 18}),
        (hit, "rings", {"d": 1.0, "at": "oppband", "c": "red", "n": 3, "gap": 0.15, "r": 2.6}),
    ], snd=snd + [(hit, "boom", {"dur": 1.2, "f_hi": 90, "gain": 1.1}), (hit + 0.05, "punch", {"gain": 0.9})])


for a, (c, c2) in ATTR_COL.items():
    attack(f"atk_{a}", 1.6, 0.75, [
        (0.0, "aura", {"d": 0.7, "c": c, "r": 0.9, "a": 0.55}),
        (0.05, "slash", {"d": 0.5, "c": c2, "n": 1, "ang": -0.6, "len": 1.2, "w": 0.1}),
        (0.25, "shot", {"d": 0.5, "fly": 0.5, "to": "tgt", "c": c, "c2": c2, "size": 0.3, "arc": 0.12}),
        (0.75, "boom", {"d": 0.8, "at": "tgt", "c": c, "c2": c2, "r": 1.0}),
        (0.75, "slash", {"d": 0.5, "at": "tgt", "c": c2, "n": 2, "len": 1.4, "gap": 0.08}),
        (0.75, "shake", {"d": 0.3, "px": 8}),
    ], [(0.05, "slash", {"gain": 0.6}), (0.25, "whoosh", {"dur": 0.5, "lo": 300, "hi": 2500, "gain": 0.7}),
        (0.75, "boom", {"dur": 0.9, "f_hi": 140, "gain": 0.9}), (0.77, "punch", {"gain": 0.8})])
    attack(f"atkbig_{a}", 2.3, 1.25, [
        (0.0, "dim", {"d": 2.3, "a": 0.4}),
        (0.0, "circle", {"d": 1.4, "c": c, "r": 0.9, "n": 6, "spin": 1.2}),
        (0.2, "orb", {"d": 0.9, "c": c, "c2": c2, "fwd": 0.8, "r": 0.3}),
        (1.05, "beam", {"d": 0.6, "to": "tgt", "c": c, "c2": c2, "w": 0.35, "from": 0.8}),
        (1.25, "boom", {"d": 1.0, "at": "tgt", "c": c, "c2": c2, "r": 1.4}),
        (1.25, "flash", {"d": 0.3, "c": "255,255,255", "a": 0.35}),
        (1.25, "shake", {"d": 0.5, "px": 14}),
    ], [(0.0, "charge", {"dur": 1.0, "f0": 150, "f1": 900, "gain": 0.6}), (1.05, "beam", {"dur": 0.7, "gain": 0.8}),
        (1.25, "boom", {"dur": 1.3, "f_hi": 100, "gain": 1.1})], big=1.0)

# ブルーアイズ: 白い竜が現れて首を引き、口から白い光線（滅びの光）
attack("atk_white_dragon", 3.6, 2.35, [
    (0.0, "dim", {"d": 3.6, "a": 0.55}),
    (0.0, "dragon", {"d": 3.6, "kind": "white", "size": 1.7, "breath": 2.05, "breathDur": 1.0, "aim": "tgt"}),
    (1.3, "orb", {"d": 0.8, "c": "blue", "c2": "ice", "fwd": 1.05, "r": 0.18, "grow": 0.7}),
    (2.05, "beam", {"d": 0.95, "to": "tgt", "c": "blue", "c2": "ice", "w": 0.45, "from": 1.05}),
    (2.35, "boom", {"d": 1.1, "at": "tgt", "c": "blue", "c2": "white", "r": 1.05}),
    (2.35, "rings", {"d": 1.0, "at": "tgt", "c": "ice", "n": 3, "gap": 0.12, "r": 2.2}),
    (2.35, "flash", {"d": 0.3, "c": "200,230,255", "a": 0.3}),
    (2.35, "shake", {"d": 0.7, "px": 18}),
], [(0.0, "rumble", {"dur": 1.2, "gain": 0.6}), (0.2, "whoosh", {"dur": 0.5, "lo": 120, "hi": 800, "gain": 0.6}),
    (0.6, "whoosh", {"dur": 0.5, "lo": 120, "hi": 800, "gain": 0.5}), (0.7, "roar", {"dur": 1.2, "pitch": 95, "rasp": 0.45, "seed": 3}),
    (1.3, "charge", {"dur": 0.75, "f0": 200, "f1": 1600, "gain": 0.7}), (2.05, "beam", {"dur": 1.0, "base": 260, "gain": 1.0}),
    (2.35, "boom", {"dur": 1.3, "f_hi": 120, "gain": 1.2})], big=1.3)

# レッドアイズ: 黒い竜が羽ばたき、口に炎を溜めて黒炎弾を 3 発
attack("atk_red_eyes", 3.4, 2.25, [
    (0.0, "dim", {"d": 3.4, "a": 0.55, "c": "20,0,6"}),
    (0.0, "dragon", {"d": 3.4, "kind": "black", "size": 1.65, "breath": 1.75, "breathDur": 1.0, "aim": "tgt"}),
    (0.3, "parts", {"d": 3.0, "shape": "ember", "c": ["red", "fire", "orange"], "n": 30, "from": "area", "area": 3.0, "rise": 1.4, "life": 1.8, "stagger": 1.6, "size": 0.06}),
    (1.1, "orb", {"d": 0.75, "c": "red", "c2": "fire", "fwd": 1.0, "r": 0.2, "grow": 0.6}),
    (1.75, "shot", {"d": 0.5, "fly": 0.5, "to": "tgt", "start": 0.35, "c": "red", "c2": "orange", "size": 0.32, "arc": 0.1}),
    (1.95, "shot", {"d": 0.45, "fly": 0.45, "to": "tgt", "start": 0.35, "c": "darkred", "c2": "fire", "size": 0.26, "arc": -0.15}),
    (2.25, "boom", {"d": 1.0, "at": "tgt", "c": "red", "c2": "orange", "r": 1.1}),
    (2.25, "flames", {"d": 1.1, "at": "tgt", "c": "darkred", "c2": "orange", "h": 0.7, "wmul": 1.6}),
    (2.25, "flash", {"d": 0.3, "c": "255,80,40", "a": 0.45}),
    (2.25, "shake", {"d": 0.6, "px": 16}),
], [(0.0, "rumble", {"dur": 1.0, "gain": 0.6}), (0.2, "whoosh", {"dur": 0.5, "lo": 120, "hi": 700, "gain": 0.6}),
    (0.55, "roar", {"dur": 1.3, "pitch": 70, "rasp": 0.9, "seed": 5}), (1.1, "fire", {"dur": 0.8, "gain": 0.6}),
    (1.75, "fireball", {"dur": 0.5, "gain": 0.8}), (1.95, "fireball", {"dur": 0.45, "gain": 0.7}),
    (2.25, "boom", {"dur": 1.2, "f_hi": 100, "gain": 1.2}), (2.3, "fire", {"dur": 1.0, "gain": 0.6})], big=1.2)

# アルティメット・ドラゴン: 3 つの首が同時に光線
attack("atk_ultimate", 4.0, 2.7, [
    (0.0, "dim", {"d": 4.0, "a": 0.65}),
    (0.0, "dragon", {"d": 4.0, "kind": "ultimate", "size": 1.75, "breath": 2.35, "breathDur": 1.1, "aim": "tgt"}),
    (1.5, "orb", {"d": 0.85, "c": "blue", "c2": "ice", "fwd": 1.2, "r": 0.16, "grow": 0.7}),
    (2.35, "beam", {"d": 1.05, "to": "tgt", "c": "blue", "c2": "ice", "w": 0.38, "from": 1.2}),
    (2.35, "beam", {"d": 1.05, "to": "tgt", "c": "blue", "c2": "ice", "w": 0.3, "from": 0.95, "ox": -0.7, "ang": 0.3}),
    (2.35, "beam", {"d": 1.05, "to": "tgt", "c": "blue", "c2": "ice", "w": 0.3, "from": 0.95, "ox": 0.7, "ang": -0.3}),
    (2.7, "boom", {"d": 1.2, "at": "tgt", "c": "blue", "c2": "white", "r": 1.35}),
    (2.7, "rings", {"d": 1.1, "at": "tgt", "c": "ice", "n": 4, "gap": 0.1, "r": 2.8}),
    (2.7, "flash", {"d": 0.35, "c": "220,240,255", "a": 0.35}),
    (2.7, "shake", {"d": 0.9, "px": 22}),
], [(0.0, "rumble", {"dur": 1.6, "gain": 0.8}), (0.3, "roar", {"dur": 1.0, "pitch": 100, "rasp": 0.4, "seed": 3, "gain": 0.7}),
    (0.6, "roar", {"dur": 1.0, "pitch": 80, "rasp": 0.5, "seed": 4, "gain": 0.7}), (0.9, "roar", {"dur": 1.2, "pitch": 65, "rasp": 0.6, "seed": 6}),
    (1.5, "charge", {"dur": 0.85, "f0": 150, "f1": 1400, "gain": 0.8}), (2.35, "beam", {"dur": 1.1, "base": 200, "gain": 1.1}),
    (2.7, "boom", {"dur": 1.5, "f_hi": 90, "gain": 1.3})], big=1.5)

# ブラック・マジシャン: 魔法陣 → 杖の先に闇の玉 → 黒魔導の光線
attack("atk_dark_magician", 2.6, 1.55, [
    (0.0, "dim", {"d": 2.6, "a": 0.45, "c": "12,0,28"}),
    (0.0, "circle", {"d": 1.8, "c": "violet", "r": 0.95, "n": 5, "spin": 0.9}),
    (0.3, "orb", {"d": 1.0, "c": "purple", "c2": "violet", "fwd": 0.85, "r": 0.28}),
    (0.7, "slash", {"d": 0.5, "c": "violet", "n": 1, "ang": -0.9, "len": 1.6, "w": 0.1}),
    (1.3, "beam", {"d": 0.7, "to": "tgt", "c": "purple", "c2": "violet", "w": 0.4, "from": 0.85}),
    (1.55, "boom", {"d": 0.9, "at": "tgt", "c": "purple", "c2": "violet", "r": 1.3}),
    (1.55, "vortex", {"d": 0.9, "at": "tgt", "c": "violet", "r": 0.9}),
    (1.55, "shake", {"d": 0.5, "px": 12}),
], [(0.0, "darkpad", {"dur": 1.6, "root": 55}), (0.3, "charge", {"dur": 1.0, "f0": 120, "f1": 900, "gain": 0.6}),
    (1.3, "laser", {"dur": 0.6, "f0": 900, "f1": 200, "gain": 0.7}), (1.55, "boom", {"dur": 1.0, "f_hi": 110, "gain": 1.0})], big=1.0)

# ブラック・マジシャン・ガール: 桃色の魔法の玉とハート・星
attack("atk_dm_girl", 2.2, 1.2, [
    (0.0, "aura", {"d": 1.0, "c": "pink", "r": 0.9, "a": 0.5}),
    (0.0, "parts", {"d": 1.4, "shape": "heart", "c": ["pink", "magenta", "white"], "n": 12, "from": "center", "rise": 0.6, "life": 1.0, "size": 0.07}),
    (0.6, "shot", {"d": 0.6, "fly": 0.6, "to": "tgt", "c": "pink", "c2": "white", "size": 0.3, "shape": "heart", "spin": 6, "arc": 0.25}),
    (1.2, "boom", {"d": 0.9, "at": "tgt", "c": "pink", "c2": "white", "r": 1.1}),
    (1.2, "parts", {"d": 1.0, "at": "tgt", "shape": "star", "c": ["pink", "gold", "white"], "n": 14, "from": "center", "rise": 0.3, "life": 0.9, "size": 0.06}),
    (1.2, "shake", {"d": 0.3, "px": 8}),
], [(0.0, "chime", {"dur": 1.0, "root": 1046}), (0.6, "whoosh", {"dur": 0.6, "lo": 800, "hi": 5000, "gain": 0.6}),
    (1.2, "pop", {"f": 700, "gain": 0.8}), (1.22, "sparkle", {"dur": 0.8, "gain": 0.7}), (1.2, "boom", {"dur": 0.6, "f_hi": 160, "gain": 0.6})])

# 破壊された（バトルで負けた）モンスター: ひびが入って砕ける
card("destroyed", [], 1.6, fx=[
    (0.0, "frame", {"d": 0.5, "c": "red", "hz": 16}),
    (0.0, "crack", {"d": 1.4, "c": "40,30,30", "len": 1.1, "ang": 0.6}),
    (0.15, "crack", {"d": 1.25, "c": "40,30,30", "len": 0.9, "ang": -0.7, "seed": 23}),
    (0.35, "boom", {"d": 0.9, "c": "fire", "c2": "white", "r": 0.8}),
    (0.35, "parts", {"d": 1.1, "shape": "shard", "c": ["silver", "white", "gray"], "n": 16, "from": "center", "spread": 1.3, "rise": -0.2, "life": 0.9, "size": 0.06}),
    (0.4, "label", {"d": 1.2, "text": "破壊", "size": 0.34, "c": "255,120,100", "fwd": 0.0}),
], snd=[(0.0, "clang", {"pitch": 300, "gain": 0.5}), (0.35, "glass", {"dur": 0.9, "gain": 0.9}), (0.35, "boom", {"dur": 0.8, "f_hi": 150, "gain": 0.7})])

# 強化・弱体化（場の効果・装備）: カードが光って数字（engine が label を送る）
card("buff_up", [], 2.0, fx=[
    (0.0, "aura", {"d": 1.9, "c": "gold", "r": 0.9, "a": 0.55}),
    (0.0, "arrows", {"d": 1.8, "c": "gold"}),
    (0.1, "rings", {"d": 0.9, "c": "yellow", "n": 2, "gap": 0.25, "r": 1.0, "r0": 0.4}),
    (0.2, "label", {"d": 1.8, "size": 0.2, "c": "255,230,120"}),
], snd=[(0.0, "chime", {"dur": 1.0, "root": 880, "n": 5, "step": 0.05, "gain": 0.6}), (0.1, "sparkle", {"dur": 0.8, "gain": 0.4})], big=0.4)
card("buff_down", [], 2.0, fx=[
    (0.0, "aura", {"d": 1.9, "c": "purple", "r": 0.9, "a": 0.5}),
    (0.0, "arrows", {"d": 1.8, "c": "violet", "down": True}),
    (0.2, "label", {"d": 1.8, "size": 0.2, "c": "220,170,255"}),
], snd=[(0.0, "darkpad", {"dur": 1.4, "root": 62, "gain": 0.6}), (0.1, "zap", {"dur": 0.4, "f0": 900, "f1": 120, "gain": 0.4})], big=0.4)

OUT.write_text(json.dumps({"cards": CARDS}, ensure_ascii=False, indent=1))
print(f"{len(CARDS)} 件 → {OUT}")
