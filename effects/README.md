# エフェクトの作り方

日本語 | [English](README.en.md)

1つのカードの演出は、1つのフォルダです。**フォルダを足すだけで、本体のプログラムは触りません。**

```
effects/cards/my_effect/      ← 名前は半角の小文字・数字・_
  effect.json                 ← 必ず要る
  effect.js                   ← 自分で絵を描きたい時だけ
  sound.wav                   ← 自分で作った音を使いたい時だけ（mp3・ogg・flac も可）
```

- `cards/`：カードの演出。**足すのはここ**
- `system/`：攻撃・破壊など、共通の演出
- `examples/`：お手本
- `assets/effects/`：自分の机だけで使う演出（公開されません）。同じカードがあれば、こちらが使われます

ひな形はコマンドで作れます（名前・カード名・別案かどうかを自動で入れます）。

```sh
python scripts/new_effect.py "カードの名前" --author あなたの名前        # 自分で絵も描くなら --js を足す
```

アプリを動かしたままでも、フォルダを置いて1秒ほどで使えるようになります。

## いちばん簡単な形

```json
{
  "author": "あなたの名前",
  "names": ["カードの名前"],
  "dur": 2.0,
  "fx": [
    [0.0, "aura", {"d": 1.8, "c": "gold"}],
    [0.5, "boom", {"d": 1.0, "at": "opp", "c": "fire"}]
  ],
  "snd": [
    [0.5, "boom", {"gain": 0.8}]
  ]
}
```

`fx` は「何秒に・どの部品を・どう出すか」の並びです。上の例は、0秒にカードが金色に光り、0.5秒に相手側で爆発します。

| 項目 | 意味 |
|---|---|
| `names` | カードの名前（表記ゆれは並べて書く） |
| `dur` | 長さ（秒）。2〜4秒くらいが遊びやすい |
| `tgt` | 対象。`opp_last_monster`（相手が最後に出したモンスター）、`opp_monsters`、`own_empty_monster:4` など |
| `snd` | 音の並び。`sound.wav` を置いた時は、そちらを使う |
| `big` | 音の迫力（0〜1.5） |
| `attack` | このモンスターが攻撃する時の演出（`system/` の名前） |
| `tokens` | 盤面に残すトークン `{"name": "羊トークン", "kind": "sheep", "at": 1.0}` |
| `author` | 作った人の名前（図鑑に載る） |
| `variant` | `true` なら別案。同じカードの演出がもうある時に付ける |

部品の引数でよく使うもの：`d` 長さ、`c` 色（`red`・`gold`・`ice` などか `"255,120,20"`）、`n` 数、`r` 大きさ、`at` 置き場所。

- `at`：`src` そのカード（書かない時）、`tgt` 対象、`board` 盤面の真ん中、`own`・`opp` 自分・相手の陣地
- **絵の部品**：dim, flash, shake, aura, rings, rays, parts, flames, bolts, slash, claw, beam, dragon, label, orb, shot, boom, meteor, circle, wings, eyes, vortex, hole, crack, chains, dome, swords, gears, field, spiral, mist, tendrils, streaks, waves, tornado, zone, pull, swap, icon, cards, pillar, arrows, frame, target
- **音の部品**：roar, boom, whoosh, slash, clang, punch, stomp, rumble, rocks, crackle, thunder, fire, fireball, beam, charge, chime, choir, darkpad, zap, sparkle, pop, boing, chirp, water, ice, wind, machine, laser, psychic, swarm, squeak, howl, clock, bells, creak, chains, fall, vortex, heartbeat, slime, notes, fanfare, drums, gallop, ghost, laugh, glass, shield, coins, drip

細かい引数は、似た雰囲気のカードの `effect.json` を見るのが早いです。

## 自分で絵を描く（effect.js）

`part("名前", (g, o) => { … })` と書くと、その名前を `fx` で使えます。お手本は [`examples/rice_cake`](examples/rice_cake)。`effect.json` だけのお手本は、いちばん短い [`first_light`](examples/first_light) と、相手を狙う [`ice_shot`](examples/ice_shot) です。

- `g` は Canvas 2D。原点は置き場所（`at`）、**上が相手側**。上の席の人が出した時は、自動で逆さになります
- `o.t` 始まってからの秒、`o.u` 進み具合（0→1）、`o.S` マスの大きさ、`o.W`・`o.H` 盤面の大きさ、`o.p` 引数、`o.keep` 次のコマまで取っておける入れ物、`o.rnd()` ばらつき、`o.color("gold")` 色
- 通信や、画面のほかの部分を触る命令（`fetch`・`document`・`window` など）は使えません

## 同じカードの別案

もう演出があるカードにも、別の案を足せます。`"variant": true` を付けると、元の演出を残したまま並べて置けます。
使う人は `assets/effects/use.json` に書いて選びます。

```json
{ "ブラック・マジシャン": "dark_magician_2" }
```

## 確かめる

机・カメラ・プロジェクターは要りません。

```sh
python scripts/preview.py                   # 図鑑を開く。ファイルを書き直すと、すぐ再生し直す
python scripts/check_effects.py my_effect   # 書き間違いを調べる
python scripts/draw_effects.py my_effect    # 本物のブラウザで描いて、エラーが出ないか調べる
```

## AI に作ってもらう

Claude Code などにこのフォルダを開かせて、こう頼めます。

> effects/README.md を読んで、「カードの名前」のエフェクトを effects/cards/ に作って。似た演出の effect.json を参考にして、絵はオリジナルにして。できたら check_effects.py と draw_effects.py で確かめて。

## 守ってほしいこと

- **カードの画像、アニメ・ゲームの映像や音、市販の曲は入れない。** カードのイラストをそのまま写した絵も避けてください。絵と音は、自分で作ったものだけにします
- 送ってもらったものは、このリポジトリと同じ [MIT ライセンス](../LICENSE)で公開されます
- 激しい点滅は避けてください（暗い部屋の机に、大きく映ります）
