"""演出映像の素材まわり。

映像の再生はブラウザのステージ画面（static/stage.html）が行う（全画面・外部モニター・プロジェクターに出しやすい）。
音は遅延を抑えるため Python 側（SoundBank）で鳴らす: 動画に音声トラックがあれば、起動時に ffmpeg で
wav に抜き出して assets/.cache/ に置き、同じ名前で SoundBank に読み込ませる。ステージ画面の映像はミュート再生。
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}


def extract_audio(videos_dir: Path, cache_dir: Path) -> dict[str, Path]:
    """音声トラックのある動画から wav を抜き出す（動画が新しくなった時だけ作り直す）。{名前: wav}"""
    out: dict[str, Path] = {}
    if not videos_dir.exists():
        return out
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("注意: ffmpeg/ffprobe が無いため、動画の音声は使えません")
        return out
    cache_dir.mkdir(parents=True, exist_ok=True)
    for video in sorted(videos_dir.iterdir()):
        if video.suffix.lower() not in VIDEO_EXTS:
            continue
        wav = cache_dir / f"{video.stem}.wav"
        if wav.exists() and wav.stat().st_mtime >= video.stat().st_mtime:
            out[video.stem] = wav
            continue
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
             "-of", "csv=p=0", str(video)], capture_output=True, text=True)
        if not probe.stdout.strip():
            continue
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "2",
                            "-ar", "48000", str(wav)], capture_output=True, text=True)
        if r.returncode == 0:
            out[video.stem] = wav
        else:
            print(f"注意: {video.name} の音声を取り出せませんでした: {r.stderr.strip()[:200]}")
    return out


def list_videos(videos_dir: Path) -> dict[str, Path]:
    """{名前: パス}。映像そのものはブラウザのステージ画面で再生する。"""
    if not videos_dir.exists():
        return {}
    return {p.stem: p for p in sorted(videos_dir.iterdir()) if p.suffix.lower() in VIDEO_EXTS}
