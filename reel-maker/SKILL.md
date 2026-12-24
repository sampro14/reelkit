---
name: reel-maker
description: Turns a person's own photos and video clips into a finished vertical reel for Instagram Reels, WhatsApp Status, YouTube Shorts or TikTok, with a planned story, relit pictures, words tucked behind people and mountains, beat-synced transitions, colour grading and original music. Use this whenever someone shares photos or clips and wants a reel, edit, short, status, slideshow, montage, travel or couple video, or asks for an aesthetic, cinematic, cute or trending edit, even if they only say "make something nice with these" or "now do the same for this".
---

# Reel maker

Make a reel that feels directed. The engine in `scripts/reelkit` handles light, cutouts, camera, transitions, words, music and encoding. Your job is what it can't do: look at the pictures, find the idea, and judge the preview.

## Set up

Work in a fresh folder. Copy the person's files into `media/` with short plain names (`falls.jpg`, `arms.mov`), so a storyboard stays readable.

```bash
export PYTHONPATH=<this skill>/scripts
pip install -r <this skill>/scripts/requirements.txt   # add --break-system-packages if asked; needs ffmpeg
python3 -m reelkit inspect media -o inspect
```

`rembg` cuts people out so words can sit behind them, and downloads a model on first use. If either is blocked, everything still works, with words in front.

## 1. Look

Open `inspect/photos.jpg` and every `inspect/*_frames.jpg`. Note the strongest picture (that is the ending), the best second of each clip, open sky or empty space for big words, and anything to crop out: chat names, buttons, clutter. The grid lines mark 0.25, 0.5 and 0.75, so you can read positions straight off.

## 2. Plan

Read `references/storyboard.md`, then write `plan.json`. Decide the idea before any shot: say it in one sentence, such as "four elements, and he is the balance". A reel with one clear idea beats one with more effects.

Take the mood from the person's words. Couples and family suit `story`, travel and solo suit `cinematic`, friends and bloopers suit `cute`. If they asked for something particular, that wins.

Say what you see, not what you guess. Don't name a relationship, place or date on screen unless the person told you.

## 3. Preview and fix

```bash
python3 -m reelkit check plan.json media     # lists every mistake at once
python3 -m reelkit sheet plan.json media -o sheet.jpg
```

Open `sheet.jpg` and act on each `WARN` line. Look for words that cover a face, letters lost behind a ridge, heads cut off, two similar shots in a row, and skin that looks too orange (use `"look": "natural"` or `warm` on that shot). Fix the plan and run it again; it takes seconds, while a full render takes minutes. Usually one or two rounds is enough.

## 4. Render

```bash
python3 -m reelkit render plan.json media -o reel.mp4
```

This gives `reel.mp4` with original music and `reel_silent.mp4`, which keeps a silent audio track because some phones won't save a video without one. Allow several minutes on two cores. `--draft` renders at half size.

Pull three or four full-size frames with `ffmpeg -ss` and look at them before sending both files.

## 5. Hand over

Keep it short: the story in a few lines, what you changed in their pictures, and the time in seconds where the big hit lands, so they can line up a song in Instagram. You can't hear the track, so ask them to play it once. If someone else is recognisable, suggest checking they are happy to be posted.

## Things that matter

- **Songs.** Don't download a commercial song or put one into the file. Suggest titles and let them add the song in Instagram, where it is licensed. For a business account, suggest royalty-free music: a song being in the app's library does not by itself clear it for advertising. If they supply a track they have rights to, use `music.file`.
- **Faces and bodies.** The engine changes light, colour and sharpness only. Keep it that way: no reshaping, skin lightening, or placing people somewhere they weren't.
- **Originals.** Work on copies, and say when a source is small or a screenshot, because the original from their camera roll will look better.
- **Changes.** When they ask for a tweak, edit the same `plan.json`, so the parts they liked stay the same.
- **No good pictures for the idea?** `python3 -m reelkit draft media --style story` writes a plain starting plan. Treat it as a skeleton and replace its stock words.
