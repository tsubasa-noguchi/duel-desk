# 参加のしかた

日本語 | [English](#contributing)

個人の趣味のプロジェクトです。小さな参加も大歓迎です。日本語でも英語でも、気軽にどうぞ。

## やりたいことから選ぶ

| やりたいこと | 方法 | コード |
|---|---|---|
| このカードの演出が見たい | Issue の「演出のリクエスト」 | いらない |
| 動いた・動かなかったを伝える（**Windows の報告は特に助かります**） | Issue の「動いた・動かなかった」 | いらない |
| 作った演出を送りたい（Git は使わない） | Issue の「作った演出を送る」に貼る | effect.json だけ |
| 演出を足したい | `effects/cards/` にフォルダを1つ足して、Pull Request | effect.json だけ |
| 不具合を直したい | 小さければ、そのまま Pull Request | Python・JavaScript |
| 大きく変えたい | 先に Issue で相談してください | |

## 演出を送る流れ

1. このリポジトリを Fork する
2. `python scripts/new_effect.py "カードの名前" --author あなたの名前` でひな形を作る
3. `python scripts/preview.py` で見ながら直す（机・カメラ・プロジェクターは要りません）
4. Pull Request を送る。1つの Pull Request に、演出は1つか数個まで

送ると、書き間違いが無いかの確認と、途中の絵の書き出しが自動で走ります。作り方は [effects/README.md](effects/README.md) へ。

- 同じカードの演出がもうあっても大丈夫です。別案として両方残します
- 仕事と家庭の合間に見ているので、返事に時間がかかることがあります

## 守ってほしいこと

- **カードの画像、アニメ・ゲームの映像や音、市販の曲は入れない**（Issue に貼るのも避けてください）
- 送ってもらったものは [MIT ライセンス](LICENSE)で公開されます。**GPL・AGPL など、条件の違うコードやモデルは、そのまま入れられません。** 使いたい時は先に相談してください
- このプロジェクトは非公式で、お金を取る予定はありません

---

# Contributing

This is a one-person hobby project, and small contributions are very welcome, in Japanese or English.

| I want to... | How | Code |
|---|---|---|
| see an effect for a card | Open an issue: "Request an effect" | none |
| report that it works, or does not (**Windows reports help a lot**) | Open an issue: "It works, or it does not" | none |
| send an effect without Git | Open an issue: "Send an effect without Git" | effect.json only |
| add an effect | Add one folder under `effects/cards/` and open a pull request | effect.json only |
| fix a bug | If it is small, just open a pull request | Python, JavaScript |
| make a big change | Please open an issue first | |

1. Fork this repository
2. `python scripts/new_effect.py "Card name" --author your_name`
3. `python scripts/preview.py` and edit until you like it (no table, camera or projector needed)
4. Open a pull request with one or a few effects

Checks run automatically. See [effects/README.en.md](effects/README.en.md) for the details. If a card already has an effect, yours is kept next to it as an alternative. Replies may take a while.

- **No card images, no anime or game footage or audio, no commercial music**, in files or in issues
- Contributions are published under the [MIT License](LICENSE). **Code or models under GPL, AGPL or other terms cannot be added as they are.** Please ask first
- This is an unofficial project, and there is no plan to charge for it
