# How to make an effect

[日本語](README.md) | English

One effect is one folder. **Add a folder and you are done. You never touch the app's code.**

```
effects/cards/my_effect/      <- lowercase letters, digits and _
  effect.json                 <- required
  effect.js                   <- only if you want to draw your own shapes
  sound.wav                   <- only if you made your own sound (mp3, ogg, flac also work)
```

Create a starting point with this (add `--js` to draw your own shapes):

```sh
python scripts/new_effect.py "Card name" --author your_name
```

The app picks up a new or edited folder within about a second, without a restart.

## The smallest useful effect

```json
{
  "author": "your_name",
  "names": ["カードの名前", "Card name"],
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

Each row in `fx` is *when* (seconds), *which part*, and *how*. This one makes the card glow, then sets off an explosion on the opponent's side.

| Key | Meaning |
|---|---|
| `names` | Card names. List the Japanese name too, because the app uses it |
| `dur` | Length in seconds. 2 to 4 plays well |
| `tgt` | Target: `opp_last_monster`, `opp_monsters`, `own_empty_monster:4`, and so on |
| `snd` | Sound parts. Ignored if the folder has `sound.wav` |
| `big` | How powerful the sound is (0 to 1.5) |
| `attack` | Effect to use when this monster attacks (a name from `system/`) |
| `variant` | `true` for an alternative to a card that already has an effect. Both are kept |
| `author` | Your name, shown in the gallery |

Common options: `d` length, `c` color (`red`, `gold`, `ice` or `"255,120,20"`), `n` count, `r` size, `at` position (`src` the card, `tgt` the target, `board` the center, `own` / `opp` each side).
The names of all drawing and sound parts are listed in [the Japanese guide](README.md). For details, copy from an existing effect that looks similar.

Examples: [`first_light`](examples/first_light) (shortest), [`ice_shot`](examples/ice_shot) (hits a target), [`rice_cake`](examples/rice_cake) (draws its own shape).

## Drawing your own shapes (effect.js)

`part("name", (g, o) => { ... })` defines a part you can use in `fx`. `g` is a Canvas 2D context, the origin is the position given by `at`, and **up is the opponent's side**. It is flipped automatically for the player on the far side.
`o.t` seconds since start, `o.u` progress from 0 to 1, `o.S` cell size, `o.W` / `o.H` board size, `o.p` options, `o.keep` storage kept between frames, `o.rnd()` randomness, `o.color("gold")` color.
Network access and anything outside the canvas (`fetch`, `document`, `window`...) is not allowed.

## Check it

No table, camera or projector needed.

```sh
python scripts/preview.py                   # opens a gallery and replays when you save a file
python scripts/check_effects.py my_effect   # finds mistakes
python scripts/draw_effects.py my_effect    # draws it in a real browser and looks for errors
```

## Using an AI assistant

> Read effects/README.en.md and make an effect for "Card name" in effects/cards/. Use a similar effect.json as a reference and keep the visuals original. Then run check_effects.py and draw_effects.py.

## Please

- **No card images, no anime or game footage or audio, no commercial music.** Do not trace card art. Only use visuals and sounds you made yourself
- Contributions are published under this repository's [MIT License](../LICENSE)
- Avoid harsh flashing. It is projected large, in a dark room
