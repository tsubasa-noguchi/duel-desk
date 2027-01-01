"""新しい演出のひな形を作る。

  python scripts/new_effect.py "ブラック・マジシャン" --author your_name
  python scripts/new_effect.py "Kuriboh" --id my_kuriboh --js   # 自分で絵を描く（effect.js つき）
  python scripts/new_effect.py "カード名" --private              # 自分だけで使う（公開されない assets/effects/ に作る）
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from card_fx import carddb, cardfx  # noqa: E402

JS = """// "my_part" という部品を作る。原点はカードの真ん中、上が相手の側（書き方は effects/README.md）
part("my_part", (g, o) => {
  const r = o.S * 0.5 * Math.sin(Math.PI * o.u);   // o.u は 0→1。だんだん大きくなって、消える
  g.fillStyle = `rgba(${o.color("gold")},0.8)`;
  g.beginPath(); g.arc(0, 0, Math.max(0, r), 0, Math.PI * 2); g.fill();
});
"""


def main() -> int:
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, "reconfigure"):
            st.reconfigure(errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("card", help="カードの名前（日本語・英語）")
    p.add_argument("--id", help="フォルダの名前（半角の小文字・数字・_）。省くと英語名から決める")
    p.add_argument("--author", default="")
    p.add_argument("--js", action="store_true")
    p.add_argument("--private", action="store_true")
    a = p.parse_args()
    db = carddb.get(a.card) or {}
    used = cardfx.special_of(a.card)
    name = a.id or re.sub(r"[^a-z0-9]+", "_", (db.get("en") or a.card).lower().replace("'", "")).strip("_")
    if not a.id and used and name in cardfx.table():
        name += "_2"
    if not cardfx.ID_RE.match(name):
        print("フォルダの名前を --id で決めてください（例: --id my_effect）")
        return 1
    folder = ROOT / ("assets/effects" if a.private else "effects/cards") / name
    if folder.exists() or name in cardfx.table():
        print(f"{name} はもうあります。--id で別の名前にしてください")
        return 1
    names = list(dict.fromkeys(n for n in (db.get("name") or a.card, db.get("en")) if n))
    head = {"author": a.author, "names": names}
    if used and not a.private:
        head["variant"] = True
    rows = [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}," for k, v in head.items()]
    part = '    [0.0, "my_part", {"d": 2.0}],\n' if a.js else ""
    folder.mkdir(parents=True)
    (folder / "effect.json").write_text("{\n" + "\n".join(rows) + '\n  "dur": 2.4,\n  "fx": [\n' + part +
        '    [0.0, "aura", {"d": 2.2, "c": "gold"}],\n    [0.6, "rings", {"d": 1.0, "c": "white", "n": 2}]\n  ],\n'
        '  "snd": [\n    [0.0, "charge", {"gain": 0.5}],\n    [0.6, "sparkle", {"gain": 0.6}]\n  ]\n}\n', encoding="utf-8")
    if a.js:
        (folder / "effect.js").write_text(JS, encoding="utf-8")
    print(f"作りました: {folder.relative_to(ROOT).as_posix()}/")
    if head.get("variant"):
        print(f"このカードには、もう {used} があります。別案として作りました（元の演出はそのまま残ります）")
    print(f"見る:     python scripts/preview.py\n確かめる: python scripts/check_effects.py {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
