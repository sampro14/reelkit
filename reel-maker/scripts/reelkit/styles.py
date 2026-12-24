"""Visual styles, colour looks and transitions."""
import cv2, os
import numpy as np
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'assets', 'fonts')
TRANSITIONS = ('cut', 'whip_left', 'whip_right', 'whip_up', 'zoom', 'spin', 'flash', 'dissolve', 'iris', 'heart', 'fade')

STYLES = {
    'cinematic': dict(hero='Anton', small='SpaceMono', upper=True, fill=(255, 251, 242), look='teal_orange', bpm=120, mood='cinematic', enter='rise', grain=.45, vig=.42, shake=1., flash=1., leak=0, width=.88, small_size=52),
    'story': dict(hero='InstrumentSerif-Italic', small='Caveat', upper=False, fill=(255, 249, 237), look='warm', bpm=90, mood='romantic', enter='rise', grain=.0, vig=.14, shake=0., flash=.35, leak=.8, width=.80, small_size=84),
    'cute': dict(hero='Baloo2', small='GochiHand', upper=False, fill=(255, 247, 236), stroke=(255, 102, 158), look='pastel', bpm=100, mood='playful', enter='pop', grain=.0, vig=.0, shake=0., flash=.0, leak=0, width=.74, small_size=84),
}
_x = np.arange(256) / 255.; _c = lambda a: np.clip(a, 0, 255).astype(np.uint8)
_s = _x + .058 * np.sin(2 * np.pi * (_x - .5))
_sat = lambda im, k: cv2.addWeighted(im, k, cv2.cvtColor(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR), 1 - k, 0)
_lut = lambda b, g, r: np.dstack([_c(255 * b), _c(255 * g), _c(255 * r)])
_TO = _lut(_s + .045 * (1 - _x) ** 2 * (_x > 0) - .075 * _x ** 2, _s, _s - .03 * (1 - _x) ** 2 + .035 * _x)
_y = (.10 + .9 * _x) * (.12 + .88 * _x) * .92; _COLD = _lut(_y * 1.08 + .035, _y * 1.02 + .016, _y * .9)
_WARM = _lut(_x * .965, _x + .012 * np.sin(np.pi * _x), np.clip(_x * 1.01 + .02 * np.sin(np.pi * _x), 0, 1))
_p = .05 + .95 * _x ** .86; _PAS = _lut(_p * .99 + .016, _p, _p + .027)
_FB, _FG, _FR = (_c(255 * v) for v in (np.clip((_x - .35) / .65, 0, 1) ** 2.2 * .8, np.clip((_x - .12) / .88, 0, 1) ** 1.35 * .93, np.clip(_x * 1.45, 0, 1) ** .9))
def _fire(im): g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY); return np.dstack([cv2.LUT(g, _FB), cv2.LUT(g, _FG), cv2.LUT(g, _FR)])
LOOKS = {
    'natural': lambda im: im,
    'teal_orange': lambda im: _sat(cv2.LUT(im, _TO), .92),
    'warm': lambda im: cv2.LUT(im, _WARM),
    'pastel': lambda im: _sat(cv2.LUT(im, _PAS), .94),
    'cold': lambda im: cv2.LUT(_sat(im, .35), _COLD),
    'mono': lambda im: _sat(cv2.LUT(im, np.dstack([_c(255 * _s)] * 3)), 0),
    'fire': _fire,
}
