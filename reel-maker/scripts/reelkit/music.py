"""Original backing tracks, synthesised to the storyboard's own cut points."""
import numpy as np
from scipy.signal import butter, lfilter, sosfilt
from scipy.io import wavfile
SR = 44100
hz = lambda m: 440 * 2 ** ((m - 69) / 12)


class Track:
    def __init__(s, dur, seed): s.n = int(dur * SR); s.L = np.zeros(s.n + SR * 6); s.R = s.L.copy(); s.rng = np.random.default_rng(seed); s.dur = dur
    def add(s, x, t, g=1, p=0):
        if t < 0: x = x[int(-t * SR):]; t = 0
        i = int(t * SR); x = x[:max(0, len(s.L) - i)]; s.L[i:i + len(x)] += x * g * (1 - max(0, p)); s.R[i:i + len(x)] += x * g * (1 + min(0, p))
    def tt(s, d): return np.arange(int(d * SR)) / SR
    def f(s, x, c, k='low'): return sosfilt(butter(3, c / (SR / 2), k, output='sos'), x)
    def saw(s, m, d, cut, a=.01, rel=.1):
        t = s.tt(d); y = sum(2 * ((hz(m) * q * t + ph) % 1) - 1 for q, ph in ((.994, .1), (1, .4), (1.006, .7), (1.011, .2))) / 4
        return s.f(y, cut) * np.minimum(1, t / a) * np.clip((d - t) / rel, 0, 1)
    def kick(s): t = s.tt(.5); return np.tanh(2 * np.sin(2 * np.pi * np.cumsum(44 + 150 * np.exp(-34 * t)) / SR) * np.exp(-7 * t))
    def sub(s, m, d): t = s.tt(d); return np.tanh(1.8 * np.sin(2 * np.pi * np.cumsum(hz(m) * (1 + .5 * np.exp(-40 * t))) / SR)) * np.exp(-1.3 * t) * np.minimum(1, (d - t) * 30)
    def nz(s, d, k, lo, hi=None): y = s.f(s.rng.normal(size=int(d * SR)), lo, 'high'); y = s.f(y, hi) if hi else y; return y * np.exp(-k * s.tt(d)[:len(y)])
    def taiko(s): t = s.tt(1.4); return np.sin(2 * np.pi * np.cumsum(58 + 70 * np.exp(-22 * t)) / SR) * np.exp(-3.2 * t) + .25 * s.f(s.rng.normal(size=len(t)), 500) * np.exp(-14 * t)
    def bell(s, m, d=1.4, k=4): t = s.tt(d); return (np.sin(2 * np.pi * hz(m) * t) + .3 * np.sin(2 * np.pi * 3.93 * hz(m) * t) * np.exp(-12 * t)) * np.exp(-k * t) * np.minimum(1, t * 500)
    def pluck(s, m, d=2.0, br=.55):
        P = int(SR / hz(m)); x = np.zeros(int(d * SR)); b = np.convolve(s.rng.uniform(-1, 1, P), np.ones(5) / 5, 'same'); x[:P] = b - b.mean()
        a = np.zeros(P + 2); a[0] = 1; a[P] = -.996 * (1 - br / 2); a[P + 1] = -.996 * br / 2
        return lfilter([1], a, x) * np.minimum(1, np.linspace(9, 0, len(x)))
    def clap(s, t, g): [s.add(s.nz(.25, 18, 900, 9000), t + o, g) for o in (0, .012, .024)]
    def impact(s, t, g=1): s.add(s.taiko(), t, .9 * g); s.add(s.sub(26, 2.2), t, .55 * g); s.add(s.nz(2.4, 2.2, 300, 7000), t, .13 * g)
    def riser(s, t1, d, g):
        d = min(d, t1); 
        if d < .4: return
        t = s.tt(d); u = t / d; s.add(s.f(s.rng.normal(size=len(t)), 900, 'high') * u ** 2.5, t1 - d, .11 * g); s.add(np.sin(2 * np.pi * np.cumsum(180 * 2 ** (2.3 * u)) / SR) * u ** 2, t1 - d, .10 * g)
    def whoosh(s, t): u = s.tt(.32); s.add(s.f(s.rng.normal(size=len(u)), 700, 'high') * np.sin(np.pi * u / .32) ** 2, t - .16, .14)


def cinematic(T, bpm, key, cues):
    B = 60 / bpm; big = cues['big'] or [0.]; drop, fin = big[0], big[-1] if len(big) > 1 else None
    end = min([b0 for b0, _ in cues['black'] if fin and b0 < fin and fin - b0 < 1.5] or [fin or T.dur])
    if drop > .3:
        T.add(T.saw(key, drop, 250, min(1, drop / 2), .05), 0, .23); T.add(T.saw(key + 7, drop, 320, min(1.5, drop / 2), .05), 0, .12)
        k = 0
        while k * 2 * B < drop - B: T.add(T.taiko(), k * 2 * B, .42); k += 1
        half = drop / 2; n = int((drop - half) / (B / 4))
        for i in range(n): T.add(T.saw(key + 12 + [0, 0, 7, 0, 3, 0, 7, 10][i % 8], .12, 500 + 2400 * i / max(1, n), .004, .04), half + i * B / 4, .04 + .10 * i / max(1, n), (-.4, .4)[i % 2])
        T.riser(drop, 2.2, 1.5)
    T.impact(drop, 1.05); prog = [(0, 3), (-4, 4), (3, 4), (-2, 4)]; b = 0
    while drop + b * 4 * B < end - .05:
        t0 = drop + b * 4 * B; o, th = prog[b % 4]; r = key + o
        for h, l in ((0, 1.4), (1.5, .7), (2.5, 1.2)):
            t = t0 + h * B
            if t < end - .05:
                d = min(l * B, end - t); T.add(T.sub(r - 12 + 12 * (r < 38), d), t, .42); T.add(T.kick(), t, .62)
                for n in (r + 12, r + 19, r + 24, r + 24 + th): T.add(T.saw(n, d, 1700 + 250 * (b % 4), .006, .06), t, .08, (-.35, .35)[n % 2])
        for h in (1, 3):
            if t0 + h * B < end: T.clap(t0 + h * B, .12)
        for k in range(16):
            if t0 + k * B / 4 < end: T.add(T.nz(.04, 95, 7000), t0 + k * B / 4, (.09, .03, .06, .04)[k % 4], .3)
        b += 1
    for t in big[1:-1]: T.impact(t, .7)
    if fin:
        T.riser(end, 1.6, 1.4); T.gate = (end, fin); T.impact(fin, 1.15); b = 0
        while fin + b * 4 * B < T.dur:
            t0 = fin + b * 4 * B; o, th = [(-4, 4), (-2, 4), (0, 3)][min(b, 2)]; r = key + o; d = min(4.3 * B, T.dur - t0 + .4)
            for n in (r, r + 12, r + 19, r + 24, r + 24 + th, r + 31): T.add(T.saw(n, d, 1500 if b == 0 else 2600, .05, .25), t0, .085, (-.4, .4)[n % 2])
            T.add(T.sub(r - 12 + 12 * (r < 38), min(d, 1.9)), t0, .42)
            for h in (0, 1.5, 3): T.add(T.taiko(), t0 + h * B, .72)
            if b: T.clap(t0 + 2 * B, .11)
            b += 1


def romantic(T, bpm, key, cues):
    B = 60 / bpm; big = (cues['big'] or [T.dur / 3])[0]; ch = [(0, 4, 7, 11), (-3, 0, 4, 7), (-7, -3, 0, 4), (-5, -1, 2, 7)]; k = key + 24; b = 0
    mel = [[11, None, 14, None, 12, None, 11, 7], [9, None, 7, None, 4, None, 7, None], [16, None, 14, None, 12, None, 11, None], [14, None, None, 11, None, None, 7, None]]
    while b * 4 * B < T.dur - B:
        t0 = b * 4 * B; c = ch[b % 4]
        for n in c[:3]: d = 4 * B + .5; t = T.tt(d); T.add(np.sin(2 * np.pi * hz(k + n) * t) * np.minimum(1, t / .7) * np.minimum(1, (d - t) / .7), t0, .04)
        for h in range(8): T.add(T.pluck(k + c[[0, 1, 2, 3, 2, 1, 2, 3][h]]), t0 + h * B / 2, .42 if h % 4 == 0 else .3, -.3)
        if t0 >= big - .05:
            for h in (0, 2.5): T.add(T.kick(), t0 + h * B, .36)
            for h in (1, 3): T.add(T.nz(.16, 28, 1800), t0 + h * B, .05)
            for h, n in enumerate(mel[b % 4]):
                if n is not None: T.add(T.bell(k + 12 + n, 2, 2.2), t0 + h * B / 2, .09, .2)
        b += 1
    for i in (0, .24, .66, .9): T.add(T.taiko(), big - 1.33 + i, .3)
    for i, n in enumerate((0, 7, 12, 16, 19, 24)): T.add(T.pluck(k - 12 + n, 3), max(0, T.dur - 2) + i * .045, .4)


def playful(T, bpm, key, cues):
    B = 60 / bpm; k = key + 24; ch = [(0, 4, 7, 12), (-1, 2, 7, 11), (-3, 0, 4, 9), (-3, 0, 5, 9)]; b = 0
    mel = [[16, None, 19, None, 24, None, 19, 16], [14, None, 19, 23, None, 19, None, 14], [16, None, 12, None, 21, 19, 16, None], [17, None, 21, None, 24, 21, 19, None]]
    while b * 4 * B < T.dur - 2 * B:
        t0 = b * 4 * B; c = ch[b % 4]
        for j, h in enumerate((0, 1, 1.5, 2.5, 3, 3.5)):
            for i, n in enumerate(c if j % 2 == 0 else c[::-1]): T.add(T.pluck(k + n, 1.2, .5), t0 + h * B + i * .014, .2 if j % 2 == 0 else .14, -.25)
        for h in (0, 2): T.add(T.kick(), t0 + h * B, .3)
        for h in (1, 3): T.clap(t0 + h * B, .04)
        for h, n in enumerate(mel[b % 4]):
            if n is not None: T.add(T.bell(k + 12 + n), t0 + h * B / 2, .11, .2)
        b += 1
    for i, n in enumerate((0, 4, 7, 12, 16)): T.add(T.pluck(k + n, 2), max(0, T.dur - 1.8) + i * .03, .2)
    for t in cues['words']: u = T.tt(.09); T.add(np.sin(2 * np.pi * np.cumsum(420 + 6000 * u) / SR) * np.exp(-30 * u), t, .12)


MOODS = dict(cinematic=(cinematic, 38), romantic=(romantic, 38), playful=(playful, 36))


def compose(path, mood, dur, bpm, cues, seed=7, key=None):
    fn, k = MOODS[mood]; T = Track(dur, seed); T.gate = None; fn(T, bpm, k + (seed * 5) % 7 if key is None else key, cues)
    if mood == 'cinematic': [T.whoosh(t) for t in cues['whip']]
    x = np.stack([T.L, T.R], 1); w = x.copy()
    for d, g in ((.041, .13), (.067, .12), (.103, .10), (.163, .09), (.257, .07), (.401, .05)): n = int(d * SR); w[n:] += g * x[:-n, ::-1]
    w = w[:T.n]
    if T.gate and T.gate[1] - T.gate[0] > .15: a, b = (int(v * SR) for v in T.gate); w[a:b] *= np.linspace(1, 0, b - a)[:, None] ** 6
    w = np.tanh(1.6 * w / max(1e-6, np.percentile(np.abs(w), 99.7)) * .75); w *= .86 / max(1e-6, np.abs(w).max()); n = int(.6 * SR); w[-n:] *= np.linspace(1, 0, n)[:, None]
    wavfile.write(path, SR, (w * 32767).astype(np.int16))
