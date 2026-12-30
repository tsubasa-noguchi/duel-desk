"""カード別の演出の音（すべてオリジナルの合成音）。

cardfx.json の各カードの "snd": [[開始秒, 部品名, {引数}], ...] を重ねて 1 つの音にする（render）。
部品はどれも (サンプル数, 2) の float64 を返す（左右）。最後に軽い歪み・残響で仕上げる（audio._finish_big）。
音を差し替えたい時は assets/sounds/cfx_<演出の名前>.wav を置く。
"""
from __future__ import annotations

import numpy as np

from .audio import SAMPLE_RATE, _finish_big, _formant, _lowpass

SR = SAMPLE_RATE


def _t(dur: float) -> np.ndarray:
    return np.arange(int(SR * dur)) / SR


def _st(x: np.ndarray, pan: float = 0.5, width: int = 0) -> np.ndarray:
    """モノラル → 左右（pan 0 = 左、1 = 右。width サンプルだけ右をずらして広げる）。"""
    r = np.roll(x, width) if width else x
    return np.stack([x * (1 - pan) * 2 ** 0.5, r * pan * 2 ** 0.5], axis=1) * 0.75


def _mix(*parts) -> np.ndarray:
    """長さの違う (n, 2) を頭そろえで足す。"""
    n = max(len(p) for p in parts)
    out = np.zeros((n, 2))
    for p in parts:
        out[:len(p)] += p
    return out


def _noise(n: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(n)


def _env(t: np.ndarray, a: float, d: float) -> np.ndarray:
    """立ち上がり a 秒、そのあと d の速さで減る。"""
    return np.minimum(1.0, t / max(a, 1e-4)) * np.exp(-np.maximum(0.0, t - a) * d)


def _bp(x: np.ndarray, fc, bw) -> np.ndarray:
    """帯域を通す（FFT で一度に。fc・bw は Hz、固定）。"""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(X * np.exp(-((f - fc) / bw) ** 2), len(x))


def _sweep(t: np.ndarray, f0: float, f1: float, curve: float = 1.0) -> np.ndarray:
    k = np.clip(t / max(t[-1], 1e-6), 0, 1) ** curve
    return np.sin(2 * np.pi * np.cumsum(f0 * (f1 / f0) ** k) / SR)


# ---- 部品 ---------------------------------------------------------------------------------
def roar(dur=1.4, pitch=85.0, rasp=0.5, seed=1, open_=1.0, **_):
    """竜・獣の咆哮。pitch: 声の高さ（低いほど大きな生き物）、rasp: かすれ（息のノイズ）。"""
    t = _t(dur)
    n = len(t)
    rng = np.random.default_rng(seed)
    u = t / dur
    f0 = pitch * (1 + 0.9 * np.sin(np.pi * np.minimum(1.0, u * 1.4)) ** 0.8 - 0.35 * u ** 2)
    f0 = f0 * (1 + 0.04 * np.sin(2 * np.pi * 7 * t) + 0.5 * _lowpass(rng.standard_normal(n), 200))
    ph = np.cumsum(f0) / SR
    pulse = sum(np.sin(2 * np.pi * h * ph + rng.random() * 0.3) / h ** 0.9 for h in range(1, 36))
    pulse = pulse + 0.7 * np.sin(np.pi * ph)
    hiss = np.diff(rng.standard_normal(n + 1))
    env = np.minimum(1.0, t / 0.07) * np.exp(-np.maximum(0.0, t - dur * 0.8) * 10) * (0.7 + 0.3 * np.sin(np.pi * u))
    src = env * (1 + 0.5 * np.sin(2 * np.pi * 31 * t)) * (0.6 * pulse / 6 + rasp * hiss * (0.4 + 0.6 * u))

    def mouth(sec, fr):
        op = open_ * np.sin(np.pi * min(1.0, sec / dur * 1.3))
        g = sum(a * np.exp(-((fr - fc) / bw) ** 2) for fc, bw, a in (
            (pitch * 4 + 300 * op, 220, 1.0), (pitch * 10 + 400 * op, 300, 0.8), (2000 + 500 * op, 500, 0.45)))
        return g + 0.15 * np.exp(-fr / 300)

    y = _formant(src, mouth)
    y = np.tanh(3.0 * y / max(1e-6, float(np.abs(y).max())))
    return _st(y, 0.5, 90)


def boom(dur=1.6, f_hi=130.0, f_lo=28.0, crack=0.7, seed=2, **_):
    """爆発・衝撃の「ドォン」。"""
    t = _t(dur)
    f = f_lo + (f_hi - f_lo) * np.exp(-t * 7)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.4) * np.minimum(1.0, t / 0.003)
    nz = _noise(len(t), seed)
    x = x + crack * nz * np.exp(-t * 16) + 0.35 * _lowpass(nz, 30) * 6 * np.exp(-t * 3)
    return _st(x, 0.5, 120)


def whoosh(dur=0.6, lo=300.0, hi=3000.0, seed=3, pan0=0.2, pan1=0.8, **_):
    """風を切る「シュッ」（帯域が上がって下がるノイズ、左右へ流れる）。"""
    t = _t(dur)
    nz = np.diff(_noise(len(t) + 1, seed))
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 2
    x = (_lowpass(nz, 3) * 0.6 + nz * 0.4) * env
    x = _bp(x, (lo + hi) / 2, (hi - lo) / 2)
    pan = pan0 + (pan1 - pan0) * t / dur
    return np.stack([x * (1 - pan), x * pan], axis=1) * 2.2


def slash(dur=0.5, pitch=3200.0, seed=4, **_):
    """刃の「シャキン」: 短い風切り＋金属の響き。"""
    t = _t(dur)
    w = whoosh(0.18, 1500, 7000, seed)
    out = np.zeros((len(t), 2))
    out[:len(w)] += w
    ring = sum(a * np.sin(2 * np.pi * pitch * m * t) for m, a in ((1, 0.5), (1.51, 0.3), (2.76, 0.2)))
    k = int(0.1 * SR)
    tail = np.zeros(len(t))
    tail[k:] = ring[:len(t) - k] * np.exp(-t[:len(t) - k] * 9) * 0.5
    return out + _st(tail, 0.55, 40)


def clang(dur=0.9, pitch=900.0, seed=5, **_):
    """金属がぶつかる「ガキン」。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    x = sum(a * np.sin(2 * np.pi * pitch * m * t + rng.random()) * np.exp(-t * d)
            for m, a, d in ((1, 0.5, 5), (2.32, 0.35, 7), (3.9, 0.25, 9), (5.6, 0.18, 12)))
    x = x + 0.6 * _noise(len(t), seed) * np.exp(-t * 60)
    return _st(x, 0.5, 30)


def punch(dur=0.35, seed=6, **_):
    """打撃の「ドスッ」。"""
    t = _t(dur)
    f = 60 + 140 * np.exp(-t * 30)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 14) + 0.5 * _lowpass(_noise(len(t), seed), 8) * 3 * np.exp(-t * 40)
    return _st(x, 0.5)


def stomp(dur=0.8, seed=7, **_):
    """地響きの「ズシン」。"""
    t = _t(dur)
    f = 35 + 60 * np.exp(-t * 12)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4) + 0.3 * _lowpass(_noise(len(t), seed), 60) * 8 * np.exp(-t * 5)
    return _st(x, 0.5, 200)


def rumble(dur=1.5, seed=8, **_):
    """地鳴り（高まって消える）。"""
    t = _t(dur)
    x = _lowpass(_noise(len(t), seed), 300) * 40 * np.sin(np.pi * t / dur)
    return _st(x, 0.5, 400)


def rocks(dur=1.0, n=14, seed=9, **_):
    """岩が崩れる・転がる（低めの打撃の粒）。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    out = np.zeros((len(t), 2))
    for _ in range(n):
        st = rng.random() * dur * 0.8
        k = int(st * SR)
        p = punch(0.25, seed=int(rng.integers(1e6)))
        p *= 0.3 + 0.7 * rng.random()
        pan = rng.random()
        m = min(len(p), len(t) - k)
        out[k:k + m, 0] += p[:m, 0] * (1 - pan) * 2
        out[k:k + m, 1] += p[:m, 1] * pan * 2
    return out


def crackle(dur=0.8, dens=60, seed=10, **_):
    """電気がはじける・炎がパチパチ（短いノイズの粒）。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    hiss = np.diff(_noise(len(t) + 1, seed))
    out = np.zeros((len(t), 2))
    for _ in range(int(dens * dur)):
        st = rng.random() * dur
        tt = np.maximum(0.0, t - st)
        v = (t >= st) * np.exp(-tt * 300) * hiss
        pan = rng.random()
        out[:, 0] += v * (1 - pan)
        out[:, 1] += v * pan
    return out * 1.6


def thunder(dur=1.6, seed=11, **_):
    """雷の「バリバリ…ゴロゴロ」。"""
    t = _t(dur)
    c = crackle(0.35, 200, seed)
    out = np.zeros((len(t), 2))
    out[:len(c)] += c * 1.5
    out += boom(dur, 90, 25, 0.9, seed) * 0.8
    out += rumble(dur, seed) * 0.6
    return out


def fire(dur=1.2, seed=12, **_):
    """燃え上がる炎の「ゴォォ」（低めのノイズ＋パチパチ）。"""
    t = _t(dur)
    nz = _noise(len(t), seed)
    x = _lowpass(nz, 12) * 4 * np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 0.7 * (1 + 0.3 * np.sin(2 * np.pi * 6 * t))
    return _mix(_st(x, 0.5, 150), crackle(dur, 30, seed) * 0.5)


def fireball(dur=1.0, seed=13, **_):
    """火の玉が飛んでいく「ゴォッ」（風切り＋炎）。"""
    return _mix(whoosh(dur, 150, 1200, seed, 0.3, 0.7) * 1.2, fire(dur, seed) * 0.6)


def beam(dur=1.4, base=220.0, seed=14, **_):
    """光線のうなり（明るいノイズ＋和音、だんだん消える）。"""
    t = _t(dur)
    env = np.minimum(1.0, t / 0.01) * np.exp(-t * 1.4)
    nz = _lowpass(np.diff(_noise(len(t) + 1, seed)), 2) * 1.2
    tone = sum(a * np.sin(2 * np.pi * base * m * t * (1 + 0.003 * np.sin(2 * np.pi * 6 * t)))
               for m, a in ((1, 0.3), (1.5, 0.22), (2, 0.18), (4, 0.1)))
    return _st((0.5 * nz + 0.5 * tone) * env, 0.5, 211)


def charge(dur=0.8, f0=300.0, f1=1800.0, **_):
    """力を溜める、上がっていく音。"""
    t = _t(dur)
    k = t / dur
    x = k ** 1.5 * (_sweep(t, f0, f1) + 0.5 * _sweep(t, f0 * 1.5, f1 * 1.5)) * 0.35
    x = x + 0.5 * k ** 2 * _sweep(t, 40, 80)
    return _st(x, 0.5)


def chime(dur=1.4, root=784.0, n=6, step=0.06, seed=15, **_):
    """明るい鈴が駆け上がる（ペンタトニック）。"""
    t = _t(dur)
    scale = [1, 9 / 8, 5 / 4, 3 / 2, 5 / 3, 2, 9 / 4, 5 / 2, 3, 10 / 3, 4]
    out = np.zeros((len(t), 2))
    for i in range(n):
        st = i * step
        tt = np.maximum(0.0, t - st)
        f0 = root * scale[i % len(scale)]
        x = (t >= st) * sum(a * np.sin(2 * np.pi * f0 * m * tt) for m, a in ((1, 0.5), (2.76, 0.12))) * np.exp(-tt * 5)
        pan = 0.5 + 0.4 * np.sin(i * 1.7)
        out[:, 0] += x * (1 - pan) * 1.4
        out[:, 1] += x * pan * 1.4
    return out


def choir(dur=1.8, root=220.0, minor=False, **_):
    """声のような和音（神々しい・暗い）。"""
    t = _t(dur)
    third = 1.2 if minor else 1.26
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 0.8
    x = np.zeros(len(t))
    for m in (1, third, 1.5, 2, 2 * third):
        ph = 2 * np.pi * root * m * t * (1 + 0.004 * np.sin(2 * np.pi * 5 * t + m))
        x += sum(np.sin(h * ph) / h ** 1.5 for h in range(1, 7))
    x = _formant(x * env, lambda s, f: np.exp(-((f - 700) / 300) ** 2) + 0.7 * np.exp(-((f - 1150) / 250) ** 2) + 0.2)
    return _st(x / 3, 0.5, 300)


def darkpad(dur=2.0, root=55.0, **_):
    """暗い低音のうなり（不穏）。"""
    t = _t(dur)
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 0.6
    x = sum(np.sin(2 * np.pi * root * m * t * (1 + 0.01 * np.sin(2 * np.pi * 0.7 * t * m))) / m for m in (1, 1.5, 2.12, 3))
    return _st(x * env * 0.5, 0.5, 500)


def zap(dur=0.5, f0=2400.0, f1=200.0, **_):
    """魔法の「ビュン」（高いところから落ちる音）。"""
    t = _t(dur)
    x = _sweep(t, f0, f1, 0.5) * np.exp(-t * 6) + 0.4 * _sweep(t, f0 * 1.5, f1 * 1.5, 0.5) * np.exp(-t * 8)
    return _st(x * 0.6, 0.5, 60)


def sparkle(dur=1.0, n=24, lo=3000.0, hi=7500.0, seed=16, **_):
    """きらきら（高い粒）。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    out = np.zeros((len(t), 2))
    for _ in range(n):
        st = rng.random() * dur * 0.8
        f0 = lo + rng.random() * (hi - lo)
        tt = np.maximum(0.0, t - st)
        x = 0.12 * (t >= st) * np.sin(2 * np.pi * f0 * tt) * np.exp(-tt * 20)
        pan = rng.random()
        out[:, 0] += x * (1 - pan)
        out[:, 1] += x * pan
    return out * 2


def pop(dur=0.25, f=900.0, **_):
    """かわいい「ポン」。"""
    t = _t(dur)
    ff = f * 0.4 + f * 0.8 * np.exp(-t * 40)
    return _st(np.sin(2 * np.pi * np.cumsum(ff) / SR) * np.exp(-t * 20), 0.5)


def boing(dur=0.4, f=300.0, **_):
    """弾む「ポヨン」。"""
    t = _t(dur)
    ff = f * (1 + 0.6 * np.sin(2 * np.pi * 7 * t) * np.exp(-t * 6))
    return _st(np.sin(2 * np.pi * np.cumsum(ff) / SR) * np.exp(-t * 7), 0.5)


def chirp(dur=0.25, f=1800.0, **_):
    """小さな生き物の「キュッ」。"""
    t = _t(dur)
    ff = f * (1 + 0.5 * np.sin(np.pi * t / dur))
    return _st(np.sin(2 * np.pi * np.cumsum(ff) / SR) * np.sin(np.pi * t / dur) ** 2 * 0.7, 0.5)


def water(dur=1.4, seed=17, **_):
    """波・水しぶき（うねるノイズ＋泡の粒）。"""
    t = _t(dur)
    nz = _noise(len(t), seed)
    x = _lowpass(nz, 25) * 6 * (0.5 + 0.5 * np.sin(2 * np.pi * 1.2 * t - 1.5)) * np.sin(np.pi * t / dur)
    rng = np.random.default_rng(seed)
    for _ in range(int(25 * dur)):
        st = rng.random() * dur
        tt = np.maximum(0.0, t - st)
        x = x + 0.2 * (t >= st) * np.sin(2 * np.pi * (600 + rng.random() * 900) * (1 + tt * 8) * tt) * np.exp(-tt * 40)
    return _st(x, 0.5, 300)


def ice(dur=1.0, seed=18, **_):
    """凍る「パキパキ」＋冷たい鈴。"""
    return _mix(crackle(dur * 0.6, 120, seed) * 0.8, chime(dur, 2093, 5, 0.05, seed) * 0.5)


def wind(dur=1.5, seed=19, **_):
    """風・竜巻のうなり（帯域がうねるノイズ）。"""
    t = _t(dur)
    nz = _noise(len(t), seed)
    out = np.zeros((len(t), 2))
    for i, fc in enumerate((350, 700, 1300)):
        x = _bp(nz * np.sin(np.pi * t / dur), fc, fc * 0.25) * (1 + 0.6 * np.sin(2 * np.pi * (0.8 + i * 0.5) * t + i))
        pan = 0.5 + 0.4 * np.sin(2 * np.pi * 0.6 * t + i * 2)
        out[:, 0] += x * (1 - pan)
        out[:, 1] += x * pan
    return out * 2.5


def machine(dur=1.2, f=55.0, seed=20, **_):
    """機械の駆動音（うなるモーター＋カチカチ）。"""
    t = _t(dur)
    sq = np.sign(np.sin(2 * np.pi * f * t * (1 + 0.5 * t / dur))) * 0.25
    x = _lowpass(sq, 6) * np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 0.5
    rng = np.random.default_rng(seed)
    for k in range(int(dur * 10)):
        st = k * 0.1 + rng.random() * 0.02
        tt = np.maximum(0.0, t - st)
        x = x + 0.25 * (t >= st) * np.sin(2 * np.pi * 2500 * tt) * np.exp(-tt * 200)
    return _st(x, 0.5, 80)


def laser(dur=0.6, f0=1800.0, f1=400.0, **_):
    """電子的な光線「ピシュン」。"""
    t = _t(dur)
    x = np.sign(_sweep(t, f0, f1, 0.4)) * 0.3 * np.exp(-t * 5)
    return _st(_lowpass(x, 3), 0.5, 40)


def psychic(dur=1.4, **_):
    """念波（揺れる電子音のうなり）。"""
    t = _t(dur)
    f = 180 * (1 + 0.3 * np.sin(2 * np.pi * 6 * t))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * (1 + 0.5 * np.sin(2 * np.pi * 13 * t))
    x = x + 0.4 * np.sin(2 * np.pi * np.cumsum(f * 3.01) / SR)
    return _mix(_st(x * np.sin(np.pi * t / dur) * 0.5, 0.5, 150), crackle(dur, 20) * 0.3)


def swarm(dur=1.4, f=180.0, seed=21, **_):
    """虫・こうもりの群れ（細かく震える羽音）。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    out = np.zeros((len(t), 2))
    for i in range(7):
        ff = f * (0.8 + 0.5 * rng.random()) * (1 + 0.05 * np.sin(2 * np.pi * (3 + rng.random() * 4) * t))
        x = np.sign(np.sin(2 * np.pi * np.cumsum(ff) / SR)) * np.sin(np.pi * np.clip(t / dur, 0, 1)) * 0.12
        pan = rng.random()
        out[:, 0] += _lowpass(x, 4) * (1 - pan)
        out[:, 1] += _lowpass(x, 4) * pan
    return out * 2


def squeak(dur=0.8, n=5, seed=22, **_):
    """ネズミ・小動物の「チュチュッ」。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    out = np.zeros((len(t), 2))
    for _ in range(n):
        st = rng.random() * dur * 0.8
        c = chirp(0.08 + rng.random() * 0.06, 2500 + rng.random() * 1500)
        k = int(st * SR)
        m = min(len(c), len(t) - k)
        out[k:k + m] += c[:m] * 0.8
    return out


def howl(dur=1.8, f=420.0, **_):
    """遠吠え「アオーン」。"""
    t = _t(dur)
    u = t / dur
    ff = f * (0.75 + 0.35 * np.sin(np.pi * np.minimum(1, u * 1.6)) - 0.2 * u ** 2) * (1 + 0.01 * np.sin(2 * np.pi * 5 * t))
    ph = np.cumsum(ff) / SR
    x = sum(np.sin(2 * np.pi * h * ph) / h ** 1.6 for h in range(1, 8)) * np.sin(np.pi * u) ** 0.6
    x = _formant(x, lambda s, fr: np.exp(-((fr - 800) / 300) ** 2) + 0.6 * np.exp(-((fr - 1200) / 250) ** 2) + 0.2)
    return _st(x, 0.5, 200)


def clock(dur=1.6, rate=8.0, **_):
    """時計の「カチカチ」が速くなり、巻き戻る音。"""
    t = _t(dur)
    x = np.zeros(len(t))
    ph = np.cumsum(rate * (1 + 2 * t / dur)) / SR
    ticks = np.diff(np.floor(ph), prepend=0) > 0
    for k in np.nonzero(ticks)[0]:
        m = min(int(0.03 * SR), len(t) - k)
        x[k:k + m] += np.sin(2 * np.pi * 3000 * np.arange(m) / SR) * np.exp(-np.arange(m) / SR * 200)
    return _mix(_st(x * 0.5, 0.5), zap(dur, 400, 1600) * 0.3)


def bells(dur=1.0, root=1046.0, **_):
    """道化師の鈴「シャンシャン」。"""
    t = _t(dur)
    x = np.zeros(len(t))
    for k in range(int(dur * 7)):
        st = k / 7
        tt = np.maximum(0.0, t - st)
        x += (t >= st) * sum(np.sin(2 * np.pi * root * m * tt) for m in (1, 1.34, 2.1)) * np.exp(-tt * 18) * 0.25
    return _mix(_st(x, 0.5, 50), crackle(dur, 30) * 0.2)


def creak(dur=0.9, **_):
    """棺・扉がきしむ「ギィィ」。"""
    t = _t(dur)
    f = 120 + 60 * np.sin(np.pi * t / dur)
    pulses = (np.sin(2 * np.pi * np.cumsum(f) / SR) > 0.95).astype(float)
    x = _bp(pulses, 900, 500) * np.sin(np.pi * t / dur)
    return _st(x * 3, 0.5)


def chains(dur=1.0, seed=23, **_):
    """鎖の「ジャラララ」。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    out = np.zeros((len(t), 2))
    for _ in range(int(dur * 30)):
        st = rng.random() * dur * 0.9
        c = clang(0.12, 1800 + rng.random() * 1500, int(rng.integers(1e6))) * 0.25
        k = int(st * SR)
        m = min(len(c), len(t) - k)
        out[k:k + m] += c[:m]
    return out


def fall(dur=1.2, **_):
    """落ちていく「ヒュゥゥ…」（下がる口笛）＋最後に遠くの「ドン」。"""
    t = _t(dur)
    x = _sweep(t, 1400, 250, 0.8) * 0.4 * np.minimum(1, t / 0.05)
    out = _st(x * (1 - 0.5 * t / dur), 0.5)
    b = boom(0.6, 80, 30, 0.2) * 0.5
    k = len(t) - len(b) // 2
    out[k:] += b[:len(t) - k]
    return out


def vortex(dur=2.0, seed=24, **_):
    """吸い込む渦（だんだん速く低くうなる）。"""
    t = _t(dur)
    k = t / dur
    nz = _noise(len(t), seed)
    x = _lowpass(nz, 10) * 4 * k * (1 + 0.6 * np.sin(2 * np.pi * np.cumsum(2 + 10 * k) / SR))
    sub = np.sin(2 * np.pi * np.cumsum(60 - 30 * k) / SR) * k
    return _st(x + 0.8 * sub, 0.5, 300)


def heartbeat(dur=1.2, n=2, **_):
    """心臓の「ドクン、ドクン」。"""
    t = _t(dur)
    out = np.zeros((len(t), 2))
    for i in range(n):
        for j, d in enumerate((0.0, 0.18)):
            k = int((i * 0.6 + d) * SR)
            p = punch(0.25) * (0.8 if j else 1.0)
            m = min(len(p), len(t) - k)
            if m > 0:
                out[k:k + m] += p[:m]
    return out


def slime(dur=1.0, seed=25, **_):
    """ぬめる「グチュッ」（低い泡の粒）。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    x = np.zeros(len(t))
    for _ in range(int(dur * 14)):
        st = rng.random() * dur
        tt = np.maximum(0.0, t - st)
        x += (t >= st) * np.sin(2 * np.pi * (150 + rng.random() * 200) * (1 + tt * 6) * tt) * np.exp(-tt * 25) * 0.5
    return _st(x, 0.5, 120)


def notes(dur=1.6, root=784.0, seq=(0, 2, 4, 7, 4, 9), step=0.18, **_):
    """笛の旋律（柔らかい正弦＋息）。"""
    t = _t(dur)
    x = np.zeros(len(t))
    for i, s in enumerate(seq):
        st = i * step
        tt = np.maximum(0.0, t - st)
        f0 = root * 2 ** (s / 12)
        on = (t >= st) * np.minimum(1, tt / 0.03) * np.exp(-np.maximum(0, tt - step * 0.8) * 12)
        x += on * (np.sin(2 * np.pi * f0 * tt * (1 + 0.004 * np.sin(2 * np.pi * 5 * tt))) + 0.2 * np.sin(4 * np.pi * f0 * tt))
    return _st(x * 0.4, 0.5, 100)


def fanfare(dur=1.4, root=392.0, **_):
    """ラッパの「パパパーン」。"""
    t = _t(dur)
    x = np.zeros(len(t))
    for st, s, ln in ((0.0, 0, 0.12), (0.15, 0, 0.12), (0.3, 4, 0.12), (0.45, 7, 0.8)):
        tt = np.maximum(0.0, t - st)
        f0 = root * 2 ** (s / 12)
        on = (t >= st) * np.minimum(1, tt / 0.02) * np.exp(-np.maximum(0, tt - ln) * 10)
        x += on * sum(np.sin(2 * np.pi * f0 * h * tt) / h ** 0.8 for h in range(1, 9))
    return _st(x * 0.2, 0.5, 120)


def drums(dur=1.6, bpm=360.0, seed=26, **_):
    """駆け足の太鼓（突撃・地響き）。"""
    t = _t(dur)
    out = np.zeros((len(t), 2))
    k = 0
    st = 0.0
    while st < dur - 0.1:
        p = punch(0.2, seed=k) * (1.0 if k % 2 == 0 else 0.6)
        i = int(st * SR)
        m = min(len(p), len(t) - i)
        out[i:i + m] += p[:m]
        st += 60 / bpm
        k += 1
    return out


def gallop(dur=1.4, **_):
    """馬の駆ける「パカラッパカラッ」。"""
    t = _t(dur)
    out = np.zeros((len(t), 2))
    st = 0.0
    while st < dur - 0.1:
        for d, a in ((0, 1.0), (0.07, 0.7), (0.14, 0.85)):
            i = int((st + d) * SR)
            p = _mix(clang(0.08, 380, int(st * 100)) * 0.4 * a, punch(0.1) * 0.5 * a)
            m = min(len(p), len(t) - i)
            if m > 0:
                out[i:i + m] += p[:m]
        st += 0.32
    return out


def ghost(dur=1.6, **_):
    """幽霊のうめき「ヒュォォ」（揺れる低めの口笛）。"""
    t = _t(dur)
    f = 330 * (1 + 0.15 * np.sin(2 * np.pi * 0.9 * t)) * (1 + 0.02 * np.sin(2 * np.pi * 6 * t))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / dur) * 0.4
    return _mix(_st(x, 0.5, 600), wind(dur, 27) * 0.3)


def laugh(dur=1.0, f=260.0, **_):
    """不気味な笑い「ハッハッハ」（声の脈を区切る）。"""
    t = _t(dur)
    gate = (np.sin(2 * np.pi * 6 * t) > 0).astype(float) * np.exp(-t * 1.5)
    ph = np.cumsum(f * (1 - 0.2 * t / dur)) / SR
    x = sum(np.sin(2 * np.pi * h * ph) / h for h in range(1, 12)) * gate
    x = _formant(x, lambda s, fr: np.exp(-((fr - 700) / 200) ** 2) + 0.8 * np.exp(-((fr - 1100) / 200) ** 2))
    return _st(x * 0.6, 0.5, 80)


def glass(dur=1.0, seed=28, **_):
    """ガラス・鏡が割れる「パリーン」。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    out = crackle(0.15, 400, seed) * 1.2
    out = np.concatenate([out, np.zeros((len(t) - len(out), 2))])
    for _ in range(18):
        st = rng.random() * 0.5
        tt = np.maximum(0.0, t - st)
        x = 0.15 * (t >= st) * np.sin(2 * np.pi * (2500 + rng.random() * 5000) * tt) * np.exp(-tt * 12)
        pan = rng.random()
        out[:, 0] += x * (1 - pan)
        out[:, 1] += x * pan
    return out


def shield(dur=1.0, **_):
    """障壁が張る「ヴォン」（低い膨らみ＋明るい響き）。"""
    t = _t(dur)
    x = np.sin(2 * np.pi * np.cumsum(120 + 80 * np.exp(-t * 6)) / SR) * _env(t, 0.05, 3)
    x = x + 0.3 * np.sin(2 * np.pi * 880 * t) * _env(t, 0.02, 4) + 0.2 * np.sin(2 * np.pi * 1320 * t) * _env(t, 0.02, 5)
    return _st(x * 0.6, 0.5, 150)


def dice(dur=1.0, seed=29, **_):
    """サイコロが転がる「コロコロ」。"""
    t = _t(dur)
    rng = np.random.default_rng(seed)
    out = np.zeros((len(t), 2))
    st = 0.0
    k = 0
    while st < dur * 0.85:
        p = clang(0.06, 1200 + rng.random() * 800, k) * 0.35
        i = int(st * SR)
        m = min(len(p), len(t) - i)
        out[i:i + m] += p[:m]
        st += 0.05 + 0.15 * (st / dur) ** 2
        k += 1
    return out


def coins(dur=1.0, seed=30, **_):
    """宝・お金のきらめき「チャリーン」。"""
    return _mix(sparkle(dur, 16, 2500, 5000, seed), chains(dur * 0.5, seed) * 0.5)


def drip(dur=1.0, n=4, **_):
    """しずくが落ちる「ポタッ」。"""
    t = _t(dur)
    out = np.zeros((len(t), 2))
    for i in range(n):
        st = i * dur / n
        tt = np.maximum(0.0, t - st)
        x = (t >= st) * np.sin(2 * np.pi * (700 + 900 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 25) * 0.5
        out += _st(x, 0.3 + 0.4 * (i % 2))
    return out


PARTS = {f.__name__: f for f in (roar, boom, whoosh, slash, clang, punch, stomp, rumble, rocks, crackle, thunder,
                                fire, fireball, beam, charge, chime, choir, darkpad, zap, sparkle, pop, boing, chirp,
                                water, ice, wind, machine, laser, psychic, swarm, squeak, howl, clock, bells, creak,
                                chains, fall, vortex, heartbeat, slime, notes, fanfare, drums, gallop, ghost, laugh,
                                glass, shield, dice, coins, drip)}
PARTS["roar_"] = roar


def render(parts: list, dur: float, seed: int = 0, big: float = 1.0) -> np.ndarray:
    """[[開始秒, 部品名, {引数（gain で音量）}], ...] を重ねて、dur 秒の音にする（float32, (n, 2)）。"""
    n = int(SR * (dur + 0.6))
    L = np.zeros(n)
    R = np.zeros(n)
    for st, name, kw in parts:
        kw = dict(kw or {})
        gain = float(kw.pop("gain", 1.0))
        y = PARTS[name](**kw)
        y = y / max(1e-6, float(np.abs(y).max()))   # 部品ごとに最大をそろえる（音量は gain で決める）
        k = int(float(st) * SR)
        m = min(len(y), n - k)
        if m <= 0:
            continue
        L[k:k + m] += gain * y[:m, 0]
        R[k:k + m] += gain * y[:m, 1]
    return _finish_big(L, R, drive=1.4 + 0.8 * big, decay=0.35 + 0.35 * big, wet=0.25 + 0.15 * big, seed=seed + 1,
                       peak=0.72 + 0.16 * min(1.0, big))
