"""Commands: inspect, check, sheet, render."""
import argparse, json, math, os, sys, time
import cv2, numpy as np
from . import media
from .plan import normalise, PlanError


def inspect(d, out):
    """Contact sheets of everything in a folder, with sizes and clip times, for planning."""
    os.makedirs(out, exist_ok=True); info = []; tiles = []
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f); k = media.kind_of(p)
        if not k: continue
        if k == 'photo':
            im = media.read_photo(p); h, w = im.shape[:2]; info.append(dict(file=f, kind=k, width=w, height=h)); t = cv2.resize(im, (int(w * 460 / h), 460), interpolation=cv2.INTER_AREA)
            for q in (.25, .5, .75): cv2.line(t, (int(t.shape[1] * q), 0), (int(t.shape[1] * q), 459), (255, 255, 255), 1); cv2.line(t, (0, int(460 * q)), (t.shape[1], int(460 * q)), (255, 255, 255), 1)
            bar = np.zeros((26, t.shape[1], 3), np.uint8); cv2.putText(bar, f[-int(t.shape[1] / 10):], (4, 18), 0, .48, (0, 255, 255), 1, cv2.LINE_AA); tiles.append(np.vstack([bar, t]))
        else:
            i = media.probe(p); info.append(dict(file=f, kind=k, width=i['w'], height=i['h'], seconds=round(i['dur'], 2), fps=round(i['fps'], 2), hdr=i['hdr']))
            import subprocess; n = min(48, max(8, int(i['dur'] * 4))); r = n / i['dur']; s = os.path.join(out, os.path.splitext(f)[0] + '_frames.jpg')
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-an', '-vf', f'fps={r},scale=200:-2', '-f', 'image2pipe', '-c:v', 'bmp', '-'], capture_output=True).stdout; fr = []; o = 0
            while o < len(raw): sz = int.from_bytes(raw[o + 2:o + 6], 'little'); fr.append(cv2.imdecode(np.frombuffer(raw[o:o + sz], np.uint8), 1)); o += sz
            for j, a in enumerate(fr): cv2.putText(a, f'{j / r:.2f}', (5, 20), 0, .55, (0, 0, 0), 4); cv2.putText(a, f'{j / r:.2f}', (5, 20), 0, .55, (0, 255, 255), 1)
            c = 8; fr += [np.zeros_like(fr[0])] * (-len(fr) % c); cv2.imwrite(s, np.vstack([np.hstack(fr[j:j + c]) for j in range(0, len(fr), c)]))
    if tiles:
        rows = []; row = []; x = 0
        for t in tiles:
            if x + t.shape[1] > 2000 and row: rows.append(row); row = []; x = 0
            row.append(t); x += t.shape[1]
        rows.append(row); w = max(sum(t.shape[1] for t in r) for r in rows); cv2.imwrite(os.path.join(out, 'photos.jpg'), np.vstack([np.hstack(r + [np.zeros((486, w - sum(t.shape[1] for t in r), 3), np.uint8)]) for r in rows]))
    json.dump(info, open(os.path.join(out, 'media.json'), 'w'), indent=1); return info


def main(argv=None):
    a = argparse.ArgumentParser(prog='reelkit'); s = a.add_subparsers(dest='cmd', required=True)
    q = s.add_parser('draft'); q.add_argument('media'); q.add_argument('-o', '--out', default='plan.json'); q.add_argument('--style', default='cinematic'); q.add_argument('--brief', default='')
    q.add_argument('--provider', help='LLM provider name or module:Class (default: REELKIT_PROVIDER, else Claude if its key is set)'); q.add_argument('--model', help='model id (default: REELKIT_MODEL, else the provider default)')
    s.add_parser('providers', help='list the LLM providers that can write storyboards')
    q = s.add_parser('inspect'); q.add_argument('media'); q.add_argument('-o', '--out', default='inspect')
    for c in ('check', 'sheet', 'render'):
        q = s.add_parser(c); q.add_argument('plan'); q.add_argument('media'); q.add_argument('-w', '--work', default='work')
        if c != 'check': q.add_argument('-o', '--out', default='sheet.jpg' if c == 'sheet' else 'reel.mp4')
        if c == 'sheet': q.add_argument('--tiles', help='also save one picture per shot in this folder')
        if c == 'render': q.add_argument('--draft', action='store_true', help='half size, much faster')
    o = a.parse_args(argv)
    if o.cmd == 'inspect': print(json.dumps(inspect(o.media, o.out), indent=1)); return 0
    if o.cmd == 'providers':
        from .llm import detect, list_providers
        cur = detect(); print(f'in use: {cur or "the built-in template"}\n')
        for p in list_providers(): print(f"{'*' if p['ready'] else ' '} {p['name']:<18} {p['label']:<18} {p['model']:<22} key: {p['key']}" + (f"  aka {', '.join(p['aliases'])}" if p['aliases'] else ''))
        print('\n* ready to use. Choose with REELKIT_PROVIDER or --provider; any module:Class works too.'); return 0
    if o.cmd == 'draft':
        from .planner import draft
        p, how = draft(o.media, o.style, o.brief, o.provider, o.model); json.dump(p, open(o.out, 'w'), indent=1, ensure_ascii=False); print(f'{o.out} written by {how}'); return 0
    try: P = normalise(json.load(open(o.plan)), o.media)
    except (PlanError, json.JSONDecodeError) as e: print(f'The storyboard needs fixing:\n{e}'); return 2
    print(f"storyboard ok: {len(P['shots'])} shots, {P['frames'] / 30:.1f}s at {P['bpm']} bpm")
    if o.cmd == 'check': return 0
    from .engine import Reel, render
    t = time.time(); R = Reel(P, o.media, o.work, 540 if o.cmd == 'sheet' or o.draft else 1080)
    for n in dict.fromkeys(R.notes): print('  WARN', n)
    if o.cmd == 'sheet': o.tiles and os.makedirs(o.tiles, exist_ok=True); R.sheet(o.out, tiles=o.tiles); print(f'{o.out} ({time.time() - t:.0f}s)')
    else:
        last = [0]
        def pr(p):
            if p - last[0] >= .2 or p == 1: last[0] = p; print(f'  {p:.0%}', flush=True)
        out, sil = render(R, o.out, pr, media_dir=o.media); print(f'{out}' + (f' and {sil}' if sil else '') + f' ({time.time() - t:.0f}s)')
    return 0
