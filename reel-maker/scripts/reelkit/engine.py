"""Turns a checked storyboard into frames, and frames into a video."""
import cv2, json, math, os, subprocess, tempfile
import numpy as np
from multiprocessing import get_context
from PIL import Image, ImageDraw, ImageFont
from . import media, music
from .plan import normalise
from .styles import STYLES, LOOKS, FONTS

ease = lambda t: 1 - (1 - min(max(t, 0), 1)) ** 3
ein = lambda t: min(max(t, 0), 1) ** 3
SAFE = (.075, .80)            # Instagram covers the very top and roughly the bottom fifth
R101 = cv2.BORDER_REFLECT_101


def _font(name, size, txt):
    if any('\u0900' <= c <= '\u097f' for c in txt): name = 'Baloo2-Devanagari'
    return ImageFont.truetype(os.path.join(FONTS, name + '.ttf'), max(6, int(size)))


def _sprite(txt, font, size, fill, stroke=None, width=None, max_h=None):
    lines = txt.split('\n'); f = _font(font, 100, txt); w = max(f.getlength(l) for l in lines); size = size or 100 * width / max(1, w)
    f = _font(font, size, txt); sw = int(size * .075) if stroke else 0; pad = int(size * .16) + 14
    B = [f.getbbox(l, stroke_width=sw) for l in lines]; h1 = max(b[3] for b in B) - min(b[1] for b in B)
    if max_h and h1 * len(lines) > max_h: return _sprite(txt, font, size * max_h / (h1 * len(lines)), fill, stroke)
    W = int(max(b[2] - b[0] for b in B)) + 2 * pad; H = int(h1 * (1 + 1.12 * (len(lines) - 1))) + 2 * pad
    def draw(fc, sc, k): 
        im = Image.new('L', (W, H)); d = ImageDraw.Draw(im)
        for i, (l, b) in enumerate(zip(lines, B)): d.text(((W - b[2] + b[0]) / 2 - b[0], pad - min(q[1] for q in B) + i * h1 * 1.12), l, font=f, fill=255, stroke_width=k)
        return np.array(im)
    a = draw(None, None, 0); o = np.zeros((H, W, 4), np.float32); sh = cv2.GaussianBlur(draw(None, None, sw), (0, 0), max(2, size * .03 + 2)) / 255. * (.45 if size > 90 else .95); o[:, :, 3] = sh
    for m, c in ([(draw(None, None, int(sw * 1.8)), (255, 255, 255)), (draw(None, None, sw), stroke)] if stroke else []) + [(a, fill)]:
        k = m[:, :, None] / 255.; o = o * (1 - k) + np.dstack([np.full((H, W), v / 255.) for v in (*c[::-1], 255)]) * k
    return (o * 255).clip(0, 255).astype(np.uint8), (pad, H - pad)


def put(img, sp, cx, cy, sc=1., op=1., mask=None, rot=0.):
    if op <= 0 or sc <= .01: return
    H, W = img.shape[:2]; h, w = sp.shape[:2]; M = cv2.getRotationMatrix2D((w / 2, h / 2), rot, sc); M[0, 2] += cx - w / 2; M[1, 2] += cy - h / 2
    c = M @ np.array([[0, w, 0, w], [0, 0, h, h], [1, 1, 1, 1]], float); x0, y0 = np.floor(c.min(1)).astype(int) - 1; x1, y1 = np.ceil(c.max(1)).astype(int) + 1
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x1 <= x0 or y1 <= y0: return
    M[0, 2] -= x0; M[1, 2] -= y0; p = cv2.warpAffine(sp, M, (int(x1 - x0), int(y1 - y0)))
    if op < 1: p = cv2.convertScaleAbs(p, alpha=op)
    if mask is not None: p = cv2.multiply(p, cv2.merge([mask[y0:y1, x0:x1]] * 4), scale=1 / 255)
    r = img[y0:y1, x0:x1]; cv2.add(cv2.multiply(r, cv2.merge([255 - p[:, :, 3]] * 3), scale=1 / 255), p[:, :, :3], dst=r)


class Reel:
    def __init__(s, plan, media_dir, work, width=1080, only=None):
        s.P = plan if 'frames' in plan else normalise(plan, media_dir); s.S = STYLES[s.P['style']]; s.W = width; s.H = width * 16 // 9; s.k = width / 1080; s.work = work; os.makedirs(work, exist_ok=True)
        s.shots = s.P['shots']; s.photos = {}; s.clips = {}; s.notes = []; s._last = {}; s.graded = {}
        for q in s.shots:
            if q['kind'] == 'black': continue
            for a in {q['asset'], *[i['asset'] for i in q.get('items', [])]}:
                A = s.P['assets'][a]
                if A['kind'] == 'photo' and a not in s.photos:
                    print(f"  preparing {os.path.basename(A['path'])}", flush=True); s.photos[a] = media.load_photo(A['path'], work, A['crop'], A['enhance'])
            if s.P['assets'][q['asset']]['kind'] == 'video':
                i = s.P['assets'][q['asset']]; pr = media.probe(i['path']); z = max(q['zoom']); land = pr['w'] > pr['h'] * 9 / 16
                need = s.H * z if land and q['fit'] == 'cover' else s.W * z; short = min(need * min(pr['w'], pr['h']) / (pr['h'] if land and q['fit'] == 'cover' else pr['w']), 1600)
                print(f"  reading clip for shot {q['n']}", flush=True); s.clips[id(q)] = media.load_clip(i['path'], q['start'], q['N'] / 30, q['speed'], short, q['N'])
        for q in s.shots:
            for it in [q, *q.get('items', [])]:
                for k in ('focus', 'focus_to'):
                    if it.get(k) == 'person': it[k] = s._find(it['asset'], max(np.atleast_1d(it.get('zoom', 1))) > 1.35 or it is not q)
        yy, xx = np.mgrid[0:s.H, 0:s.W]; d = ((xx / s.W - .5) / .72) ** 2 + ((yy / s.H - .485) / .68) ** 2
        s.vig = cv2.merge([media.clip8(255 * (1 - s.S['vig'] * np.clip(d - .3, 0, 1)))] * 3)
        lk = np.exp(-(((xx / s.W - 1) / .57) ** 2 + ((yy / s.H - .26) / .47) ** 2)); s.leak = np.dstack([lk * 70, lk * 165, lk * 255]).astype(np.uint8)
        r = np.random.default_rng(3); s.grain = [cv2.merge([cv2.resize(r.normal(128, 11, (s.H // 2, s.W // 2)).clip(0, 255).astype(np.uint8), (s.W, s.H))] * 3) for _ in range(5)]
        for q in s.shots: s._layout(q)

    def _find(s, a, close):
        m = s.photos[a]['person'] if a in s.photos else None
        if m is None: return [.5, .5]
        h, w = m.shape; ys, xs = np.where(cv2.resize(m, (100, 100)) > 128)
        if not len(ys): return [.5, .5]
        if not close: return [float(xs.mean()) / 100, .5]
        t = ys.min(); k = ys < t + max(6, .22 * (ys.max() - t)); return [float(xs[k].mean()) / 100, min(1, (t + .16 * (ys.max() - t) + 3) / 100)]

    # ---------- picture
    def _source(s, q, f):
        """Graded picture and masks for one frame of a shot, before the camera."""
        a = q['asset']
        if a in s.photos:
            m = s.photos[a]; key = (a, q['look'])
            if key not in s.graded: s.graded[key] = LOOKS[q['look']](m['im'])
            im = s.graded[key]
            if q.get('flow'): im = s._flow(q, im, m['person'], f)
            return im, m['person'], m['sky']
        fr = cv2.imdecode(s.clips[id(q)][min(f, q['N'] - 1)], 1); fr = cv2.addWeighted(fr, 1.35, cv2.GaussianBlur(fr, (0, 0), 1.5), -.35, 0)
        sky = None
        if any(t['behind'] in ('sky', 'auto', 'person') and t['role'] == 'hero' for t in q['text']) or q['fit'] == 'extend':
            sky = media.sky_mask(fr, fast=True)
        return LOOKS[q['look']](fr), None, sky

    def _flow(s, q, im, person, f):
        """Makes water, smoke or cloud in a still photo drift inside a drawn region."""
        h, w = im.shape[:2]; F = q['flow']; key = ('flow', id(q))
        if key not in s.graded:
            pts = np.array([[int(x * w), int(y * h)] for x, y in F['region']]); m = np.zeros((h, w), np.uint8); cv2.fillPoly(m, [pts], 255); m = cv2.GaussianBlur(m, (0, 0), w * .011)
            if person is not None: m = cv2.multiply(m, cv2.bitwise_not(cv2.dilate(person, np.ones((21, 21)))), scale=1 / 255)
            x0, x1 = max(0, pts[:, 0].min() - 60), min(w, pts[:, 0].max() + 60); s.graded[key] = (m[:, x0:x1], x0, x1, *np.meshgrid(np.arange(x0, x1, dtype=np.float32), np.arange(h, dtype=np.float32)))
        m, x0, x1, X, Y = s.graded[key]; per = 30.; v = F.get('speed', .2) * h / 30; dx, dy = F.get('dir', [0, 1]); acc = 0
        for ph in (0, .5):
            u = (f / per + ph) % 1; d = (u - .5) * per * v; acc = acc + cv2.remap(im, X - d * dx, Y - d * dy, cv2.INTER_LINEAR, borderMode=R101).astype(np.float32) * (1 - abs(2 * u - 1))
        o = im.copy(); mm = cv2.merge([m] * 3); o[:, x0:x1] = cv2.add(cv2.multiply(im[:, x0:x1], cv2.bitwise_not(mm), scale=1 / 255), cv2.multiply(media.clip8(acc), mm, scale=1 / 255)); return o

    def _extend(s, im, sky):
        """Puts a landscape frame on a tall canvas by continuing its own sky upward."""
        h, w = im.shape[:2]; H = int(w * 0 + h * 1.62); top = H - h; row = cv2.GaussianBlur(im[:max(4, h // 90)].mean(0, keepdims=True).astype(np.float32), (0, 0), w * .06, borderType=cv2.BORDER_REPLICATE)
        o = np.zeros((H, w, 3), np.uint8); o[:top] = media.clip8(row * np.linspace(.62, 1, top)[:, None, None]); o[top:] = im; n = max(8, h // 14)
        k = np.linspace(0, 1, n)[:, None]; m = (sky[:n] / 255. if sky is not None else np.ones((n, w))) * (1 - k); o[top:top + n] = media.clip8(row * m[:, :, None] + im[:n] * (1 - m[:, :, None]))
        s2 = np.zeros((H, w), np.uint8); s2[:top] = 255
        if sky is not None: s2[top:] = sky
        return o, s2

    def picture(s, q, f):
        p = f / max(1, q['N'] - 1); im, person, sky = s._source(q, f)
        if q['fit'] == 'extend': im, sky = s._extend(im, sky); person = None
        h, w = im.shape[:2]; cover = max(s.W / w, s.H / h); e = p * p * (3 - 2 * p) if q['zoom'][1] / q['zoom'][0] > 1.25 or q['zoom'][0] / q['zoom'][1] > 1.25 else p
        z = q['zoom'][0] + (q['zoom'][1] - q['zoom'][0]) * e
        if q['hit'] in ('small', 'big') and s.S['shake']: z *= 1 + .09 * math.exp(-f / 3.)
        cx, cy = (w * (q['focus'][0] + (q['focus_to'][0] - q['focus'][0]) * e), h * (q['focus'][1] + (q['focus_to'][1] - q['focus'][1]) * e))
        if q['fit'] == 'blur':
            b = cv2.resize(im, (s.W, s.H)); b = cv2.convertScaleAbs(cv2.resize(cv2.GaussianBlur(cv2.resize(im, (108, 192)), (0, 0), 7), (s.W, s.H), interpolation=cv2.INTER_CUBIC), alpha=.6)
            k = min(s.W * .9 / w, s.H * .66 / h) * (.97 + .05 * p); a = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC); y = int(s.H * .54 - a.shape[0] / 2); x = (s.W - a.shape[1]) // 2
            b[y:y + a.shape[0], x:x + a.shape[1]] = a; return b, None, None
        k = cover * z; cx = min(max(cx, s.W / 2 / k), w - s.W / 2 / k); cy = min(max(cy, s.H / 2 / k), h - s.H / 2 / k)
        M = np.float32([[k, 0, s.W / 2 - cx * k], [0, k, s.H / 2 - cy * k]]); s._cam = (k, cy)
        g = lambda a, i=cv2.INTER_LINEAR: None if a is None else cv2.warpAffine(a, M, (s.W, s.H), flags=i, borderMode=cv2.BORDER_REPLICATE)
        if k < .6: r = max(k * 1.2, .3); im = cv2.resize(im, None, fx=r, fy=r, interpolation=cv2.INTER_AREA); return cv2.warpAffine(im, np.float32([[k / r, 0, M[0, 2]], [0, k / r, M[1, 2]]]), (s.W, s.H), borderMode=cv2.BORDER_REPLICATE), g(person), g(sky)
        return g(im, cv2.INTER_CUBIC), g(person), g(sky)

    # ---------- words
    def _layout(s, q):
        """Draws each word once and finds where it reads best."""
        S = s.S; q['_t'] = []; heroes = [t for t in q['text'] if t['role'] == 'hero']
        if not q['text']: return
        end = s.picture(q, int(q['N'] * .6)) if q['kind'] == 'media' else (None, None, None); im, person, sky = end
        for t in q['text']:
            txt = str(t['t']); hero = t['role'] == 'hero'
            if hero: txt = txt.upper() if S['upper'] else txt; sp, (a, b) = _sprite(txt, S['hero'], None, S['fill'], S.get('stroke'), s.W * t.get('width', S['width']), s.H * (.245 if '\n' not in txt else .34))
            else: sp, (a, b) = _sprite(txt, S['small'], S['small_size'] * s.k * t.get('size', 1), S['fill'])
            if sp.shape[1] > s.W * .98: r = s.W * .96 / sp.shape[1]; sp = cv2.resize(sp, None, fx=r, fy=r, interpolation=cv2.INTER_AREA); a, b = a * r, b * r
            mode = t['behind'] if hero else 'none'; mask = None
            if mode in ('auto', 'sky') and sky is not None and (sky > 128).mean() > .10: mode, mask = 'sky', sky
            elif mode in ('auto', 'person') and person is not None: mode, mask = 'person', cv2.bitwise_not(person)
            elif mode != 'none':
                if t['behind'] in ('sky', 'person') and not (t['behind'] == 'person' and mode == 'sky'): s.notes.append(f"shot {q['n']}: found no {t['behind']} to put \"{t['t']}\" behind, so it sits in front")
                mode = 'none'
            h, w = sp.shape[:2]; al = sp[:, :, 3] > 200; x = t.get('x', .5) * s.W; half = (b - a) / 2
            def hidden(y, m):
                y0 = int(y - h / 2); x0 = int(x - w / 2); Y0, Y1, X0, X1 = max(0, y0), min(s.H, y0 + h), max(0, x0), min(s.W, x0 + w)
                A = al[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0]; return float((A & (m[Y0:Y1, X0:X1] < 128)).sum() / max(1, al.sum()))
            def worst(y, m):      # the most covered part of the word, so no single letter disappears
                y0 = int(y - h / 2); x0 = int(x - w / 2); Y0, Y1, X0, X1 = max(0, y0), min(s.H, y0 + h), max(0, x0), min(s.W, x0 + w); A = al[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0]; B = A & (m[Y0:Y1, X0:X1] < 128)
                return max(float(v.sum()) / max(1, u.sum()) for u, v in zip(np.array_split(A, max(2, len(txt)), 1), np.array_split(B, max(2, len(txt)), 1)))
            block = mask if mask is not None else cv2.bitwise_not(person) if person is not None else None; taken = [(o['y'], o['half']) for o in q['_t']]
            head = None
            if person is not None:
                r_ = np.where((person > 128).sum(1) > s.W * .02)[0]
                if len(r_): head = np.full_like(person, 255); hh = int(min(max(.24 * (r_[-1] - r_[0]), .09 * s.H), .42 * s.H)); head[r_[0]:r_[0] + hh] = cv2.bitwise_not(person[r_[0]:r_[0] + hh])      # 0 on heads
            ys = [y for y in np.linspace(SAFE[0] * s.H + half, SAFE[1] * s.H - half, 60) if all(abs(y - o) > half + oh + 14 * s.k for o, oh in taken)] or [s.H * .3]
            front = lambda y: (hidden(y, head) * 40 if head is not None else 0) + (hidden(y, block) if block is not None else 0) + abs(y / s.H - .24)
            if t.get('y') is not None: y = t['y'] * s.H
            elif not hero: y = min(ys, key=lambda y: (hidden(y, block) if block is not None else 0) * 4 + abs(y / s.H - .74))
            elif mode == 'none': y = min(ys, key=lambda y: front(y))
            else: y = min(ys, key=lambda y: abs(hidden(y, mask) - .07) * 6 + 5 * max(0, worst(y, mask) - .28) + .25 * abs(y / s.H - .28))      # tucked in just enough to feel deep
            if mode == 'sky' and t.get('y') is None and t['behind'] != 'none' and worst(y, mask) > .28 and t.get('width', S['width']) > .5:      # a slope would swallow a letter: go smaller and retry
                t['width'] = t.get('width', S['width']) * .8; q['_t'] = []; return s._layout(q)
            hid = hidden(y, mask) if mask is not None else 0; lim = .22
            if mask is not None and hid > lim:
                if t.get('y') is None and t['behind'] == 'auto':
                    mode, mask, block = 'none', None, cv2.bitwise_not(person) if person is not None else None; y = min(ys, key=lambda y: front(y))
                else: s.notes.append(f"shot {q['n']}: \"{t['t']}\" is {hid:.0%} hidden behind the {mode}; set y lower than {y / s.H:.2f}, a smaller width, or behind none")
            if mask is None and head is not None and hidden(y, head) > .02: s.notes.append(f"shot {q['n']}: \"{t['t']}\" may cover a face; move y or make it narrower")
            if y - half < SAFE[0] * s.H * .6 or y + half > (SAFE[1] + .05) * s.H: s.notes.append(f"shot {q['n']}: \"{t['t']}\" sits where Instagram's buttons go; keep y between {SAFE[0] + half / s.H:.2f} and {SAFE[1] - half / s.H:.2f}")
            q['_t'].append(dict(t=t, sp=sp, x=x, y=y, half=half, mode=mode, cam=getattr(s, '_cam', None) if mode in ('sky', 'person') and q['asset'] in s.photos else None))

    def words(s, q, img, f, person, sky):
        n = q['N']
        for i, o in enumerate(q.get('_t', [])):
            t = o['t']; a, b = t['at'][0] * n + (2 * i if t['at'][0] == 0 else 0), t['at'][1] * n; g = f - a
            if g < 0 or f >= b: continue
            op = 1.; y = o['y']
            if o.get('cam') and q['fit'] != 'blur': (k0, c0), (k, c) = o['cam'], s._cam; y = ((y - s.H / 2) / k0 + c0 - c) * k + s.H / 2      # stay with the skyline as the camera moves
            sc = 1.; rot = 0.; L = min(11 if n < 100 else 24, n * .3)
            if t['enter'] == 'rise': e = ease((g + 1) / L); y += (1 - e) * (o['half'] * 1.7 if o['mode'] != 'none' else 70 * s.k); op = min(1, (g + 1) / 4)
            elif t['enter'] == 'fade': op = ease((g + 1) / 10)
            elif t['enter'] == 'pop': u = (g + 1) / 9; sc = 1 - math.exp(-4.2 * u) * math.cos(6.5 * u) if u < 2 else 1; rot = -2 + 1.3 * math.sin(f / 6)
            if t['at'][1] < 1: op *= ease((b - f) / 6)
            m = sky if o['mode'] == 'sky' else cv2.bitwise_not(person) if o['mode'] == 'person' and person is not None else None
            put(img, o['sp'], o['x'], y, sc, op, m, rot)

    # ---------- shots, transitions, finish
    def _prints(s, q, f):
        b, _, _ = s.picture({**q, 'fit': 'cover', 'zoom': [1.02, 1.08]}, f); b = cv2.convertScaleAbs(cv2.resize(cv2.GaussianBlur(cv2.resize(b, (s.W // 6, s.H // 6), interpolation=cv2.INTER_AREA), (0, 0), 5), (s.W, s.H), interpolation=cv2.INTER_CUBIC), alpha=.8)
        n = len(q['items']); spots = {2: [(.36, .44, -5), (.64, .66, 5)], 3: [(.32, .38, 6), (.68, .50, -5), (.36, .68, -4)], 4: [(.29, .375, 7), (.72, .41, -6), (.30, .67, -5), (.71, .695, 5)], 5: [(.27, .35, 7), (.73, .37, -6), (.28, .63, -5), (.73, .66, 5), (.5, .51, 2)]}[n]
        if '_p' not in q:
            q['_p'] = []; pw = int(s.W * (.56 if n < 4 else .47))
            for it in q['items']:
                a = s.photos[it['asset']]; im = LOOKS[q['look']](a['im']); h, w = im.shape[:2]; zz = it.get('zoom', 1.); cw = min(w, h / 1.12) / zz; ch = cw * 1.12; fx, fy = it.get('focus', [.5, .4]); x = int(min(max(fx * w - cw / 2, 0), w - cw)); y = int(min(max(fy * h - ch / 2, 0), h - ch))
                p = cv2.resize(im[y:y + int(ch), x:x + int(cw)], (pw, int(pw * 1.12)), interpolation=cv2.INTER_AREA); m, d = int(24 * s.k), int(46 * s.k); o = np.zeros((p.shape[0] + 2 * (m + d), pw + 2 * (m + d), 4), np.uint8); sh = np.zeros(o.shape[:2], np.uint8); sh[d + 6:-d + 10 or None, d:-d] = 130; o[:, :, 3] = cv2.GaussianBlur(sh, (0, 0), 15 * s.k)
                o[d:-d, d:-d] = (238, 247, 252, 255); o[d + m:-d - m, d + m:-d - m, :3] = p; q['_p'].append(o)
        st = min(10, q['N'] * .5 / n)
        for i, (o, (x, y, r)) in enumerate(zip(q['_p'], spots)):
            k = f - 3 - i * st
            if k >= 0: e = ease(k / 9); put(b, o, x * s.W, y * s.H, 1.5 - .5 * e, min(1, k / 3), None, r + 6 * (1 - e))
        return b

    def shot(s, q, f):
        if q['kind'] == 'black': im = np.zeros((s.H, s.W, 3), np.uint8); s.words(q, im, f, None, None); return im
        if q['kind'] == 'prints': im = s._prints(q, f); s.words(q, im, f, None, None); return im
        im, p, k = s.picture(q, f)
        if q['montage']: im = s._zb(im, .10 * max(0, 1 - f / 3))
        s.words(q, im, f, p, k); return im

    def _zb(s, im, k):
        if k < .012: return im
        w, h = s.W // 2, s.H // 2; a = cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA); acc = np.zeros((h, w, 3), np.float32)
        for i in range(9): acc += cv2.warpAffine(a, cv2.getRotationMatrix2D((w / 2, h / 2), 0, 1 + k * i / 8), (w, h), borderMode=R101)
        return cv2.resize(media.clip8(acc / 9), (s.W, s.H))

    def _move(s, im, dx, dy, blur):
        im = cv2.warpAffine(im, np.float32([[1, 0, dx * s.W], [0, 1, dy * s.H]]), (s.W, s.H), borderMode=R101); n = int(blur * .32 * s.W)
        return im if n < 3 else cv2.blur(im, (n, 1) if dx else (1, n), borderType=R101)

    def _fx(s, name, im, p, out):
        """p runs 0 to 1 into the cut for the outgoing shot, and 1 to 0 after it for the incoming one."""
        g = 1 if out else -1
        if name == 'whip_left': return s._move(im, -.85 * p * g, 0, p)
        if name == 'whip_right': return s._move(im, .85 * p * g, 0, p)
        if name == 'whip_up': return s._move(im, 0, -.57 * p * g, p)
        if name in ('zoom', 'spin'):
            M = cv2.getRotationMatrix2D((s.W / 2, s.H * .47), 18 * p * g if name == 'spin' else 0, 1 + (.9 if out else .5) * p); return s._zb(cv2.warpAffine(im, M, (s.W, s.H), borderMode=R101), .45 * p)
        if name == 'flash': return cv2.addWeighted(im, 1 - .9 * p, np.full_like(im, (225, 242, 255)), .9 * p, 0)
        if name == 'fade': return cv2.convertScaleAbs(im, alpha=1 - p)
        return im

    def frame(s, F):
        i = next(j for j in range(len(s.shots) - 1, -1, -1) if s.shots[j]['f0'] <= F); q = s.shots[i]; f = F - q['f0']; im = s.shot(q, f)
        D = min(5, q['N'] // 3); nx = s.shots[i + 1] if i + 1 < len(s.shots) else None
        if f < D and q['tr'] != 'cut' and (i or q['tr'] in ('fade', 'flash')): im = s._fx(q['tr'], im, 1 - ease((f + 1) / D), False)
        if q['tr'] in ('dissolve', 'iris', 'heart') and i:
            n = min(12, q['N'] // 2)
            if f < n:
                if i not in s._last: s._last = {i: s.shot(s.shots[i - 1], s.shots[i - 1]['N'] - 1)}
                u = (f + 1) / n; prev = s._last[i]
                if q['tr'] == 'dissolve': im = cv2.addWeighted(prev, 1 - u, im, u, 0)
                else:
                    r = (.04 + u ** 1.8 * 1.25) * s.H * .62; m = np.zeros((s.H, s.W), np.uint8)
                    if q['tr'] == 'iris': cv2.circle(m, (s.W // 2, s.H // 2), int(r), 255, -1, cv2.LINE_AA)
                    else: t = np.linspace(0, 2 * np.pi, 120); cv2.fillPoly(m, [np.stack([s.W / 2 + r * 1.5 * 16 * np.sin(t) ** 3 / 16, s.H / 2 - r * 1.5 * (13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t)) / 16], 1).astype(np.int32)], 255, cv2.LINE_AA)
                    m = cv2.merge([cv2.GaussianBlur(m, (0, 0), 3)] * 3); im = cv2.add(cv2.multiply(im, m, scale=1 / 255), cv2.multiply(prev, 255 - m, scale=1 / 255))
        if nx and f >= q['N'] - D and nx['tr'] not in ('cut', 'dissolve', 'iris', 'heart'): im = s._fx(nx['tr'], im, ein((f - q['N'] + D + 1) / D), True)
        return s._finish(im, F, q, f)

    def _finish(s, im, F, q, f):
        S = s.S
        if q['kind'] == 'black' and not q['text']: return im
        if q['hit'] in ('small', 'big'):
            big = q['hit'] == 'big'; a = S['shake'] * (24 if big else 12) * math.exp(-f / 3.2) * s.k
            if a > .6:
                im = cv2.warpAffine(im, cv2.getRotationMatrix2D((s.W / 2, s.H / 2), a * .05 * math.sin(f * 2.3), 1 + a * .0022) + np.float32([[0, 0, a * math.sin(f * 2.9)], [0, 0, a * math.cos(f * 3.7)]]), (s.W, s.H), borderMode=R101); d = int(a * .6)
                if d: o = im.copy(); o[:, d:, 2] = im[:, :-d, 2]; o[:, :-d, 0] = im[:, d:, 0]; im = o
            fl = S['flash'] * (.85 if big else .2) * math.exp(-f / 2.6)
            if fl > .02: im = cv2.addWeighted(im, 1 - fl, np.full_like(im, (225, 242, 255)), fl, 0)
        if S['leak'] and not q['montage']:
            nx = [o['f0'] for o in s.shots[1:]]; g = max([math.exp(-abs(F - c) / 3.2) for c in nx if abs(F - c) < 14] or [0]) * S['leak'] * .7
            if g > .03: im = cv2.add(im, cv2.convertScaleAbs(s.leak, alpha=g))
        if S['vig']: im = cv2.multiply(im, s.vig, scale=1 / 255)
        if S['grain']: im = cv2.addWeighted(im, 1, s.grain[(F // 2) % 5], S['grain'], -128 * S['grain'])
        r = s.P['frames'] - F
        return cv2.convertScaleAbs(im, alpha=max(0, (r - 2) / 14)) if r < 16 else im

    # ---------- output
    def cues(s):
        t = lambda q: q['f0'] / 30; m = [q for q in s.shots if q['kind'] != 'black']
        return dict(big=[t(q) for q in m if q['hit'] == 'big'], black=[(t(q), t(q) + q['N'] / 30) for q in s.shots if q['kind'] == 'black'], words=[t(q) + .05 for q in m if q['text']], whip=[t(q) for q in m if q['tr'].startswith('whip') or q['tr'] in ('zoom', 'spin')])

    def sheet(s, path, per=2, tiles=None):
        """One picture showing every shot, for checking the storyboard before a full render."""
        t = []; seen = set()
        for q in s.shots:
            if tiles and q['n'] not in seen: seen.add(q['n']); cv2.imwrite(os.path.join(tiles, f"shot_{q['n']}.jpg"), s.frame(q['f0'] + int(q['N'] * .75)), [1, 86])
            for u in ([.5] if q['montage'] or q['kind'] == 'black' else [.3, .75][:per]):
                im = cv2.resize(s.frame(q['f0'] + int(q['N'] * u)), (270, 480), interpolation=cv2.INTER_AREA); cv2.putText(im, f"{q['n']}  {q['f0'] / 30:.1f}s", (8, 470), 0, .6, (0, 0, 0), 4, cv2.LINE_AA); cv2.putText(im, f"{q['n']}  {q['f0'] / 30:.1f}s", (8, 470), 0, .6, (0, 255, 255), 1, cv2.LINE_AA); t.append(im)
        c = 7; t += [np.zeros_like(t[0])] * (-len(t) % c); cv2.imwrite(path, np.vstack([np.hstack(t[i:i + c]) for i in range(0, len(t), c)]), [1, 88])


_R = None
def _one(F): return _R.frame(F).tobytes()


def render(reel, out, progress=None, workers=None, media_dir=None):
    """Writes out (with music) and a matching *_silent.mp4 for adding a song in Instagram."""
    global _R
    _R = reel; P = reel.P; dur = P['frames'] / 30; wav = os.path.join(reel.work, 'track.wav'); M = P['music']; src = None
    if M.get('file'): src = ['-ss', str(M.get('start', 0)), '-i', os.path.join(media_dir, os.path.basename(M['file']))]
    elif M['mood'] != 'none': music.compose(wav, M['mood'], dur, P['bpm'], reel.cues(), P['seed'], M.get('key')); src = ['-i', wav]
    silent = os.path.splitext(out)[0] + '_silent.mp4'
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{reel.W}x{reel.H}', '-r', '30', '-i', '-', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo',
                          '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-profile:v', 'high', '-preset', 'medium' if reel.W >= 1080 else 'veryfast', '-crf', '19', '-maxrate', '12M', '-bufsize', '18M',
                          '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-c:a', 'aac', '-b:a', '128k', '-shortest', '-movflags', '+faststart', silent], stdin=subprocess.PIPE)
    n = workers or min(4, max(1, (os.cpu_count() or 2)))
    cv2.setNumThreads(1 if n > 1 else 0)
    def feed(it):
        for i, b in enumerate(it):
            p.stdin.write(b)
            if progress and i % 15 == 0: progress(i / P['frames'])
    if n > 1:
        with get_context('fork').Pool(n) as pool: feed(pool.imap(_one, range(P['frames']), 6))
    else: feed(map(_one, range(P['frames'])))
    p.stdin.close()
    if p.wait(): raise RuntimeError('video encoding failed')
    if src: subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', silent, *src, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-t', str(dur), '-af', f'afade=t=out:st={max(0, dur - .7)}:d=0.7', '-movflags', '+faststart', out], check=True)
    else: os.replace(silent, out); silent = None
    if progress: progress(1.)
    return out, silent
