"""Reelkit web app: upload, review the storyboard, render, download. Run: uvicorn server:app --app-dir app"""
import json, os, re, secrets, shutil, subprocess, sys, threading, time
from pathlib import Path
from queue import Queue
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, Body
from fastapi.responses import FileResponse, HTMLResponse

ROOT = Path(__file__).resolve().parent
KIT = ROOT.parent / 'reel-maker' / 'scripts'
sys.path.insert(0, str(KIT))
from reelkit.media import kind_of            # noqa: E402
from reelkit.plan import PlanError, normalise  # noqa: E402

DATA = Path(os.getenv('REELKIT_DATA', ROOT / 'data')); DATA.mkdir(parents=True, exist_ok=True)
MAX_FILES, MAX_MB, KEEP_HOURS = 20, 300, float(os.getenv('REELKIT_KEEP_HOURS', 24))
app = FastAPI(title='Reelkit'); jobs = Queue(); lock = threading.Lock()


def folder(rid):
    d = DATA / rid
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,40}', rid) or not d.is_dir(): raise HTTPException(404, 'Reel not found. It may have expired.')
    return d


def state(d, **kw):
    with lock:
        f = d / 'state.json'; s = json.loads(f.read_text()) if f.exists() else {}
        if kw: s.update(kw); t = d / 'state.tmp'; t.write_text(json.dumps(s)); t.replace(f)
        return s


def run(d, *args):
    """The engine runs as its own process, so a bad file can never take the server down."""
    p = subprocess.Popen([sys.executable, '-m', 'reelkit', *args], cwd=d, env={**os.environ, 'PYTHONPATH': str(KIT)}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); log = []
    for line in p.stdout:
        line = line.strip(); log.append(line); m = re.fullmatch(r'(\d+)%', line)
        if m: state(d, progress=int(m[1]))
    if p.wait():
        (d / 'error.log').write_text('\n'.join(log)); known = next((l for l in reversed(log) if l.startswith('ValueError: ')), None)
        raise RuntimeError(known[12:] if known else 'Something went wrong while making this reel. Details are in error.log.')
    return log


def work():
    while True:
        rid, job = jobs.get(); d = DATA / rid
        if not d.is_dir(): continue
        try:
            s = state(d)
            if job == 'draft':
                state(d, status='planning'); log = run(d, 'draft', 'media', '-o', 'plan.json', '--style', s['style'], '--brief', s['brief']); state(d, planner=log[-1].split('written by ')[-1])
            if job in ('draft', 'preview'):
                state(d, status='previewing'); log = run(d, 'sheet', 'plan.json', 'media', '-o', 'sheet.jpg', '--tiles', 'tiles'); state(d, status='review', notes=[l[5:] for l in log if l.startswith('WARN ')], rev=time.time())
            if job == 'render':
                state(d, status='rendering', progress=0); run(d, 'render', 'plan.json', 'media', '-o', 'reel.mp4'); state(d, status='done', rev=time.time())
        except Exception as e: state(d, status='failed', error=str(e)[:400])


def sweep():
    while True:
        for d in DATA.iterdir():
            if d.is_dir() and time.time() - d.stat().st_mtime > KEEP_HOURS * 3600: shutil.rmtree(d, ignore_errors=True)
        time.sleep(900)


for f in (work, sweep): threading.Thread(target=f, daemon=True).start()


@app.get('/', response_class=HTMLResponse)
def home(): return (ROOT / 'index.html').read_text()


@app.post('/api/reels')
def create(files: list[UploadFile] = File(...), style: str = Form('cinematic'), brief: str = Form(''), consent: bool = Form(False)):
    if style not in ('cinematic', 'story', 'cute'): raise HTTPException(400, 'Unknown style.')
    if not consent: raise HTTPException(400, 'Please confirm that everyone in the photos is happy to be in a reel.')
    if not 1 <= len(files) <= MAX_FILES: raise HTTPException(400, f'Add 1 to {MAX_FILES} files.')
    rid = secrets.token_urlsafe(16); d = DATA / rid; (d / 'media').mkdir(parents=True); size = 0
    try:
        for i, f in enumerate(files):
            ext = os.path.splitext(f.filename or '')[1].lower()
            if not kind_of('x' + ext): raise HTTPException(400, f'{f.filename}: this file type is not supported.')
            with open(d / 'media' / f'{i + 1:02d}{ext}', 'wb') as o:
                while b := f.file.read(1 << 20):
                    size += len(b); o.write(b)
                    if size > MAX_MB << 20: raise HTTPException(413, f'Uploads are limited to {MAX_MB} MB in total.')
    except HTTPException: shutil.rmtree(d, ignore_errors=True); raise
    state(d, status='queued', style=style, brief=brief[:1500], progress=0); jobs.put((rid, 'draft')); return {'id': rid}


@app.get('/api/reels/{rid}')
def get(rid: str):
    d = folder(rid); s = state(d); s.pop('brief', None)
    if (d / 'plan.json').exists(): s['plan'] = json.loads((d / 'plan.json').read_text())
    return s


def idle(d):
    if state(d)['status'] not in ('review', 'done', 'failed'): raise HTTPException(409, 'Still working on this reel. Try again in a moment.')


@app.put('/api/reels/{rid}/plan')
def edit(rid: str, plan: dict = Body(...)):
    d = folder(rid); idle(d)
    try: normalise(plan, str(d / 'media'))
    except PlanError as e: raise HTTPException(422, e.errs)
    except (TypeError, AttributeError, KeyError, ValueError): raise HTTPException(422, ['The storyboard has the wrong shape.'])
    (d / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=1)); state(d, status='queued'); jobs.put((rid, 'preview')); return {'ok': True}


@app.post('/api/reels/{rid}/render')
def render(rid: str):
    d = folder(rid); idle(d)
    if not (d / 'plan.json').exists(): raise HTTPException(409, 'There is no storyboard yet.')
    state(d, status='queued'); jobs.put((rid, 'render')); return {'ok': True}


@app.get('/api/reels/{rid}/files/{name}')
def files(rid: str, name: str):
    d = folder(rid)
    if name not in ('reel.mp4', 'reel_silent.mp4') and not re.fullmatch(r'shot_\d{1,3}\.jpg', name): raise HTTPException(404)
    p = d / 'tiles' / name if name.endswith('.jpg') else d / name
    if not p.exists(): raise HTTPException(404)
    return FileResponse(p, filename=name if name.endswith('.mp4') else None, content_disposition_type='inline')


@app.delete('/api/reels/{rid}')
def delete(rid: str): d = folder(rid); idle(d); shutil.rmtree(d, ignore_errors=True); return {'ok': True}
