"""Storyboard format: defaults, checking and expansion."""
import os
from .media import kind_of, probe
from .styles import STYLES, LOOKS, TRANSITIONS

MOODS = ('cinematic', 'romantic', 'playful', 'none')
BEHIND = ('auto', 'person', 'sky', 'none'); ROLES = ('hero', 'small'); ENTER = ('rise', 'fade', 'pop', 'none')


class PlanError(ValueError):
    def __init__(s, errs): s.errs = errs; super().__init__('\n'.join('- ' + e for e in errs))


def _pt(v, name, errs, n=2):
    if v == 'person' and n == 2: return
    if not (isinstance(v, (list, tuple)) and len(v) == n and all(isinstance(q, (int, float)) and 0 <= q <= 1 for q in v)): errs.append(f'{name} must be {n} numbers from 0 to 1' + (', or "person"' if n == 2 else ''))


def normalise(plan, media_dir):
    """Checks a storyboard, fills in defaults and turns beats into frames. Raises PlanError listing every problem."""
    e = []; st = plan.get('style', 'cinematic')
    if st not in STYLES: raise PlanError([f'style must be one of {", ".join(STYLES)}'])
    S = STYLES[st]; P = dict(style=st, bpm=plan.get('bpm', S['bpm']), title=str(plan.get('title', 'reel')), seed=int(plan.get('seed', 7)))
    if not isinstance(P['bpm'], (int, float)) or not 60 <= P['bpm'] <= 180: raise PlanError(['bpm must be between 60 and 180'])
    P['music'] = {'mood': S['mood'], **(plan.get('music') or {})}
    if P['music']['mood'] not in MOODS: e.append(f'music.mood must be one of {", ".join(MOODS)}')
    if P['music'].get('file') and not os.path.exists(os.path.join(media_dir, os.path.basename(P['music']['file']))): e.append(f"music file {P['music']['file']} not found")
    A = {}
    for i, a in enumerate(plan.get('assets') or []):
        if not isinstance(a, dict) or not a.get('id') or not a.get('file'): e.append(f'assets[{i}] needs an id and a file'); continue
        f = os.path.join(media_dir, os.path.basename(a['file'])); k = kind_of(f)
        if not os.path.exists(f): e.append(f"asset {a['id']}: file {a['file']} not found"); continue
        if not k: e.append(f"asset {a['id']}: unsupported file type"); continue
        if a.get('crop'): _pt(a['crop'], f"asset {a['id']}: crop", e, 4)
        A[a['id']] = dict(path=f, kind=k, crop=a.get('crop'), enhance=a.get('enhance', True), dur=probe(f)['dur'] if k == 'video' else None)
    P['assets'] = A; shots = []
    for i, s in enumerate(plan.get('shots') or []):
        if s.get('kind') == 'montage':
            for j, it in enumerate(s.get('items') or []):
                shots.append({'beats': s.get('each', .5), 'zoom': [1.6, 1.64], 'in': 'cut', 'hit': 'tick', 'text': [], '_n': i, **it, '_montage': True})
        else: shots.append({**s, '_n': i})
    if not shots: e.append('shots is empty')
    t = 0.; out = []; spb = 60 / P['bpm']
    for s in shots:
        n = f"shot {s['_n'] + 1}"; k = s.get('kind', 'media'); b = s.get('beats', 4)
        if not isinstance(b, (int, float)) or not .25 <= b <= 32: e.append(f'{n}: beats must be 0.25 to 32'); b = 4
        f0 = round(t * 30); t += b * spb; q = dict(n=s['_n'] + 1, kind=k, f0=f0, N=max(1, round(t * 30) - f0), hit=s.get('hit', 'none'), tr=s.get('in', 'cut'), montage=s.get('_montage', False))
        if q['tr'] not in TRANSITIONS: e.append(f"{n}: in must be one of {', '.join(TRANSITIONS)}")
        if q['hit'] not in ('none', 'tick', 'small', 'big'): e.append(f'{n}: hit must be none, small or big')
        if k in ('media', 'prints'):
            a = s.get('asset')
            if a not in A: e.append(f'{n}: asset "{a}" is not in assets'); continue
            q.update(asset=a, look=s.get('look', S['look']), focus=s.get('focus', [.5, .5]), zoom=s.get('zoom', [1.0, 1.07]), fit=s.get('fit', 'cover'), start=float(s.get('start', 0)), speed=float(s.get('speed', 1)), flow=s.get('flow'))
            q['focus_to'] = s.get('focus_to', q['focus'])
            if q['look'] not in LOOKS: e.append(f"{n}: look must be one of {', '.join(LOOKS)}")
            if q['fit'] not in ('cover', 'extend', 'blur'): e.append(f'{n}: fit must be cover, extend or blur')
            _pt(q['focus'], f'{n}: focus', e); _pt(q['focus_to'], f'{n}: focus_to', e)
            z = q['zoom'] = [q['zoom']] * 2 if isinstance(q['zoom'], (int, float)) else q['zoom']
            if len(z) != 2 or not all(1 <= v <= 6 for v in z): e.append(f'{n}: zoom must be [from, to], each 1 to 6')
            if not .2 <= q['speed'] <= 4: e.append(f'{n}: speed must be 0.2 to 4')
            if A[a]['kind'] == 'video' and q['start'] + q['N'] / 30 * q['speed'] > A[a]['dur'] + .05:
                e.append(f"{n}: needs {q['start']:.1f}-{q['start'] + q['N'] / 30 * q['speed']:.1f}s of {a}, which is only {A[a]['dur']:.1f}s long. Start earlier, lower speed or use fewer beats")
            if q['flow'] and (A[a]['kind'] == 'video' or len(q['flow'].get('region', [])) < 3): e.append(f'{n}: flow needs a photo and a region of 3 or more points')
        elif k != 'black': e.append(f'{n}: kind must be media, black, montage or prints')
        if k == 'prints':
            q['items'] = s.get('items') or []
            if not 2 <= len(q['items']) <= 5: e.append(f'{n}: prints needs 2 to 5 items')
            for it in q['items']:
                if it.get('asset') not in A or A[it['asset']]['kind'] == 'video': e.append(f"{n}: print \"{it.get('asset')}\" must be a photo in assets")
        q['text'] = []
        for x in s.get('text') or []:
            x = {'role': 'hero', 'behind': 'auto', 'at': [0, 1], **x}; x.setdefault('enter', S['enter'] if x['role'] == 'hero' else 'fade')
            if not str(x.get('t', '')).strip(): e.append(f'{n}: a text has no words'); continue
            if x['role'] not in ROLES or x['behind'] not in BEHIND or x['enter'] not in ENTER: e.append(f"{n}: text \"{x['t']}\" has an unknown role, behind or enter value"); continue
            if x.get('y') is not None and not .05 <= x['y'] <= .95: e.append(f'{n}: text y must be 0.05 to 0.95')
            q['text'].append(x)
        out.append(q)
    P['shots'] = out; P['frames'] = round(t * 30)
    if t < 3 or t > 90: e.append(f'the reel is {t:.1f}s long; keep it between 3 and 90 seconds')
    if e: raise PlanError(e)
    return P
