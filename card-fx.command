#!/bin/zsh
# ダブルクリックで card-fx を起動（プレイ画面がブラウザで開き、プロジェクターにも盤面が映る）。
# 終了はプレイ画面の「終了」ボタン（このウィンドウで Ctrl+C でもよい）。終わるとこのウィンドウも閉じる
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "先に README の「インストール」を行ってください"; read -k 1; exit 1
fi
source .venv/bin/activate
python -m card_fx
# 終わったらこのターミナルの窓を閉じる（シェルが終わった後に閉じるので確認は出ない）
(sleep 1; osascript -e 'tell application "Terminal" to close (every window whose name contains "card-fx.command")') >/dev/null 2>&1 &!
exit 0
