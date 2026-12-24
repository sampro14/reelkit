"""Loading, enhancing and masking photos and clips."""
import cv2, hashlib, json, os, subprocess
import numpy as np

PHOTO = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif'}
VIDEO = {'.mp4', '.mov', '.m4v', '.webm', '.mkv'}
clip8 = lambda a: np.clip(a, 0, 255).astype(np.uint8)
kind_of = lambda p: 'photo' if os.path.splitext(p)[1].lower() in PHOTO else 'video' if os.path.splitext(p)[1].lower() in VIDEO else None


def probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'stream=width,height,color_transfer,r_frame_rate:stream_side_data=rotation:format=duration', '-of', 'json', path],
                       capture_output=True, text=True)
    if r.returncode: raise ValueError(f'cannot read video {os.path.basename(path)}: {r.stderr.strip()[:200]}')
    d = json.loads(r.stdout); s = d['streams'][0]
    w, h = s['width'], s['height']
    rot = next((x['rotation'] for x in s.get('side_data_list', []) if 'rotation' in x), 0)
    if abs(int(rot)) % 180 == 90: w, h = h, w
    a, b = s['r_frame_rate'].split('/')
    return dict(w=w, h=h, dur=float(d['format']['duration']), fps=float(a) / float(b), hdr=s.get('color_transfer') in ('arib-std-b67', 'smpte2084'))


def read_photo(path):
    if path.lower().endswith(('.heic', '.heif')):
        from pillow_heif import register_heif_opener; register_heif_opener()
        from PIL import Image, ImageOps
        return cv2.cvtColor(np.array(ImageOps.exif_transpose(Image.open(path)).convert('RGB')), cv2.COLOR_RGB2BGR)
    im = cv2.imread(path)
    if im is None: raise ValueError(f'cannot read photo {os.path.basename(path)}')
    return im


def _guided(I, p, r, eps):
    k = (2 * r + 1,) * 2; b = lambda a: cv2.blur(a, k)
    mi, mp = b(I), b(p); a = (b(I * p) - mi * mp) / (b(I * I) - mi * mi + eps)
    return b(a) * I + b(mp - a * mi)


def enhance(im, strength=1.0):
    """Relight and clean. Changes light, noise and colour only, never the shape of a face or body."""
    im = cv2.fastNlMeansDenoisingColored(im, None, 2, 4, 5, 15)
    l, a, b = cv2.split(cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_BGR2LAB)); l0 = l
    dark = float((l < 32).mean()); haze = float(np.percentile(l, 1))
    fill = strength * np.clip(5 + 16 * dark, 5, 13)
    lift = strength * np.clip((54 - l.mean()) * .35, -2, 7)
    base = _guided(l, l, 36, 90.); det = l - base
    n = base + fill * np.exp(-((base - 40) / 21) ** 2) + lift * np.sin(np.pi * np.clip(base / 100, 0, 1))
    if haze > 10: d = min(haze - 5, 12) * strength; n = (n - d) * 100 / (100 - d)
    l = n + det * 1.12; l = np.clip(l + .42 * (l - cv2.GaussianBlur(l, (0, 0), 1.2)), 0, 99)
    c = np.clip((l + 8) / (l0 + 8), .9, 1.3) ** .8 * 1.04; w = np.clip((b + 12) / 14, 0, 1) * .5
    a, b = a * c + .5 * w, b * c + 2 * w
    return clip8(cv2.cvtColor(cv2.merge([l, a, b]).astype(np.float32), cv2.COLOR_LAB2BGR) * 255)


_session = None
def person_mask(im):
    """255 where a person is, or None when the optional rembg package or its model is unavailable."""
    global _session
    try:
        from rembg import remove, new_session
        _session = _session or new_session('u2net_human_seg')
        m = remove(im, session=_session, only_mask=True)
    except Exception as e:
        print(f'  note: no person cutout ({type(e).__name__}); words will sit in front of people'); return None
    m = clip8((m.astype(np.float32) - 90) * 255 / 90)
    return m if (m > 128).mean() > .004 else None


def sky_mask(im, person=None, fast=False):
    """255 where sky is. Finds the horizon from the first strong edge below the top, then refines it by colour."""
    H, W = im.shape[:2]; w = 200 if fast else 288; h = int(H * w / W)
    s = cv2.GaussianBlur(cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA), (3, 3), 0)
    g = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY).astype(np.float32)
    G = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)); G[:2] = 0
    f = s.reshape(-1, 3).astype(np.float32); yy = np.arange(h)[:, None]; best = (-1, None)
    for t in np.linspace(12, 260, 14 if fast else 32):
        e = G > t; b = np.where(e.any(0), e.argmax(0), h); m = (yy < b[None]).reshape(-1)
        if m.mean() < .03 or m.mean() > .97: continue
        A, B = f[m], f[~m]; ca, cb = np.cov(A.T) + np.eye(3), np.cov(B.T) + np.eye(3)
        J = 1 / (2 * np.linalg.det(ca) + np.linalg.det(cb) + 2 * abs(np.linalg.eigvalsh(ca)[-1]) + abs(np.linalg.eigvalsh(cb)[-1]))
        if J > best[0]: best = (J, b)
    if best[1] is None: return None
    b = best[1]; top = np.median(b)
    if top < h * .05: return None
    gm = np.full((h, w), cv2.GC_BGD, np.uint8); lim = min(h, int(np.percentile(b, 90) + .10 * h))
    gm[:lim] = cv2.GC_PR_BGD; gm[yy < b[None]] = cv2.GC_PR_FGD
    if person is not None: gm[cv2.resize(person, (w, h)) > 128] = cv2.GC_BGD
    try: cv2.grabCut(s, gm, None, np.zeros((1, 65)), np.zeros((1, 65)), 2 if fast else 4, cv2.GC_INIT_WITH_MASK)
    except cv2.error: return None
    m = ((gm == cv2.GC_FGD) | (gm == cv2.GC_PR_FGD)).astype(np.uint8)
    n, lab = cv2.connectedComponents(m); keep = np.unique(lab[0]); m = (np.isin(lab, keep[keep > 0])).astype(np.uint8)
    if m.mean() < .04 or m[:3].max(0).mean() < .45: return None      # a bright strip such as a waterfall is not sky
    W2 = min(W, 540 if fast else 1100); H2 = int(H * W2 / W)
    I = cv2.cvtColor(cv2.resize(im, (W2, H2), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    q = _guided(I, cv2.resize(m.astype(np.float32), (W2, H2)), max(4, W2 // 130), 1e-4)
    q = cv2.resize(clip8((q - .35) * 255 / .3), (W, H))
    return cv2.multiply(q, cv2.bitwise_not(person), scale=1 / 255) if person is not None else q


def load_photo(path, work, crop=None, do_enhance=True):
    """Returns dict(im, person, sky). Results are cached in the work folder."""
    key = hashlib.md5(f'{path}{os.path.getmtime(path)}{crop}{do_enhance}v3'.encode()).hexdigest()[:12]; c = os.path.join(work, key)
    os.makedirs(work, exist_ok=True)
    if not os.path.exists(c + '_im.png'):
        im = read_photo(path); h, w = im.shape[:2]
        if crop: im = im[int(crop[1] * h):int(crop[3] * h), int(crop[0] * w):int(crop[2] * w)]
        h, w = im.shape[:2]; k = 1500 / min(h, w); k = min(k, 2.2) if k > 1 else max(k, 0.55)
        if min(h, w) < 1400 or min(h, w) > 2000: im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_LANCZOS4 if k > 1 else cv2.INTER_AREA)
        p = person_mask(im); s = sky_mask(im, p)
        if do_enhance: im = enhance(im)
        for n, a in (('person', p), ('sky', s)):
            if a is not None: cv2.imwrite(f'{c}_{n}.png', a)
        cv2.imwrite(c + '_im.png', im)
    rd = lambda n: cv2.imread(f'{c}_{n}.png', 0) if os.path.exists(f'{c}_{n}.png') else None
    return dict(im=cv2.imread(c + '_im.png'), person=rd('person'), sky=rd('sky'))


def load_clip(path, start, seconds, speed, short_side, frames):
    """Decodes exactly the frames a shot needs, with HDR converted and slow motion interpolated."""
    i = probe(path); need = seconds * speed
    if start + need > i['dur'] + .05:
        raise ValueError(f"{os.path.basename(path)}: shot needs {start:.1f}-{start + need:.1f}s but the clip is {i['dur']:.1f}s long")
    f = []
    if i['hdr']: f.append('zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p')
    k = max(short_side / min(i['w'], i['h']), .3); w, h = int(i['w'] * k) // 2 * 2, int(i['h'] * k) // 2 * 2
    f.append(f'scale={w}:{h}:flags=lanczos'); fps = 30 / speed
    f.append(f'minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1' if fps > i['fps'] * 1.15 else f'fps={fps}')
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', str(start), '-i', path, '-t', str(need + .3), '-an', '-vf', ','.join(f),
                          '-frames:v', str(frames), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
    out = []
    while len(out) < frames:
        b = p.stdout.read(w * h * 3)
        if len(b) < w * h * 3: break
        out.append(cv2.imencode('.jpg', np.frombuffer(b, np.uint8).reshape(h, w, 3), [1, 95])[1])
    p.stdout.close(); p.wait()
    if not out: raise ValueError(f'no frames decoded from {os.path.basename(path)}')
    return out + [out[-1]] * (frames - len(out))
