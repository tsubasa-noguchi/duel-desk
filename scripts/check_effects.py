"""effects/ の演出に書き間違いが無いか調べる（机・カメラ・プロジェクターは要らない）。

  python scripts/check_effects.py            # 全部
  python scripts/check_effects.py my_effect  # 1 つだけ
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from card_fx import cardfx, fxsound  # noqa: E402

KEYS = {"note", "author", "names", "dur", "tgt", "big", "hit", "attack", "tokens", "kills_tokens", "dice", "dice_color",
        "bespoke", "also", "variant", "fx", "snd", "js"}
TARGET = re.compile(r"(own|opp|all|both)_(last_)?(monsters?|st|set|gy|deck|empty_monster)(:\d+)?\Z")
FILES = {"effect.json", "effect.js", "README.md"} | {f"sound{e}" for e in cardfx.SOUND_EXT}
NG_JS = re.compile(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|eval|Function|import|document|window|globalThis|localStorage|"
                   r"navigator|location|top|parent|self|constructor|sendBeacon|setInterval|setTimeout)\b")


def layers() -> set[str]:
    js = (ROOT / "src/card_fx/static/cardfx.js").read_text(encoding="utf-8")
    body = js[js.index("const LAYERS = {"):]
    return set(re.findall(r"^  (\w+)\(g, f", body, re.M))


def strip_js(src: str) -> str:
    """コメントを除く（中の言葉に反応しないように）。"""
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", src, flags=re.S)


def check(folder: Path, known: set[str], ids: set[str]) -> list[str]:
    try:
        d = cardfx.read_effect(folder)
    except (OSError, ValueError) as e:
        return [str(e)]
    bad = [f"知らない項目: {k}" for k in d if k not in KEYS]
    own: set[str] = set()
    if d.get("js"):
        src = strip_js((folder / "effect.js").read_text(encoding="utf-8"))
        own = set(re.findall(r"""\bpart\(\s*["'](\w+)["']""", src))
        if not own:
            bad.append('effect.js に part("名前", …) がありません')
        bad += [f"effect.js で使えない言葉: {w}" for w in sorted({m[1] for m in NG_JS.finditer(src)})]
    for t, name, p in d["fx"]:
        if name not in known | own:
            bad.append(f"fx に知らない部品: {name}")
        if t + p.get("d", 1.0) > d["dur"] + 0.3:
            bad.append(f"fx の {name}（{t} 秒から）が dur より長い")
    if isinstance(d["snd"], list):
        bad += [f"snd に知らない部品: {n}" for _, n, _ in d["snd"] if n not in fxsound.PARTS]
    for r in str(d.get("tgt") or "").split(","):
        if r and not TARGET.match(r.strip()):
            bad.append(f"tgt の書き方が違う: {r}")
    for k in ("attack", "also"):
        if d.get(k) and d[k] not in ids:
            bad.append(f"{k} の演出がありません: {d[k]}")
    tk = d.get("tokens")
    if tk is not None and not (isinstance(tk, dict) and tk.get("name") and tk.get("kind") in ("sheep", "kuriboh")):
        bad.append('tokens は {"name": "羊トークン", "kind": "sheep か kuriboh", "at": 秒} の形にしてください')
    for f in folder.iterdir():
        if f.name not in FILES and not f.name.startswith("."):
            bad.append(f"入れられないファイル: {f.name}（画像・映像は置けません）")
        elif f.stat().st_size > 3_000_000:
            bad.append(f"大きすぎるファイル: {f.name}（3MB まで）")
    return bad


def main() -> int:
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, "reconfigure"):
            st.reconfigure(errors="replace")
    only = set(sys.argv[1:])
    dirs = [f for base in cardfx.DIRS if base.exists() for f in sorted(base.iterdir()) if f.is_dir()]
    known, ids = layers(), {f.name for f in dirs}
    if only - ids:
        print("見つかりません:", ", ".join(sorted(only - ids)))
        return 1
    ng, seen, count = 0, {}, 0
    for f in dirs:
        bad = [] if (f / "effect.json").exists() else ["effect.json がありません"]
        if not bad:
            bad = check(f, known, ids)
        official = ROOT / "effects" in f.parents
        if official and not bad and not cardfx.read_effect(f).get("variant"):
            for n in {cardfx.norm(n) for n in cardfx.read_effect(f)["names"]}:
                if n in seen:
                    bad.append(f"同じカードの演出がもうあります: {seen[n]}（別案として足す時は \"variant\": true と書く）")
                seen[n] = f.name
        if only and f.name not in only:
            continue
        count += 1
        if bad:
            ng += 1
            print(f"✗ {f.relative_to(ROOT).as_posix()}")
            for b in dict.fromkeys(bad):
                print(f"    {b}")
    print(f"{count} 個を調べました。" + (f"直す所があるもの: {ng} 個" if ng else "問題ありません"))
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
