# duel-desk

[日本語](README.md) | English

A DIY duel table. Place a card on the desk, a webcam recognizes it, and a projector plays the effects right on the table.
Built with a projector I already had at home and a webcam that cost about 2,000 yen.

**Video**: https://x.com/tbs_noguchi/status/2138117940927217691

![The projected board, seen from behind the camera](docs/photos/board.jpg)

## What it does

- Recognizes the cards you place and plays effects and sounds for summons, spells, traps, fusions and rituals
- Detects attack / defense position, face-down cards, the graveyard and draws
- Tracks life points, runs battles, rolls dice and flips coins
- Has special effects for individual cards (mostly from the early Yugi, Kaiba and Joey decks)
- Lets you replace music and video with your own files

## Before you start

- **It was made for my own desk.** If your layout or lighting is different, you will need to adjust it. There is no warranty or support
- **No card photos, music or videos are included.** You take photos of your own cards to register them, and bring your own audio (basic sounds, such as summons, are synthesized by the program)
- **It has only been run on a Mac (Apple Silicon).** **Windows support is experimental** and has not been tried on a real table yet. Reports are welcome. Linux is not supported
- **The UI is in Japanese.** The button names you need for setup are translated below

## What you need

| Item | What I used / requirements |
|---|---|
| Mac or Windows PC | Python 3.12 or later (checked with 3.14 on a Mac) |
| Webcam | A 1080p USB camera. I used the [UGREEN FineCam Lite](https://www.amazon.co.jp/dp/B0C76ZD7KV) (about 2,000 yen when I bought it) |
| Projector | One with keystone correction, so the image can be squared up when projected at an angle. I used a [small Philoent projector](https://www.amazon.co.jp/dp/B0F5GQLNWP) (388 g) |
| Google Chrome | Used to display the board. On a Mac, install it in `/Applications`. Microsoft Edge also works on Windows |
| ffmpeg | Only if you want to use the audio of video files (`brew install ffmpeg` / `winget install ffmpeg`) |
| Desk and frame | My desk is 100 cm × 59 cm, with a 100 cm post at each corner to hold the camera and projector |
| (Optional) blackout sheet | Hung on the sides of the frame. I used a [blackout window sheet](https://www.amazon.co.jp/dp/B0D6788GN3) |
| (Optional) white cloth | Laid on the desk as a screen. I used a [100 × 150 cm photo backdrop](https://www.amazon.co.jp/dp/B0CTKK3ZKZ) |

The links only show what I used (they are not affiliate links). Similar models will probably work, but I have not tried any.

## Install

```sh
git clone https://github.com/tsubasa-noguchi/duel-desk.git
cd duel-desk
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m card_fx
```

The play screen (http://127.0.0.1:8765/ ) opens in your browser. After the first time, you can also start it by double-clicking `card-fx.command`.
On the first run, allow your terminal to use the camera.

**Windows (experimental):** install [Python](https://www.python.org/downloads/) 3.12 or later, download this repository, and double-click `card-fx.bat`. Connect the projector as an extended display (Windows key + P).

## Contribute

Each card effect is one folder, so you can add one without touching the app. Requests and "it works on my PC" reports are just as welcome. See [CONTRIBUTING](CONTRIBUTING.md#contributing).

## Placing the camera and projector (the most important part)

If you project from straight above and also film from straight above, light bounces off the card sleeves into the camera and the cards look pure white. If you tilt both from the same side, the reflected light escapes to the opposite side.

![With both overhead, reflected light enters the camera. Tilted from the same side, it escapes to the far side](docs/reflection.en.svg)

This is how they are mounted on my desk.

![Mounting positions of the camera and projector](docs/setup.en.svg)

| Overview | From the side (the desk is on the left) |
|---|---|
| ![Overview](docs/photos/overview.jpg) | ![From the side](docs/photos/side.jpg) |
| **From above, near side** | **Camera mount (bolted to the beam)** |
| ![From above](docs/photos/mount.jpg) | ![Camera mount](docs/photos/camera-bolt.jpg) |

1. Put a 100 cm post at each corner of the desk and build a frame
2. Mount the projector facing down on the top beam on the player's side (centered, **97 cm** above the desk). Tilt it until the image fits the desk, then square it up with keystone correction
3. At the projector's height the camera would be too far away, so add another beam a little lower on the same side and mount the camera there (**74 cm** above the desk, about 13 cm to the right of the projector). Watch the camera image and use a hinge to aim it so the whole desk is in view
4. Place cards all over the board and check that no spot glares white

I did not measure the angles. I set them by watching the projected board and the camera image. As long as the whole desk is in view, the camera angle probably does not need to be exact.

If your dimensions are different, move things little by little: too much tilt distorts the cards, too little lets the reflection in.

## First-time setup

1. On the play screen, press 「プロジェクターに映す」 (*Show on projector*)
2. Go to 「調整」 (*Adjust*) → 「カメラ・校正」 (*Camera / calibration*) and turn on 「マス目をステージ（プロジェクター）に映す」 (*Show the grid on the projector*) and 「マス目でカードを検知する」 (*Detect cards by grid*)
3. With nothing on the board, press 「校正する（自動で位置合わせ）」 (*Calibrate automatically*)
4. Place cards on the grid one at a time. The cropped images collect in the inbox under 「登録」 (*Register*)
5. Remove blurry images, enter the card name, and press 「まとめて登録」 (*Register all*)
6. Register the card back under the name `_back`

When calibration works, the detected grid appears in green over the camera image.

![The desk as the camera sees it, with the detected grid in green](docs/photos/camera-view.jpg)

- Use the official **Japanese** card name to get ATK display and special effects (see `src/card_fx/static/carddb.json` for the supported cards; it also lists English names)
- Registering several images of the same card in different places and orientations makes recognition more stable
- Right after you register the first card, the program re-learns the card size and shows 「準備中」 (*Getting ready*). Keep the desk still for 2–3 seconds before placing the next card
- If the wrong camera is used, change it in 「調整」 (*Adjust*) → 「設定」 (*Settings*)

## Music and video

Files placed in `assets/sounds/` with these names are used automatically (wav, mp3, etc.).

| Name | When it plays |
|---|---|
| `duel_start` | Start of the duel |
| `pinch` | Life points at 3000 or below, or when an ace monster appears |
| `duel_end` | End of the duel (video: `assets/videos/duel_end.mp4`) |
| `summon`, `lp-down`, etc. | Replaces the summon sound, the life point sound, and so on |

If you use commercial music, publishing a recording of it may cause copyright issues.

## How recognition works

1. **Narrow down by type first**: the frame color separates normal, effect, fusion, ritual, spell and trap cards (`card_type.py`)
2. **Weight the artwork**: the artwork counts for 0.67 and the whole card for 0.33 (`recognizer.py`)
3. **Compare edge directions (HOG)**: reflections change color and brightness, but the direction of lines changes little
4. **Look while no effect is playing**: the cell is turned white before the card is cropped (`engine.py`)

In a leave-one-out test on 114 registered images, switching from color and brightness to edge directions raised top-1 accuracy from 92% to 99%. This is not the accuracy during a real duel.

## What's inside

| File | Role |
|---|---|
| `src/card_fx/engine.py` | Core of detection, recognition and effects |
| `src/card_fx/grid.py` | Board alignment and per-cell detection |
| `src/card_fx/recognizer.py` | Card cropping and matching |
| `src/card_fx/battle.py` | Battles |
| `src/card_fx/static/` | Play, adjustment and projector screens |
| `src/card_fx/osdep.py` | Everything that differs between macOS and Windows |
| `effects/` | One folder per card effect ([how to make one](effects/README.en.md)) |
| `scripts/` | Build the card data, check effects, check the camera |

The code was written by AI (Claude Code).

## License and rights

- The code in this repository is under the [MIT License](LICENSE)
- If you share your build in a video or post, a link to this repo or a mention of [@tbs_noguchi](https://x.com/tbs_noguchi) would be much appreciated (optional)
- **This is an unofficial hobby project by an individual.** It is not affiliated with Konami Digital Entertainment or any other Yu-Gi-Oh! rights holder
- "Yu-Gi-Oh!", card names and related rights belong to their respective owners and are not covered by the MIT License
- Card stats are based on the [YGOPRODeck](https://ygoprodeck.com/) and [YGOrganization](https://db.ygorganization.com/) databases
