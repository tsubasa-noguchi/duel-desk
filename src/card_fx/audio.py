"""低遅延の音声再生。

- 起動時に assets/sounds の音声をすべてデコードしてメモリに載せる
- 出力ストリームは起動時に開きっぱなしにし、コールバック内で自前ミックスする
  （再生のたびにストリームを開く/ファイルを読む、をしない）
- 各再生が実際にスピーカーへ出る推定時刻（DAC 時刻）を記録して遅延計測に使う
- channel を付けて鳴らした音（BGM など）は、stop(channel) で短いフェードアウトをかけて止められる
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

SAMPLE_RATE = 48000
CHANNELS = 2
EXTENSIONS = {".wav", ".flac", ".ogg", ".mp3", ".aiff", ".aif"}


def _to_stream_format(data: np.ndarray, sr: int) -> np.ndarray:
    if sr != SAMPLE_RATE:
        n = int(round(len(data) * SAMPLE_RATE / sr))
        x_old = np.linspace(0, 1, len(data), endpoint=False)
        x_new = np.linspace(0, 1, n, endpoint=False)
        data = np.stack([np.interp(x_new, x_old, data[:, c]) for c in range(data.shape[1])], axis=1)
    if data.shape[1] == 1:
        data = np.repeat(data, CHANNELS, axis=1)
    data = data[:, :CHANNELS].astype(np.float32)
    # 先頭の無音は遅延そのものなので削る
    loud = np.flatnonzero(np.abs(data).max(axis=1) > 1e-3)
    if len(loud):
        data = data[loud[0]:]
    return np.ascontiguousarray(data)


def make_blip() -> np.ndarray:
    """仮の検知音（短い「ピコッ」）。assets/sounds/detect.* が無いときに使う。"""
    t = np.arange(int(SAMPLE_RATE * 0.12)) / SAMPLE_RATE
    freq = np.where(t < 0.04, 1320.0, 1760.0)
    phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    env = np.exp(-t * 30) * np.minimum(1.0, t * SAMPLE_RATE / 48)  # 1ms のアタックでクリック音を防ぐ
    mono = (0.5 * np.sin(phase) * env).astype(np.float32)
    return np.repeat(mono[:, None], CHANNELS, axis=1)


def make_touch_sound() -> np.ndarray:
    """映したボタンを指で押した時の「ポン」。"""
    t = np.arange(int(SAMPLE_RATE * 0.09)) / SAMPLE_RATE
    env = np.exp(-t * 45) * np.minimum(1.0, t * SAMPLE_RATE / 48)
    mono = (0.45 * np.sin(2 * np.pi * 990 * t) * env + 0.15 * np.sin(2 * np.pi * 1980 * t) * env).astype(np.float32)
    return np.repeat(mono[:, None], CHANNELS, axis=1)


def _clack(dur: float, freq: float, rng) -> np.ndarray:
    n = int(SAMPLE_RATE * dur)
    t = np.arange(n) / SAMPLE_RATE
    noise = rng.standard_normal(n)
    noise = noise - np.concatenate([[0], noise[:-1]])   # 高い音寄りの雑音
    return (np.exp(-t * 90) * (0.5 * noise * 0.4 + 0.6 * np.sin(2 * np.pi * freq * t))).astype(np.float32)


def make_dice_sound() -> np.ndarray:
    """サイコロが机を転がる「カラカラ…コトッ」（だんだん間隔が空いて小さくなる）。"""
    rng = np.random.default_rng(3)
    out = np.zeros(int(SAMPLE_RATE * 1.9), np.float32)
    t, gap, amp = 0.0, 0.05, 0.6
    while t < 1.75:
        c = _clack(0.05, 1400 + rng.uniform(-300, 400), rng) * amp
        i = int(t * SAMPLE_RATE)
        out[i:i + len(c)] += c[:len(out) - i]
        t += gap * rng.uniform(0.8, 1.2)
        gap *= 1.18
        amp *= 0.9
    return np.repeat(out[:, None], CHANNELS, axis=1)


def make_coin_sound() -> np.ndarray:
    """コインを弾いて机で回る「チーン…チリチリ」。"""
    rng = np.random.default_rng(5)
    n = int(SAMPLE_RATE * 2.0)
    t = np.arange(n) / SAMPLE_RATE
    ring = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((2630, 0.3), (4120, 0.18), (5890, 0.1))) * np.exp(-t * 2.5)
    out = (0.5 * ring * (t < 0.6)).astype(np.float32)
    tt, gap = 0.9, 0.12   # 机の上で回って止まる
    while tt < 1.9:
        c = _clack(0.04, 3200, rng) * 0.35
        i = int(tt * SAMPLE_RATE)
        out[i:i + len(c)] += c[:n - i]
        tt += gap
        gap *= 0.8
        if gap < 0.015:
            break
    return np.repeat(out[:, None], CHANNELS, axis=1)


def make_summon_sound() -> np.ndarray:
    """カードを出した時の効果音（オリジナル）。置いた瞬間に鳴るので、頭にすぐ強い音を置く。
    「ドンッ」（低い衝撃）＋「シャキーン」（金属的な高音）→ 上がっていくきらめき → 余韻。約1.4秒。"""
    sr = SAMPLE_RATE
    n = int(sr * 1.4)
    t = np.arange(n) / sr
    out = np.zeros(n, np.float32)
    rng = np.random.default_rng(7)
    attack = np.minimum(1.0, t * sr / 24)                     # 0.5ms のアタック（クリック音防止）
    # 低い衝撃: 120Hz→45Hz に落ちる正弦波 + 短いノイズ
    f = 45 + 75 * np.exp(-t * 18)
    out += 0.75 * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 7) * attack
    out += 0.25 * rng.standard_normal(n) * np.exp(-t * 45) * attack
    # 「シャキーン」: 不協和な高い倍音の束（金属っぽさ）が少し揺れながら減衰
    for fr, a, d in [(2637, .16, 4.0), (3520, .12, 4.5), (4699, .09, 5.0), (3951, .07, 6.0), (5274, .05, 6.5)]:
        out += a * np.sin(2 * np.pi * fr * t * (1 + 0.003 * np.sin(2 * np.pi * 7 * t))) * np.exp(-t * d) * attack
    # 上がっていくきらめき（0.08秒〜）: 速いアルペジオ
    notes = [1047, 1319, 1568, 2093, 2637, 3136]
    for i, fr in enumerate(notes):
        st = int(sr * (0.08 + i * 0.055))
        tt = t[: n - st]
        out[st:] += 0.10 * np.sin(2 * np.pi * fr * tt) * np.exp(-tt * 6) * np.minimum(1.0, tt * sr / 48)
    # 空気の「シュワッ」: 高域ノイズのふくらみ
    hiss = np.diff(rng.standard_normal(n + 1)).astype(np.float32)
    out += 0.05 * hiss * np.exp(-((t - 0.25) / 0.18) ** 2)
    out *= np.minimum(1.0, (t[-1] - t) / 0.1)                 # 終わりをなめらかに
    out = np.clip(out * (0.8 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    return np.repeat(out[:, None], CHANNELS, axis=1).astype(np.float32)


def make_draw_sound() -> np.ndarray:
    """カードをドローした時の効果音（オリジナル）。「シュイン ─ キラン」: 上へ抜ける風切り音のあとに、
    高い2音の澄んだきらめき（金属的な倍音＋軽い残響）。約0.9秒。"""
    sr = SAMPLE_RATE
    n = int(sr * 0.9)
    t = np.arange(n) / sr
    rng = np.random.default_rng(7)
    # 風切り「シュイン」: 帯域ノイズの中心を 600→5000Hz へ素早く上げる（2次の共振フィルタ）
    noise = rng.standard_normal(n)
    fc = 600 * (5000 / 600) ** np.clip(t / 0.22, 0, 1)
    r = 0.985
    swoosh = np.zeros(n)
    y1 = y2 = 0.0
    for i in range(int(sr * 0.32)):
        c = 2 * r * np.cos(2 * np.pi * fc[i] / sr)
        y = noise[i] * (1 - r) + c * y1 - r * r * y2
        y2, y1 = y1, y
        swoosh[i] = y
    env = np.minimum(1.0, t / 0.04) * np.exp(-np.maximum(0.0, t - 0.16) * 18)
    out = 6.0 * swoosh * env
    # きらめき「キラン」: 2音（E6 → B6）。少しずらした倍音で金属的に、速く減衰
    for start, f0 in ((0.17, 1318.5), (0.25, 1975.5)):
        tt = np.maximum(0.0, t - start)
        on = (t >= start).astype(float)
        bell = sum(a * np.sin(2 * np.pi * f0 * m * tt) for m, a in ((1.0, 0.5), (2.01, 0.22), (3.98, 0.1)))
        out += 0.55 * on * bell * np.exp(-tt * 7) * np.minimum(1.0, tt / 0.002)
    # 軽い残響（短い遅延を3つ重ねる）
    for d, g in ((0.045, 0.35), (0.083, 0.22), (0.131, 0.14)):
        k = int(sr * d)
        out[k:] += g * out[:-k]
    out *= np.minimum(1.0, (t[-1] - t) / 0.05)
    out = np.clip(out * (0.75 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    return np.repeat(out[:, None], CHANNELS, axis=1).astype(np.float32)


def _lowpass(x: np.ndarray, width: int) -> np.ndarray:
    """簡単なローパス（移動平均を2回）。width サンプルの幅でならす。"""
    k = np.ones(width) / width
    return np.convolve(np.convolve(x, k, mode="same"), k, mode="same")


def _finish_big(left: np.ndarray, right: np.ndarray, drive: float, decay: float, wet: float, seed: int,
                peak: float = 0.85) -> np.ndarray:
    """迫力を出す仕上げ: tanh で軽く歪ませて厚みを出し、左右で別の残響（指数で減衰するノイズを畳み込む）を
    掛けて広がりを出し、最大値をそろえる。融合・儀式の音で使う。"""
    sr = SAMPLE_RATE
    n = len(left)
    m = int(sr * 1.6)
    tt = np.arange(m) / sr
    rng = np.random.default_rng(seed)
    size = 1 << int(np.ceil(np.log2(n + m)))
    outs = []
    for x in (left, right):
        x = np.tanh(drive * x / max(1e-6, float(np.abs(x).max()))) / np.tanh(drive)
        ir = rng.standard_normal(m) * np.exp(-tt / decay) * np.minimum(1.0, tt / 0.012)
        ir = _lowpass(ir, 5)   # 残響の高域を少し丸める
        ir /= np.sqrt(np.sum(ir ** 2))
        y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:n]
        outs.append(x + wet * y)
    out = np.stack(outs, axis=1)
    t = np.arange(n) / sr
    out *= np.minimum(1.0, (t[-1] - t) / 0.15)[:, None]   # 終わりをなめらかに
    out = np.clip(out * (peak / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    if CHANNELS != 2:
        out = np.repeat(out.mean(axis=1, keepdims=True), CHANNELS, axis=1)
    return out.astype(np.float32)


def make_fusion_sound() -> np.ndarray:
    """融合召喚の効果音（オリジナル）。渦を巻いて高まる「ウォンウォン…」（揺れる2つの音が近づいて1つになり、
    左右を回る）に、上がっていく低い唸りと吸い込む風 → 1.1 秒で「ドンッ」（低く落ちる衝撃）＋「パァン」（破裂）＋
    「キィィン」（明るい和音ときらめき）。左右で違う残響。約2.5秒。"""
    sr = SAMPLE_RATE
    n = int(sr * 2.5)
    t = np.arange(n) / sr
    rng = np.random.default_rng(23)
    L = np.zeros(n)
    R = np.zeros(n)
    k = np.clip(t / 1.1, 0, 1)
    pre = (t < 1.1).astype(float)
    swirl_on = (t < 1.2).astype(float) * np.minimum(1.0, t / 0.15) * np.exp(-np.maximum(0.0, t - 1.1) * 30)
    pan = np.sin(2 * np.pi * np.cumsum(1.5 + 4 * k) / sr)   # 渦: 左右を回る（だんだん速く）
    for f_start in (180.0, 330.0):   # 離れた2つの高さが同じ高さへ寄る。音量は渦の回転でうねる
        f = f_start + (247.0 - f_start) * k ** 1.5
        ph = 2 * np.pi * np.cumsum(f) / sr
        wob = 0.6 + 0.4 * np.sin(2 * np.pi * (3 + 9 * k) * t)
        v = 0.22 * swirl_on * wob * (np.sin(ph) + 0.3 * np.sin(2 * ph)) * (0.4 + 0.6 * k)
        L += v * (0.6 + 0.4 * pan)
        R += v * (0.6 - 0.4 * pan)
    rise = 32 + 30 * k ** 2   # 上がっていく低い唸り（32→62Hz）
    sub = 0.5 * pre * k ** 2 * np.sin(2 * np.pi * np.cumsum(rise) / sr) * (0.8 + 0.2 * np.sin(2 * np.pi * (3 + 9 * k) * t))
    L += sub
    R += sub
    hiss = np.diff(rng.standard_normal(n + 1))
    hiss2 = np.diff(rng.standard_normal(n + 1))
    suck = 0.12 * pre * k ** 4   # 吸い込む風（1.1 秒で急に切れる）
    L += suck * hiss * (0.6 - 0.4 * pan)
    R += suck * hiss2 * (0.6 + 0.4 * pan)
    tt = np.maximum(0.0, t - 1.1)
    on = (t >= 1.1).astype(float)
    att = np.minimum(1.0, tt / 0.002)
    f = 30 + 110 * np.exp(-tt * 9)   # 「ドンッ」: 140→30Hz に落ちる
    boom = 1.0 * on * np.sin(2 * np.pi * np.cumsum(f * on) / sr) * np.exp(-tt * 3.5) * att
    crack = 0.6 * on * np.exp(-tt * 28)   # 「パァン」: 破裂のノイズ
    L += boom + crack * hiss
    R += boom + crack * hiss2
    for i, (f0, a) in enumerate(((493.9, 0.3), (622.3, 0.24), (740.0, 0.22), (987.8, 0.22), (1244.5, 0.14), (1975.5, 0.12))):   # B メジャーの和音
        v = a * on * (np.sin(2 * np.pi * f0 * tt) + 0.25 * np.sin(2 * np.pi * f0 * 2.01 * tt)) * np.exp(-tt * 1.8) * np.minimum(1.0, tt / 0.004)
        L += v * (1.1 if i % 2 else 0.9)
        R += v * (0.9 if i % 2 else 1.1)
    for j, f0 in enumerate((2637.0, 3322.4, 3951.1, 4978.0)):   # きらめき（高い音が左右に散る）
        st = 1.1 + j * 0.06
        t2 = np.maximum(0.0, t - st)
        v = 0.08 * (t >= st) * np.sin(2 * np.pi * f0 * t2) * np.exp(-t2 * 5) * np.minimum(1.0, t2 / 0.002)
        L += v * (1.4 if j % 2 else 0.6)
        R += v * (0.6 if j % 2 else 1.4)
    return _finish_big(L, R, drive=1.8, decay=0.45, wet=0.35, seed=41)


def make_ritual_sound() -> np.ndarray:
    """儀式召喚の効果音（オリジナル）。重く暗い: 地の底の唸り（低い2音のうねり＋ゴロゴロという低いノイズ）が高まり、
    炎が灯るたびに低い太鼓「ドン」と鈴、光が集まる「スーッ」→ 1.1 秒で「ズドーン」（とても低く落ちる衝撃）＋
    銅鑼（非整数倍の倍音がうなる）＋重い短調の和音。石の広間のような長い残響。約2.6秒。"""
    sr = SAMPLE_RATE
    n = int(sr * 2.6)
    t = np.arange(n) / sr
    rng = np.random.default_rng(31)
    mono = np.zeros(n)
    k = np.clip(t / 1.1, 0, 1)
    pre = (t < 1.1).astype(float)
    drone_on = np.minimum(1.0, t / 0.3) * np.exp(-np.maximum(0.0, t - 1.1) * 4.0)
    for f0, a in ((36.7, 0.18), (73.4, 0.14), (73.9, 0.14), (110.0, 0.07)):   # 唸り（D1・D2 を少しずらして重ね、うねらせる）
        ph = 2 * np.pi * f0 * t
        mono += a * drone_on * (0.35 + 0.65 * k) * (np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.15 * np.sin(3 * ph))
    rumble = _lowpass(rng.standard_normal(n), 300)   # 地鳴り（とても低いノイズ）
    mono += 6.0 * rumble / max(1e-6, float(np.abs(rumble).max())) * 0.07 * pre * (0.15 + 0.85 * k ** 3)
    for i, f0 in enumerate((293.7, 349.2, 392.0, 440.0, 587.3)):   # ステージの炎が灯る 0.4 秒〜 0.09 秒おき: 低い太鼓と鈴
        st = 0.4 + i * 0.09
        tt = np.maximum(0.0, t - st)
        on = (t >= st).astype(float)
        fd = 45 + 50 * np.exp(-tt * 25)
        mono += 0.25 * on * np.sin(2 * np.pi * np.cumsum(fd * on) / sr) * np.exp(-tt * 9) * np.minimum(1.0, tt / 0.002)
        bell = sum(a * np.sin(2 * np.pi * f0 * m * tt) for m, a in ((1.0, 0.5), (2.76, 0.18), (5.4, 0.07)))
        mono += 0.22 * on * bell * np.exp(-tt * 4) * np.minimum(1.0, tt / 0.002)
    hiss = np.diff(rng.standard_normal(n + 1))
    gather = np.clip((t - 0.7) / 0.4, 0, 1) * pre
    mono += 0.1 * _lowpass(hiss, 3) * gather ** 3   # 光が集まる「スーッ」
    tt = np.maximum(0.0, t - 1.1)
    on = (t >= 1.1).astype(float)
    att = np.minimum(1.0, tt / 0.003)
    f = 24 + 76 * np.exp(-tt * 6)   # 「ズドーン」: 100→24Hz にゆっくり落ちる
    mono += 1.1 * on * np.sin(2 * np.pi * np.cumsum(f * on) / sr) * np.exp(-tt * 2.2) * att
    f2 = 55 + 120 * np.exp(-tt * 18)   # 胴鳴り
    mono += 0.5 * on * np.sin(2 * np.pi * np.cumsum(f2 * on) / sr) * np.exp(-tt * 6) * att
    mono += 0.5 * on * _lowpass(hiss, 4) * np.exp(-tt * 22)   # 暗い破裂音
    for ratio, a, dec in ((1.0, 0.3, 1.3), (2.32, 0.2, 1.8), (3.1, 0.14, 2.2), (4.27, 0.1, 2.8), (5.6, 0.06, 3.5)):   # 銅鑼
        mono += a * on * np.sin(2 * np.pi * 98.0 * ratio * tt * (1 + 0.002 * np.sin(2 * np.pi * 4 * tt))) * np.exp(-tt * dec) * att
    trem = 0.75 + 0.25 * np.sin(2 * np.pi * 5 * tt)
    for f0, a in ((146.8, 0.22), (174.6, 0.18), (220.0, 0.18), (293.7, 0.16), (587.3, 0.08)):   # 低い D マイナーの和音
        mono += a * on * trem * (np.sin(2 * np.pi * f0 * tt) + 0.2 * np.sin(2 * np.pi * f0 * 3.01 * tt)) * np.exp(-tt * 1.6) * np.minimum(1.0, tt / 0.01)
    # 左右はわずかにずらす（右を 7ms 遅らせる）だけ。広がりは残響で出す
    d = int(sr * 0.007)
    right = np.concatenate([np.zeros(d), mono[:-d]])
    return _finish_big(mono, right, drive=2.2, decay=0.65, wet=0.4, seed=57)


def make_pos_sound(attack: bool) -> np.ndarray:
    """表示形式を変えた音（オリジナル、召喚より軽い。約0.8秒）。
    攻撃表示: 剣を抜く「シャキーン」（速い風切り＋高い金属音）。守備表示: 盾を構える「ガシッ・ウォン」（低い打撃＋こもった響き）。"""
    sr = SAMPLE_RATE
    n = int(sr * 0.8)
    t = np.arange(n) / sr
    rng = np.random.default_rng(31 if attack else 37)
    noise = np.diff(rng.standard_normal(n + 1))
    if attack:
        out = 0.5 * noise * np.exp(-((t - 0.06) / 0.04) ** 2)              # 風切り
        tt = np.maximum(0.0, t - 0.08)
        on = (t >= 0.08).astype(float)
        for f0, a in ((2637.0, 0.35), (3951.0, 0.22), (5274.0, 0.12), (1760.0, 0.2)):   # 刃の金属音
            out += a * on * np.sin(2 * np.pi * f0 * tt * (1 + 0.002 * np.sin(2 * np.pi * 7 * tt))) * np.exp(-tt * 6) * np.minimum(1.0, tt / 0.002)
    else:
        f = 90 + 80 * np.exp(-t * 30)                                      # 打撃（下がる低音）
        out = 0.9 * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 9)
        out += 0.35 * noise * np.exp(-t * 60)                              # 当たった瞬間の「ガッ」
        for f0, a in ((220.0, 0.25), (330.0, 0.15), (440.0, 0.08)):       # こもった響き（盾の膜）
            out += a * np.sin(2 * np.pi * f0 * t) * np.exp(-t * 5) * (0.7 + 0.3 * np.sin(2 * np.pi * 6 * t))
    for d, g in ((0.04, 0.3), (0.09, 0.18)):
        k = int(sr * d)
        out[k:] += g * out[:-k]
    out *= np.minimum(1.0, (t[-1] - t) / 0.05)
    out = np.clip(out * (0.7 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    return np.repeat(out[:, None], CHANNELS, axis=1).astype(np.float32)


def make_spell_sound() -> np.ndarray:
    """魔法カードを発動した音（オリジナル、約1.1秒）。「シャラララーン」: 柔らかい立ち上がりの明るい和音の上を、
    鈴のような高い音が速く駆け上がり、少し揺れるきらめきが残る。左右に少し広げる。"""
    sr = SAMPLE_RATE
    n = int(sr * 1.1)
    t = np.arange(n) / sr
    rng = np.random.default_rng(41)
    left = np.zeros(n)
    right = np.zeros(n)
    # 下の明るい和音（C メジャー7）。ゆっくり立ち上がり、ゆらぐ
    for f0, a in ((523.3, 0.22), (659.3, 0.18), (784.0, 0.16), (987.8, 0.12)):
        x = a * np.sin(2 * np.pi * f0 * t * (1 + 0.002 * np.sin(2 * np.pi * 5 * t))) * np.minimum(1.0, t / 0.08) * np.exp(-t * 2.2)
        left += x
        right += x
    # 駆け上がる鈴（金属的な倍音、左右に振り分ける）
    notes = [1568, 1760, 2093, 2349, 2637, 3136, 3520, 4186]
    for i, f0 in enumerate(notes):
        st = 0.02 + i * 0.045
        tt = np.maximum(0.0, t - st)
        on = (t >= st).astype(float)
        bell = sum(a * np.sin(2 * np.pi * f0 * m * tt) for m, a in ((1.0, 0.5), (2.76, 0.15), (5.4, 0.06)))
        x = 0.28 * on * bell * np.exp(-tt * 5) * np.minimum(1.0, tt / 0.002)
        pan = 0.5 + 0.4 * np.sin(i * 1.7)
        left += x * (1 - pan)
        right += x * pan
    # 残るきらめき: 細かく散らばる高い粒
    for _ in range(26):
        st = 0.25 + rng.random() * 0.6
        f0 = 3000 + rng.random() * 4000
        tt = np.maximum(0.0, t - st)
        x = 0.06 * (t >= st) * np.sin(2 * np.pi * f0 * tt) * np.exp(-tt * 18)
        pan = rng.random()
        left += x * (1 - pan)
        right += x * pan
    # 空気の「シャー」（高域ノイズのふくらみ）
    hiss = np.diff(rng.standard_normal(n + 1))
    left += 0.04 * hiss * np.exp(-((t - 0.3) / 0.2) ** 2)
    right += 0.04 * np.roll(hiss, 97) * np.exp(-((t - 0.3) / 0.2) ** 2)
    for d, g in ((0.05, 0.3), (0.11, 0.2), (0.17, 0.12)):   # 軽い残響
        k = int(sr * d)
        left[k:] += g * right[:-k]
        right[k:] += g * left[:-k]
    out = np.stack([left, right], axis=1)
    out *= np.minimum(1.0, (t[-1] - t) / 0.08)[:, None]
    out = np.clip(out * (0.72 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    if CHANNELS != 2:
        out = np.repeat(out.mean(axis=1, keepdims=True), CHANNELS, axis=1)
    return out.astype(np.float32)


def _formant(x: np.ndarray, env_fn, nfft: int = 2048, hop: int = 512) -> np.ndarray:
    """時間で変わるフィルター（短い区間ごとに FFT して env_fn(秒, 周波数の配列) を掛け、重ねて戻す）。"""
    sr = SAMPLE_RATE
    win = np.hanning(nfft)
    out = np.zeros(len(x) + nfft)
    xp = np.concatenate([x, np.zeros(nfft)])
    freqs = np.fft.rfftfreq(nfft, 1 / sr)
    for st in range(0, len(x), hop):
        seg = xp[st:st + nfft] * win
        out[st:st + nfft] += np.fft.irfft(np.fft.rfft(seg) * env_fn((st + nfft / 2) / sr, freqs), nfft) * win
    return out[:len(x)] * (hop / (nfft * 0.375))


def make_dragon_sound() -> np.ndarray:
    """カード別の演出「白き閃光」の音（オリジナル、約 4.4 秒）。迫力:
    0〜0.6 秒 地鳴りが高まり電気がはじける → 0.6 秒 翼が開く風 → 0.75〜2.1 秒 竜の咆哮（低い声の高さが上がって
    下がる、喉のうなりと息、口の開きで響きが変わる） → 2.1〜2.9 秒 光を溜める高まる音 → 2.9 秒 光線の「ドォン」と
    うなり続ける光線、長い残響。"""
    sr = SAMPLE_RATE
    n = int(sr * 4.4)
    t = np.arange(n) / sr
    rng = np.random.default_rng(77)
    L = np.zeros(n)
    R = np.zeros(n)
    hiss = np.diff(rng.standard_normal(n + 1))
    hiss2 = np.diff(rng.standard_normal(n + 1))
    # 地鳴り（0〜0.8 秒で高まり、咆哮の間も低く続く）
    rum = _lowpass(rng.standard_normal(n), 300) * 40
    ramp = np.minimum(1.0, t / 0.6) * np.exp(-np.maximum(0.0, t - 0.8) * 1.2)
    L += 0.35 * rum * ramp
    R += 0.35 * np.roll(rum, 400) * ramp
    # 電気がはじける（細かいノイズの粒、0〜0.7 秒と 2.1〜2.9 秒で多く）
    for _ in range(70):
        st = rng.random() * 0.7 if rng.random() < 0.45 else 2.1 + rng.random() * 0.8
        tt = np.maximum(0.0, t - st)
        v = 0.25 * (t >= st) * np.exp(-tt * 260) * hiss
        pan = rng.random()
        L += v * (1 - pan) * 2
        R += v * pan * 2
    # 翼の風（2 回の大きな「バサッ」）
    for st in (0.55, 0.9):
        env = np.exp(-((t - st - 0.12) / 0.11) ** 2)
        w = _lowpass(hiss, 6) * 3
        L += 0.5 * env * w
        R += 0.5 * env * np.roll(w, 137)
    # 咆哮: 声帯のような脈（高さに揺れ・ばらつき）＋その半分の高さ（低くうなる）＋息のノイズ、喉のうなり（30Hz の揺れ）
    a0, a1 = 0.75, 2.1
    on = ((t >= a0) & (t < a1 + 0.3)).astype(float)
    u = np.clip((t - a0) / (a1 - a0), 0, 1)
    f0 = 85 + 75 * np.sin(np.pi * np.minimum(1.0, u * 1.4)) ** 0.8 - 30 * u ** 2
    f0 = f0 * (1 + 0.04 * np.sin(2 * np.pi * 7 * t) + 0.03 * _lowpass(rng.standard_normal(n), 200) * 15)
    ph = np.cumsum(f0) / sr
    pulse = np.zeros(n)
    for h in range(1, 40):   # のこぎり波に近い倍音
        pulse += np.sin(2 * np.pi * h * ph + rng.random() * 0.3) / h ** 0.9
    pulse += 0.7 * np.sin(np.pi * ph)   # 半分の高さ（怪物らしい低いうなり）
    growl = 1 + 0.5 * np.sin(2 * np.pi * 31 * t)
    env = on * np.minimum(1.0, (t - a0) / 0.08).clip(0, 1) * np.exp(-np.maximum(0.0, t - a1) * 8) * (0.7 + 0.3 * np.sin(np.pi * u))
    src = env * growl * (0.6 * pulse / 6 + 0.5 * hiss * (0.4 + 0.6 * u))

    def mouth(sec, fr):   # 口の開き: 始めは閉じ気味（低い響き）、真ん中で大きく開く
        o = np.clip((sec - a0) / (a1 - a0), 0, 1)
        op = np.sin(np.pi * min(1.0, o * 1.3))
        g = np.zeros_like(fr)
        for fc, bw, a in ((350 + 300 * op, 220, 1.0), (850 + 400 * op, 300, 0.8), (2000 + 500 * op, 500, 0.45), (3300, 800, 0.2)):
            g += a * np.exp(-((fr - fc) / bw) ** 2)
        return g + 0.15 * np.exp(-fr / 300)

    roar = _formant(src, mouth)
    roar = np.tanh(3.0 * roar / max(1e-6, float(np.abs(roar).max())))
    L += 0.9 * roar
    R += 0.9 * np.roll(roar, 90)
    # 光を溜める: 300→1800Hz に上がる音と、上がる唸り
    c0, c1 = 2.1, 2.9
    on = ((t >= c0) & (t < c1)).astype(float)
    k = np.clip((t - c0) / (c1 - c0), 0, 1)
    fc = 300 * 6 ** k
    v = on * k ** 1.5 * (np.sin(2 * np.pi * np.cumsum(fc) / sr) + 0.5 * np.sin(2 * np.pi * np.cumsum(fc * 1.5) / sr))
    L += 0.25 * v
    R += 0.25 * v
    sub = on * k ** 2 * np.sin(2 * np.pi * np.cumsum(40 + 40 * k) / sr)
    L += 0.5 * sub
    R += 0.5 * sub
    # 光線: 「ドォン」（落ちる低音＋破裂）と、うなり続ける光線（明るいノイズ＋高い和音、だんだん消える）
    b0 = 2.9
    tt = np.maximum(0.0, t - b0)
    on = (t >= b0).astype(float)
    att = np.minimum(1.0, tt / 0.003)
    f = 28 + 120 * np.exp(-tt * 7)
    boom = 1.2 * on * np.sin(2 * np.pi * np.cumsum(f * on) / sr) * np.exp(-tt * 2.2) * att
    crack = 0.8 * on * np.exp(-tt * 18)
    beam_env = on * att * np.exp(-tt * 1.4)
    beam = _lowpass(hiss, 2) * 1.2 * beam_env
    tone = sum(a * np.sin(2 * np.pi * f1 * tt * (1 + 0.003 * np.sin(2 * np.pi * 6 * tt))) for f1, a in ((220, 0.3), (330, 0.22), (440, 0.18), (880, 0.1)))
    L += boom + crack * hiss + 0.4 * beam + 0.35 * tone * beam_env
    R += boom + crack * hiss2 + 0.4 * np.roll(beam, 211) + 0.35 * tone * beam_env
    return _finish_big(L, R, drive=2.2, decay=0.7, wet=0.4, seed=79, peak=0.9)


def make_magical_sound() -> np.ndarray:
    """カード別の演出「マジカル・ハート」の音（オリジナル、約 2.0 秒）。かわいく軽い:
    杖の星がハートを描く間、鈴の音がペンタトニックで跳ねながら駆け上がり（0〜0.9 秒、左右を行き来）、
    「キュン」と上がる音（0.95 秒）、ハートが弾ける「ポンッ」（1.2 秒）と、きらきらした粒・明るい和音が残る。"""
    sr = SAMPLE_RATE
    n = int(sr * 2.0)
    t = np.arange(n) / sr
    rng = np.random.default_rng(57)
    left = np.zeros(n)
    right = np.zeros(n)

    def add(x, pan):
        nonlocal left, right
        left += x * (1 - pan)
        right += x * pan

    # 跳ねる鈴（C メジャーのペンタトニック、上がったり少し戻ったりしながら上へ）
    notes = [1047, 1175, 1319, 1175, 1568, 1760, 1568, 2093, 2349, 2637, 2349, 3136, 3520]
    for i, f0 in enumerate(notes):
        st = 0.03 + i * 0.068
        tt = np.maximum(0.0, t - st)
        on = (t >= st).astype(float)
        bell = sum(a * np.sin(2 * np.pi * f0 * m * tt) for m, a in ((1.0, 0.55), (2.0, 0.12), (3.01, 0.07)))
        add(0.3 * on * bell * np.exp(-tt * 9) * np.minimum(1.0, tt / 0.003), 0.5 + 0.38 * np.sin(i * 1.3))
    # 「キュン」: 柔らかい正弦が 0.12 秒で 1 オクターブ上がり、少し揺れて消える
    st = 0.95
    tt = np.maximum(0.0, t - st)
    f = 900 * (1 + np.minimum(1.0, tt / 0.12)) * (1 + 0.015 * np.sin(2 * np.pi * 9 * tt))
    ph = 2 * np.pi * np.cumsum(f) / sr
    kyun = (t >= st) * np.sin(ph) * np.minimum(1.0, tt / 0.01) * np.exp(-np.maximum(0.0, tt - 0.12) * 9)
    add(0.32 * kyun, 0.5)
    # 「ポンッ」: 下がる短い正弦＋小さな破裂
    st = 1.2
    tt = np.maximum(0.0, t - st)
    f = 300 + 700 * np.exp(-tt * 40)
    pon = (t >= st) * np.sin(2 * np.pi * np.cumsum(f * (t >= st)) / sr) * np.exp(-tt * 22)
    click = (t >= st) * rng.standard_normal(n) * np.exp(-tt * 120)
    add(0.55 * pon + 0.08 * click, 0.5)
    # 明るい和音（C6/9 の高め、ふわっと）と、きらきらの粒
    for f0, a in ((1047, 0.08), (1319, 0.07), (1568, 0.06), (1760, 0.05), (2349, 0.04)):
        tt = np.maximum(0.0, t - 1.2)
        x = (t >= 1.2) * a * np.sin(2 * np.pi * f0 * tt) * np.minimum(1.0, tt / 0.05) * np.exp(-tt * 2.2)
        add(x, 0.5)
    for _ in range(34):
        st = 1.22 + rng.random() * 0.65
        f0 = 3500 + rng.random() * 4500
        tt = np.maximum(0.0, t - st)
        add(0.07 * (t >= st) * np.sin(2 * np.pi * f0 * tt) * np.exp(-tt * 25), rng.random())
    for d, g in ((0.06, 0.28), (0.13, 0.18), (0.21, 0.1)):   # 軽い残響
        k = int(sr * d)
        left[k:] += g * right[:-k]
        right[k:] += g * left[:-k]
    out = np.stack([left, right], axis=1)
    out *= np.minimum(1.0, (t[-1] - t) / 0.1)[:, None]
    out = np.clip(out * (0.7 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    if CHANNELS != 2:
        out = np.repeat(out.mean(axis=1, keepdims=True), CHANNELS, axis=1)
    return out.astype(np.float32)


def make_trap_sound() -> np.ndarray:
    """罠カードを発動した音（オリジナル、約1.6秒）。相手をドキッとさせる「シュッ ─ ガシャン！ ジャララ…」:
    0〜0.16 秒 とらばさみが跳ね上がる短い「シュッ」（ステージの歯が閉じる TS 0.16 秒に合わせる）→ 0.16 秒に一度に:
    低い衝撃（音程の落ちるドン）・金属が噛み合う破裂（強いノイズ＋不協和な金属の倍音、長めに鳴り残る）・
    驚かせる不協和な「ジャン！」（半音でぶつかるのこぎり波の和音、すぐ減る）→ 重い鎖がジャラジャラと鳴って減っていく。
    前の音（バネが飛ぶような軽い「ガキン」）は驚きがなかった（2026-12-19）。"""
    sr = SAMPLE_RATE
    n = int(sr * 1.6)
    t = np.arange(n) / sr
    rng = np.random.default_rng(47)
    L = np.zeros(n)
    TS = 0.16
    # シュッ（帯域が上がるノイズ、閉じる直前で切れる）
    m = int(sr * TS)
    tw = np.arange(m) / sr
    nz = rng.standard_normal(m)
    sw = np.zeros(m)
    for fc in (900.0, 1800.0, 3600.0):   # 粗い帯域（上がっていく）: 差分を重ねて高めの音色に
        sw += np.sin(2 * np.pi * np.cumsum(fc * (0.6 + 0.8 * tw / TS)) / sr) * nz
    L[:m] += 0.22 * sw / max(1e-6, np.abs(sw).max()) * (tw / TS) ** 2
    i0 = int(sr * TS)
    u = t[i0:] - TS
    at = np.minimum(1.0, u * sr / 12)
    # ドン: 低い衝撃（140→40 Hz）
    f = 40 + 100 * np.exp(-u * 35)
    L[i0:] += 1.0 * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-u * 7) * at
    # ガシャ: 金属が噛み合う破裂（強いノイズ、高めに寄せる）
    burst = np.diff(rng.standard_normal(len(u) + 1)) + 0.5 * rng.standard_normal(len(u))
    L[i0:] += 0.9 * burst * np.exp(-u * 30) * at
    # ン: 不協和な金属の倍音（長めに鳴り残る、少しうなる）
    for f0, a, d in ((523.0, 0.32, 4.0), (1187.0, 0.3, 5.0), (1877.0, 0.26, 6.5), (2731.0, 0.22, 8.0),
                     (3967.0, 0.16, 10.0), (5213.0, 0.1, 13.0), (787.0, 0.24, 4.5)):
        L[i0:] += a * np.sin(2 * np.pi * f0 * u * (1 + 0.006 * np.sin(2 * np.pi * 17 * u))) * np.exp(-u * d) * at
    # ジャン！: 驚かせる不協和な和音（のこぎり波、半音でぶつかる）
    st = np.zeros(len(u))
    for f0 in (98.0, 103.8, 146.8, 207.7, 311.1, 329.6):
        ph = (f0 * u) % 1.0
        st += (2 * ph - 1)
    L[i0:] += 0.42 * st / 6 * np.exp(-u * 5.5) * at
    # 鎖: 重めの金属の粒が続く（間隔がだんだん空き、小さくなる）
    tt0 = TS + 0.06
    while tt0 < 1.45:
        i = int(tt0 * sr)
        mm = int(sr * 0.04)
        if i + mm >= n:
            break
        tc = np.arange(mm) / sr
        f0 = 1500 + rng.random() * 2200
        click = (np.sin(2 * np.pi * f0 * tc) + 0.7 * np.sin(2 * np.pi * f0 * 1.41 * tc) + 0.4 * np.sin(2 * np.pi * f0 * 2.13 * tc)) * np.exp(-tc * 110)
        click += 0.6 * rng.standard_normal(mm) * np.exp(-tc * 350)
        g = 0.36 * np.exp(-(tt0 - TS) * 2.0) * (0.6 + 0.4 * rng.random())
        L[i:i + mm] += g * click
        tt0 += 0.016 + (tt0 - TS) * 0.05 + rng.random() * 0.022
    # 響き（金属の部屋）: 左右で少し違う遅れ
    R = L.copy()
    for d, g in ((0.031, 0.3), (0.067, 0.2), (0.113, 0.12)):
        k = int(sr * d)
        L[k:] += g * L[:-k]
    for d, g in ((0.037, 0.3), (0.079, 0.2), (0.127, 0.12)):
        k = int(sr * d)
        R[k:] += g * R[:-k]
    out = np.stack([L, R], axis=1)
    out *= np.minimum(1.0, (t[-1] - t) / 0.08)[:, None]
    out = np.tanh(2.2 * out / max(1e-6, float(np.abs(out).max())))   # 歪ませて硬く・大きく
    out = np.clip(out * (0.95 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    if CHANNELS != 2:
        out = np.repeat(out.mean(axis=1, keepdims=True), CHANNELS, axis=1)
    return out.astype(np.float32)


def make_set_sound() -> np.ndarray:
    """カードを裏向きにセットした音（オリジナル、約0.7秒。前は 1.15 秒で長かった）。はっきりデジタルな音: 矩形波・段々に変わる音程・
    ビットを落とした（荒い）音・グリッチ。ステージのセットの演出（stage.html drawSet）に合わせる:
    0 秒 「ジジッ」（荒いノイズ） → 0.06 秒 起動音（音程が階段で上がる矩形波） → 0.18〜0.44 秒 データが流れる
    「ピロピロピロ…」（速い矩形波の乱れ打ち、左右に） → 0.48 秒 走査の「ザッ」で終わる（最後の「ピーン」と、
    縁を一周する音は、縁の演出と一緒に外した）。"""
    sr = SAMPLE_RATE
    n = int(sr * 0.7)
    t = np.arange(n) / sr
    rng = np.random.default_rng(404)
    L = np.zeros(n)
    R = np.zeros(n)

    def crush(x, hold=6, bits=5):
        """サンプルを間引いて（同じ値を hold 回）、段数を落とす: ファミコンのような荒いデジタルの音。"""
        y = np.repeat(x[::hold], hold)[:len(x)]
        q = 2 ** (bits - 1)
        return np.round(y * q) / q

    def sq(freq, tt, duty=0.5):
        ph = np.cumsum(np.broadcast_to(freq, tt.shape) / sr)
        return np.where((ph % 1.0) < duty, 1.0, -1.0)

    def seg(t0, dur):
        on = (t >= t0) & (t < t0 + dur)
        return on, np.where(on, t - t0, 0.0)

    def add(x, p=0.0):
        nonlocal L, R
        L += x * np.sqrt((1 - p) / 2) * 1.41
        R += x * np.sqrt((1 + p) / 2) * 1.41

    # 「ジジッ」: 荒くしたノイズの短い当たり（2 回）
    for t0, g_ in ((0.0, 0.35), (0.035, 0.22)):
        on, tt = seg(t0, 0.025)
        add(crush(rng.standard_normal(n) * 0.6, hold=12, bits=3) * on * g_)
    # 起動音: 音程が階段で 200→1600 Hz に上がる矩形波（15 ms ごと）
    on, tt = seg(0.06, 0.13)
    f = 200 * 2 ** (np.floor(tt / 0.015) * 3 / 8.0)
    add(crush(sq(f, tt, 0.25) * 0.5, hold=4, bits=4) * on * 0.28)
    # データが流れる「ピロピロ…」: 18 ms ごとに音階の中から音を拾う矩形波、だんだん高く、左右交互
    scale = np.array([0, 3, 5, 7, 10, 12, 15, 17, 19, 22, 24])
    t0 = 0.18
    i = 0
    while t0 < 0.44:
        lift = (t0 - 0.18) / 0.26
        st = scale[min(len(scale) - 1, int(rng.integers(0, 6) + lift * 5))]
        fr = 880 * 2 ** (st / 12)
        on, tt = seg(t0, 0.016)
        add(crush(sq(fr, tt, 0.5 if i % 3 else 0.125), hold=3, bits=4) * on * (0.17 + 0.05 * lift), p=0.6 if i % 2 else -0.6)
        t0 += 0.018 if rng.random() > 0.15 else 0.036   # たまに 1 拍抜ける（データっぽく）
        i += 1
    # 走査の「ザッ」: 荒いノイズを高い音で変調、下がっていく
    on, tt = seg(0.48, 0.2)
    mod = sq(3000 - 9000 * tt, tt)
    add(crush(rng.standard_normal(n) * mod * 0.5, hold=5, bits=4) * on * 0.12 * (1 - np.clip(tt / 0.2, 0, 1)))
    out = np.stack([L, R], axis=1)
    out *= np.minimum(1.0, (t[-1] - t) / 0.02)[:, None]
    out = np.clip(out * (0.45 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    if CHANNELS != 2:
        out = np.repeat(out.mean(axis=1, keepdims=True), CHANNELS, axis=1)
    return out.astype(np.float32)


def _old_draw_sound() -> np.ndarray:
    """前のドロー音（「プシュッ」）。比べる用に残す。"""
    sr = SAMPLE_RATE
    n = int(sr * 0.3)
    t = np.arange(n) / sr
    rng = np.random.default_rng(11)
    attack = np.minimum(1.0, t * sr / 24)
    # 「プ」: 低めの短い破裂（下がっていく正弦波）
    f = 140 + 260 * np.exp(-t * 60)
    out = 0.5 * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 55) * attack
    # 「シュッ」: 高域を強めたノイズ。すぐ立ち上がって素早く消える
    noise = rng.standard_normal(n + 2).astype(np.float32)
    hiss = np.diff(noise, 2)                                  # 2回差分 = 高域寄り
    env = np.minimum(1.0, np.maximum(0.0, t - 0.012) / 0.012) * np.exp(-np.maximum(0.0, t - 0.03) * 22)
    out = out + 0.45 * hiss * env
    out *= np.minimum(1.0, (t[-1] - t) / 0.03)
    out = np.clip(out * (0.75 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    return np.repeat(out[:, None], CHANNELS, axis=1).astype(np.float32)


def make_grave_sound() -> np.ndarray:
    """カードが墓地へ送られた時の効果音（オリジナル）。低い鐘の「ゴーン」＋下がっていく風の「ヒュウゥ」。約1.8秒。"""
    sr = SAMPLE_RATE
    n = int(sr * 1.8)
    t = np.arange(n) / sr
    rng = np.random.default_rng(23)
    # 鐘: 少しずれた倍音（非整数倍）をゆっくり減衰させる
    out = np.zeros(n)
    for ratio, amp, dec in ((1.0, 0.55, 1.6), (2.76, 0.25, 2.6), (5.4, 0.12, 4.0), (0.5, 0.3, 1.2)):
        out += amp * np.sin(2 * np.pi * 110 * ratio * t) * np.exp(-t * dec)
    out *= np.minimum(1.0, t / 0.004)
    # 風: ノイズを低い方へ流れる帯域で（簡単な1次ローパスを掛け、カットオフを下げていく）
    noise = rng.standard_normal(n)
    cut = 2400 * np.exp(-t * 1.6) + 200
    a = np.exp(-2 * np.pi * cut / sr)
    wind = np.zeros(n)
    y = 0.0
    for i in range(n):
        y = a[i] * y + (1 - a[i]) * noise[i]
        wind[i] = y
    env = np.minimum(1.0, t / 0.25) * np.exp(-np.maximum(0.0, t - 0.3) * 2.2)
    out += 1.6 * wind * env
    out *= np.minimum(1.0, (t[-1] - t) / 0.05)
    out = np.clip(out * (0.7 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    return np.repeat(out[:, None], CHANNELS, axis=1).astype(np.float32)


def lp_count_duration(delta: int) -> float:
    """LP のカウント（数字が減っていく）時間（秒）。stage.html / index.html の countTo と揃える。"""
    return min(2.0, 0.6 + abs(delta) / 3000)


def fit_count_sound(data: np.ndarray, dur: float, start: float, end: float, period: float) -> np.ndarray:
    """刻みの続く音（ライフのカウントの音など）を、カウントの長さ dur 秒に合わせる。
    頭 [0, start) → 刻み [start, end) を period 秒ずつに切って必要な数だけ → 締め [end, 終わり)。
    刻みが元より少なければ後ろの方の刻みを使い（締めへの流れが自然）、多ければ前の刻みから繰り返して足す。
    つなぎ目は 4 ms ずつ重ねてプチッと鳴らないようにする。"""
    sr = SAMPLE_RATE
    i0, i1, p = int(start * sr), int(end * sr), max(1, int(period * sr))
    units = [data[i:i + p] for i in range(i0, i1 - p + 1, p)]
    if not units:
        return data
    n = max(1, round((dur - start) / period))
    k = len(units)
    seq = units[k - n:] if n <= k else [units[j % k] for j in range(n - k)] + units
    parts = [data[:i0]] + seq + [data[i0 + k * p:]]
    xf = int(0.004 * sr)
    out = parts[0]
    for part in parts[1:]:
        if len(out) > xf and len(part) > xf:
            w = np.linspace(0, 1, xf, dtype=np.float32)[:, None]
            mid = out[-xf:] * (1 - w) + part[:xf] * w
            out = np.concatenate([out[:-xf], mid, part[xf:]])
        else:
            out = np.concatenate([out, part])
    return out.astype(np.float32)


def _note(freq: float, length: float, decay: float, vibrato: float = 0.0) -> np.ndarray:
    """電子音っぽい音符1つ（矩形波寄り: 奇数倍音）。立ち上がりと終わりは短くフェード。"""
    sr = SAMPLE_RATE
    t = np.arange(int(sr * length)) / sr
    f = freq * (1 + vibrato * np.sin(2 * np.pi * 6 * t) * np.minimum(1.0, t / 0.15))
    ph = 2 * np.pi * np.cumsum(f) / sr
    tone = np.sin(ph) + 0.33 * np.sin(3 * ph) + 0.18 * np.sin(5 * ph) + 0.08 * np.sin(7 * ph)
    env = np.minimum(1.0, t * sr / 40) * np.exp(-t * decay) * np.minimum(1.0, (t[-1] - t) / 0.02 + 1e-9)
    return (tone * env).astype(np.float32)


def make_win_sound() -> np.ndarray:
    """決着のファンファーレ（オリジナル）。「ジャン！」→ 駆け上がり → 長い和音。約3.2秒。"""
    sr = SAMPLE_RATE
    out = np.zeros(int(sr * 3.4), np.float32)

    def add(at: float, freq: float, length: float, decay: float, gain: float, vib: float = 0.0):
        x = _note(freq, length, decay, vib) * gain
        i = int(sr * at)
        out[i:i + len(x)] += x[: len(out) - i]
    for f in (392.0, 523.25, 659.25):                  # ジャン！（ソ・ド・ミ）
        add(0.0, f, 0.35, 5, 0.22)
    for i, f in enumerate((523.25, 587.33, 659.25, 783.99, 880.0, 1046.5)):   # 駆け上がり
        add(0.42 + i * 0.075, f, 0.16, 9, 0.16)
    for f in (523.25, 659.25, 783.99, 1046.5):         # 長い和音（ド・ミ・ソ・ド）
        add(0.95, f, 2.4, 1.1, 0.17, vib=0.006)
    add(0.95, 130.81, 2.4, 1.3, 0.35)                  # 低いド
    t = np.arange(len(out)) / sr
    rng = np.random.default_rng(3)
    out += 0.08 * rng.standard_normal(len(out)).astype(np.float32) * np.exp(-np.maximum(0, t - 0.95) * 4) * (t >= 0.95)
    out *= np.minimum(1.0, (t[-1] - t) / 0.2)
    out = np.clip(out * (0.85 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)
    return np.repeat(out[:, None], CHANNELS, axis=1).astype(np.float32)


def make_lp_sound(delta: int, zero: bool = False) -> np.ndarray:
    """ライフ増減の効果音（オリジナル）。カウント中は「テレレレレレ…」と細かく刻み、
    数字が止まったら一拍おいて「ッ テレン」で締める。
    減る: 刻みは少しずつ下がる / 増える: 少しずつ上がる / 0 になった: 締めのあと下がっていく音と「ドーン」"""
    sr = SAMPLE_RATE
    dur = lp_count_duration(delta)
    down = delta < 0
    n = int(sr * dur)
    out = np.zeros(n + int(sr * (1.9 if zero else 0.75)), np.float32)

    def add(at: float, x: np.ndarray, gain: float) -> None:
        i = int(sr * at)
        seg = out[i:i + len(x)]
        seg += gain * x[: len(seg)]

    # 「テレレレレレ…」: 45ms ごとの短い音。最初の「テ」だけ高く強く、あとは2音を行き来して転がる感じに
    step = 0.045
    k = 0
    t = 0.0
    while t < dur - 0.02:
        x = t / dur
        drift = (1 - 0.12 * x) if down else (1 + 0.12 * x)   # だんだん下がる/上がる
        base = 1568 * drift
        f = base * (1.26 if k == 0 else (1.0 if k % 2 else 1.12))
        add(t, _note(f, 0.040, 60), 0.30 if k == 0 else 0.22)
        k += 1
        t += step

    # 「ッ テレン」: 数字が止まってから 70ms あけて、短い「テ」→ 伸ばす「レン」
    end = dur + 0.07
    if down or zero:
        te, ren = 1175, 1568          # 4度上がって締める
    else:
        te, ren = 1568, 2093          # 回復は明るく高めに
    add(end, _note(te, 0.085, 25), 0.30)
    add(end + 0.095, _note(ren, 0.55, 5.5, vibrato=0.006), 0.32)
    add(end + 0.095, _note(ren * 2, 0.35, 9), 0.06)   # きらっとした上の響き

    if zero:   # 0 になった: 「テレン」のあと長く下がっていく音と重い「ドーン」
        at = end + 0.55
        tl = np.arange(int(sr * 1.25)) / sr
        f = 880 * np.exp(-tl * 2.2)
        fall = 0.30 * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-tl * 1.6)
        boom = 0.6 * np.sin(2 * np.pi * 55 * tl) * np.exp(-tl * 3.0)
        tail = (fall + boom) * np.minimum(1.0, tl * sr / 48) * np.minimum(1.0, (tl[-1] - tl) / 0.04)
        add(at, tail.astype(np.float32), 1.0)

    out = np.clip(out * (0.75 / max(1e-6, float(np.abs(out).max()))), -1.0, 1.0)   # 音量をそろえる
    return np.repeat(out[:, None], CHANNELS, axis=1).astype(np.float32)


@dataclass
class PlayRecord:
    name: str
    t_request: float               # play() を呼んだ時刻 (perf_counter)
    t_dac: float | None = None     # 最初のサンプルが DAC に届く推定時刻 (perf_counter)
    done: threading.Event = field(default_factory=threading.Event)


@dataclass
class _Voice:
    data: np.ndarray
    record: PlayRecord
    channel: str | None = None
    gain: float = 1.0
    pos: int = 0
    fade_left: int | None = None   # フェードアウト中なら残りサンプル数
    fade_total: int = 1
    loop: bool = False             # 終わりまで来たら頭に戻って鳴らし続ける（止めるかフェードアウトするまで）
    loop_from: int = 0             # 繰り返す時に戻る位置（サンプル）。前奏は 1 回だけ鳴らして、そこから先を繰り返す


class SoundBank:
    def __init__(self, sounds_dir: Path, blocksize: int = 256, extra: dict[str, Path] | None = None):
        self.sounds: dict[str, np.ndarray] = {}
        self._voices: list[_Voice] = []
        self.muted: set[str] = set()   # 音を出さないチャンネル（鳴らし続けて、戻すと続きから聞こえる）
        self._lock = threading.Lock()
        self.load(sounds_dir, extra)
        self.stream = sd.OutputStream(
            samplerate=SAMPLE_RATE, channels=CHANNELS, dtype="float32",
            blocksize=blocksize, latency="low", callback=self._callback,
        )
        self.stream.start()

    def load(self, sounds_dir: Path, extra: dict[str, Path] | None = None) -> list[str]:
        """sounds_dir の音声をすべて読み込み直す。extra は {名前: パス} で追加分（動画から抜いた音声など）。
        同じ名前は sounds_dir 側を優先する。読めなかったファイル名を返す。"""
        paths = dict(extra or {})
        for path in sorted(sounds_dir.iterdir()) if sounds_dir.exists() else []:
            if path.suffix.lower() in EXTENSIONS:
                paths[path.stem] = path
        sounds, failed = {}, []
        for name, path in paths.items():
            try:
                data, sr = sf.read(path, dtype="float32", always_2d=True)
            except Exception:
                failed.append(path.name)
                continue
            sounds[name] = _to_stream_format(data, sr)
        sounds.setdefault("detect", make_summon_sound())   # カードを出した瞬間の音（assets/sounds/detect.* で差し替え）
        sounds.setdefault("fusion", make_fusion_sound())   # 融合召喚の音（assets/sounds/fusion.* で差し替え）
        sounds.setdefault("ritual", make_ritual_sound())   # 儀式召喚の音（assets/sounds/ritual.* で差し替え）
        sounds.setdefault("pos_atk", make_pos_sound(True))    # 攻撃表示に変えた音（assets/sounds/pos_atk.* で差し替え）
        sounds.setdefault("pos_def", make_pos_sound(False))   # 守備表示に変えた音（assets/sounds/pos_def.*）
        sounds.setdefault("spell", make_spell_sound())     # 魔法カードの発動（assets/sounds/spell.* で差し替え）
        sounds.setdefault("trap", make_trap_sound())       # 罠カードの発動（assets/sounds/trap.* で差し替え）
        sounds.setdefault("set", make_set_sound())         # 裏向きにセット（assets/sounds/set.* で差し替え）
        from .fxsound import render as _fx_render
        if "duel_hit" not in sounds:   # 決着の一撃（雷鳴と大きな爆発 → 神々しい合唱と鐘、きらめき。assets/sounds/duel_hit.* で差し替え）
            sounds["duel_hit"] = _fx_render([[0.0, "thunder", {"dur": 1.6, "gain": 0.9}],
                                             [0.0, "boom", {"dur": 2.2, "f_hi": 120, "f_lo": 24, "crack": 0.9, "gain": 1.0}],
                                             [0.02, "crackle", {"dur": 0.6, "dens": 90, "gain": 0.6}],
                                             [0.25, "whoosh", {"dur": 0.9, "lo": 150, "hi": 2200, "gain": 0.5}],
                                             [0.5, "choir", {"dur": 2.6, "root": 196, "gain": 0.75}],
                                             [0.55, "chime", {"dur": 2.0, "root": 523, "n": 8, "step": 0.07, "gain": 0.55}],
                                             [1.5, "boom", {"dur": 1.4, "f_hi": 170, "f_lo": 45, "crack": 0.5, "seed": 5, "gain": 0.75}],
                                             [1.52, "chime", {"dur": 1.8, "root": 784, "n": 7, "step": 0.05, "seed": 9, "gain": 0.6}],
                                             [1.55, "sparkle", {"dur": 2.2, "n": 40, "gain": 0.5}],
                                             [1.55, "choir", {"dur": 2.6, "root": 262, "gain": 0.6}]], 4.2, seed=31, big=1.0)
        if "deck_set" not in sounds:   # 初期画面でデッキを置いた（光の柱と魔法陣、2.2 秒。assets/sounds/deck_set.* で差し替え）
            sounds["deck_set"] = _fx_render([[0.0, "whoosh", {"dur": 0.5, "lo": 200, "hi": 2600, "gain": 0.7}],
                                             [0.0, "charge", {"dur": 0.55, "f0": 220, "f1": 880, "gain": 0.5}],
                                             [0.5, "boom", {"dur": 1.1, "f_hi": 150, "f_lo": 40, "crack": 0.4, "gain": 0.8}],
                                             [0.52, "chime", {"dur": 1.4, "root": 659, "n": 6, "step": 0.05, "gain": 0.6}],
                                             [0.55, "sparkle", {"dur": 1.3, "n": 26, "gain": 0.45}]], 2.2, seed=21, big=0.5)
        if "st_flash" not in sounds:   # 魔法・罠ゾーンに置いた瞬間の稲妻（バチッ、0.4 秒。assets/sounds/st_flash.* で差し替え）
            from .fxsound import render as _fx_render
            sounds["st_flash"] = _fx_render([[0.0, "crackle", {"dur": 0.35, "gain": 1.0}],
                                             [0.0, "zap", {"dur": 0.28, "f0": 3200.0, "f1": 500.0, "gain": 0.8}]],
                                            0.4, seed=7, big=0.3)
        sounds.setdefault("draw", make_draw_sound())      # デッキからドローした音（assets/sounds/draw.* で差し替え）
        sounds.setdefault("grave", make_grave_sound())     # 墓地へ送られた音（assets/sounds/grave.* で差し替え）
        sounds.setdefault("touch", make_touch_sound())     # 映したボタンを押した音
        sounds.setdefault("dice", make_dice_sound())       # サイコロ（assets/sounds/dice.* で差し替え）
        sounds.setdefault("coin", make_coin_sound())       # コイン（assets/sounds/coin.* で差し替え）
        sounds.setdefault("dragon", make_dragon_sound())   # カード別の演出「白き閃光」（assets/sounds/dragon.*）
        sounds.setdefault("magical", make_magical_sound())  # カード別の演出「マジカル・ハート」（assets/sounds/magical.*）
        with self._lock:
            self.sounds = sounds   # 再生中の音は元の配列を持っているので途切れない
        return failed

    @property
    def output_latency_ms(self) -> float:
        return self.stream.latency * 1000

    def play(self, name: str, channel: str | None = None, gain: float = 1.0,
             fade_ms: float = 150, loop: bool = False, loop_from: float = 0.0) -> PlayRecord:
        """鳴らす。channel を指定すると、そのチャンネルで鳴っている音はフェードアウトして入れ替わる。
        loop: 終わったら頭から繰り返す（ピンチの曲など。止める・入れ替えるまで鳴り続ける）。"""
        record = PlayRecord(name, time.perf_counter())
        with self._lock:
            if channel is not None:
                self._fade_locked(channel, fade_ms)
            data = self.sounds[name]
            lf = min(max(0, int(loop_from * SAMPLE_RATE)), len(data) - 1)
            self._voices.append(_Voice(data, record, channel, gain, loop=loop, loop_from=lf))
        return record

    def play_data(self, name: str, data: np.ndarray, channel: str | None = None) -> PlayRecord:
        """その場で作った音（float32, (n, 2)）を鳴らす。"""
        record = PlayRecord(name, time.perf_counter())
        with self._lock:
            if channel is not None:
                self._fade_locked(channel, 60)
            self._voices.append(_Voice(np.ascontiguousarray(data, np.float32), record, channel))
        return record

    def stop(self, channel: str, fade_ms: float = 300) -> None:
        with self._lock:
            self._fade_locked(channel, fade_ms)

    def _fade_locked(self, channel: str, fade_ms: float) -> None:
        n = max(1, int(SAMPLE_RATE * fade_ms / 1000))
        for v in self._voices:
            if v.channel == channel and v.fade_left is None:
                v.fade_left, v.fade_total = n, n

    def playing(self, channel: str) -> str | None:
        """そのチャンネルで（フェード中でなく）鳴っている音の名前。"""
        with self._lock:
            for v in self._voices:
                if v.channel == channel and v.fade_left is None:
                    return v.record.name
        return None

    def _callback(self, outdata, frames, time_info, status) -> None:
        now = time.perf_counter()
        # ストリーム時計 → perf_counter への換算（このブロックが DAC に届く時刻）
        t_dac = now + (time_info.outputBufferDacTime - time_info.currentTime)
        outdata.fill(0)
        with self._lock:
            voices = self._voices
            alive = []
            for v in voices:
                if v.pos == 0:
                    v.record.t_dac = t_dac
                    v.record.done.set()
                chunk = v.data[v.pos:v.pos + frames]
                if v.loop and len(chunk) < frames:   # 繰り返し: 足りない分は戻る位置から
                    chunk = np.concatenate([chunk, v.data[v.loop_from:v.loop_from + frames - len(chunk)]])
                n = len(chunk)
                if v.channel in self.muted and v.fade_left is None:
                    pass   # ミュート中: 進めるだけ
                elif v.fade_left is not None:
                    n = min(n, v.fade_left)
                    ramp = (v.fade_left - np.arange(n, dtype=np.float32)) / v.fade_total
                    outdata[:n] += chunk[:n] * (ramp * v.gain)[:, None]
                    v.fade_left -= n
                elif v.gain != 1.0:
                    outdata[:n] += chunk * v.gain
                else:
                    outdata[:n] += chunk
                v.pos += n
                if v.loop and v.pos >= len(v.data):
                    v.pos = v.loop_from + (v.pos - len(v.data))
                if v.pos < len(v.data) and v.fade_left != 0:
                    alive.append(v)
            self._voices = alive
        np.clip(outdata, -1.0, 1.0, out=outdata)

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()
