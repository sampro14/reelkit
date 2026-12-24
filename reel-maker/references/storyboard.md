# Storyboard guide

A storyboard is one JSON file. Lengths are in beats, so every cut lands on the music. At 120 bpm one beat is 0.5 seconds.

## Contents
1. Structure that works
2. Format
3. Shot options
4. Words
5. Choosing focus and zoom
6. Example

## 1. Structure that works

A reel is one idea told in 15 to 25 seconds, with 5 to 9 main shots. Find the idea first: a contrast (less noise, more sky), a set (water, earth, fire, wind), or a small story (him, her, us). Every word on screen should belong to that idea. If the words would work on anyone's photos, look at these photos again.

| Part | Beats | Job |
|---|---|---|
| Hook | 4-6 | A question or tension in the first 2 seconds. A `cold` look or a close-up that pulls back works well |
| First big hit | 4 | Colour arrives, the first hero word lands, the music drops. `"hit": "big"` |
| Build | 3-4 each | One hero word per shot, a different transition each time |
| Montage | 0.5 per item | 4-6 fast close-ups of faces and details. Optional |
| Black | 1 | A breath before the ending. Only in `cinematic` |
| Ending | 8-13 | The strongest picture, the word everything led to, held long enough to feel it. `"hit": "big"` |

Give the last big hit to the best picture. Use exactly two `big` hits in `cinematic`: the music drops on the first and lifts on the second. `story` and `cute` need only one or none; keep them gentler, with `dissolve` and plain cuts.

## 2. Format

```json
{
  "title": "short name",
  "style": "cinematic | story | cute",
  "bpm": 120,
  "music": {"mood": "cinematic | romantic | playful | none"},
  "assets": [{"id": "falls", "file": "IMG_1.jpg", "crop": [0, 0.11, 1, 0.78]}],
  "shots": []
}
```

- `bpm` and `music` are optional; each style has a good default (120, 90, 100).
- `crop` is `[left, top, right, bottom]` from 0 to 1. Use it to cut names, chats and buttons out of screenshots.
- `music.file` uses a track the person supplied and has the right to use; set `bpm` to match it and `music.start` in seconds.

| Style | Feels like | Good for |
|---|---|---|
| `cinematic` | Big condensed capitals, film colour, grain, hard hits | Travel, solo, fitness, launches |
| `story` | Large italic serif, warm light, soft guitar | Couples, family, weddings, memories |
| `cute` | Puffy rounded letters, pastel colour, bouncy tune | Friends, pets, kids' parties, bloopers |

## 3. Shot options

| Field | Values | Notes |
|---|---|---|
| `asset` | an asset id | Photo or clip |
| `beats` | 0.25-32 | |
| `kind` | `media` (default), `montage`, `prints`, `black` | |
| `focus`, `focus_to` | `[x, y]` 0-1, or `"person"` | Where the camera looks at the start and end. `"person"` finds the person in a photo, and their head when zoomed in |
| `zoom` | `[from, to]` 1-6 | 1 fills the screen exactly |
| `look` | `teal_orange`, `warm`, `pastel`, `cold`, `mono`, `fire`, `natural` | Defaults to the style's own |
| `in` | `cut`, `whip_left`, `whip_right`, `whip_up`, `zoom`, `spin`, `flash`, `dissolve`, `iris`, `heart`, `fade` | How this shot arrives |
| `hit` | `none`, `small`, `big` | Shake and flash, and where the music lands |
| `fit` | `cover`, `extend`, `blur` | `extend` continues the sky above a landscape clip. `blur` frames the picture on a blurred copy; good for screenshots and wide groups |
| `start`, `speed` | seconds, 0.2-4 | Clips only. 0.5 is slow motion. The shot uses beats x 60 / bpm x speed seconds of the clip |
| `flow` | `{"region": [[x, y], ...], "speed": 0.2, "dir": [0, 1]}` | Photos only. Makes water, cloud or smoke move inside the region. Trace the water loosely; people are left out automatically |

`montage` takes `each` (beats) and `items`, each with `asset`, `focus`, `zoom` and `look`.
`prints` drops 2 to 5 photos onto a blurred `asset` like polaroids. Each item takes `asset`, `focus`, `zoom`. A warm ending for `story`.

## 4. Words

```json
"text": [{"t": "water"}, {"t": "find yours", "role": "small", "at": [0.55, 1]}]
```

- `role`: `hero` (huge, one or two words) or `small` (a quiet line).
- Leave `y` out for heroes. The engine tucks the word behind the skyline or the person's head and keeps it readable. Set `y` (0-1, centre of the word) only to fix something you saw in the preview.
- `behind`: `auto` (default), `person`, `sky`, `none`.
- `width` (0-1 of the screen) and `x` for a smaller word off to one side, for example beside a face in a selfie.
- `at`: `[from, to]` as parts of the shot. Let the ending word arrive late, around 0.3.
- Instagram covers the bottom fifth and the very top. Keep words between y 0.08 and 0.80.
- Hindi in Devanagari works. Other Indian scripts have no font bundled yet.

## 5. Choosing focus and zoom

Read positions off the grid lines drawn on the contact sheet: they sit at 0.25, 0.5 and 0.75. For a hero word above someone, keep `zoom` near 1 so there is room over their head. For montage close-ups, put `focus` on the face and zoom 1.8-3. Small photos (under 1000 pixels wide) go soft beyond zoom 2. End zooms gently (1.0 to 1.07); a large move such as 1.9 to 1.02 is a reveal, so use it once or twice.

## 6. Example

```json
{
  "title": "balance", "style": "cinematic",
  "assets": [{"id": "falls", "file": "falls.jpg"}, {"id": "bridge", "file": "bridge.jpg"}, {"id": "valley", "file": "valley.mov"}, {"id": "yoga", "file": "yoga.jpg"}],
  "shots": [
    {"asset": "falls", "beats": 6, "in": "fade", "look": "cold", "focus": [0.7, 0.15], "focus_to": [0.5, 0.5], "zoom": [1.9, 1.02], "text": [{"t": "four elements.", "role": "small", "y": 0.36, "at": [0.15, 0.8]}]},
    {"asset": "falls", "beats": 4, "hit": "big", "text": [{"t": "water"}]},
    {"asset": "bridge", "beats": 4, "in": "whip_up", "hit": "small", "text": [{"t": "earth"}]},
    {"asset": "yoga", "beats": 3, "in": "zoom", "hit": "small", "look": "fire", "focus": [0.85, 0.25], "zoom": [1.7, 1.85], "text": [{"t": "fire", "behind": "none", "y": 0.62}]},
    {"asset": "valley", "beats": 7, "in": "whip_left", "hit": "small", "fit": "extend", "text": [{"t": "wind"}]},
    {"kind": "montage", "each": 0.5, "items": [{"asset": "falls", "focus": [0.45, 0.42], "zoom": [1.8, 1.85]}, {"asset": "bridge", "focus": [0.7, 0.48], "zoom": [2.2, 2.25], "look": "mono"}]},
    {"kind": "black", "beats": 1},
    {"asset": "yoga", "beats": 13, "hit": "big", "focus": [0.55, 0.57], "focus_to": [0.55, 0.5], "zoom": [1.8, 1.02], "text": [{"t": "balance", "at": [0.3, 1]}, {"t": "find yours", "role": "small", "y": 0.8, "at": [0.55, 1]}]}
  ]
}
```
