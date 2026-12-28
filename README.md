# Reelkit

[![CI](https://github.com/sampro14/reelkit/actions/workflows/ci.yml/badge.svg)](https://github.com/sampro14/reelkit/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-slategray)](LICENSE)

**Photos and clips in, a finished vertical reel out, cut to music written for it.**

<img src="docs/demo.gif" alt="A 13-second sample reel: four landscapes with large words that sit behind the skyline" width="270" />

Any LLM that reads images can write the storyboard. The engine then does the camera moves, tucks words behind the skyline, and composes original music on the storyboard's own cuts. One engine, used two ways:

- `app/`: a web app. People upload, edit the storyboard, and download the reel. Works with Claude, GPT, Gemini, a local model, or your own.
- `reel-maker/`: the same engine packaged as a Claude skill.

```
photos, clips -> inspect -> storyboard (JSON) -> preview -> render -> reel.mp4 + reel_silent.mp4
                            any LLM or template  you edit
```

## Run the app

Needs Python 3.11+ and ffmpeg.

```bash
pip install -r app/requirements.txt
export ANTHROPIC_API_KEY=...      # optional (or `ant auth login`); without an LLM a simple template writes the storyboard
uvicorn server:app --app-dir app --port 8000
```

Open http://localhost:8000. With Docker: `docker build -t reelkit . && docker run -p 8000:8000 -e ANTHROPIC_API_KEY -e REELKIT_PROVIDER -e REELKIT_MODEL -v reelkit:/data reelkit`

| Setting | Default | |
|---|---|---|
| `REELKIT_PROVIDER` | Claude if `ANTHROPIC_API_KEY` is set, else the template | Which LLM writes storyboards. `none` forces the template |
| `REELKIT_MODEL` | the provider's default | Model that writes storyboards |
| `REELKIT_API_KEY`, `REELKIT_BASE_URL` | the provider's own | Override the key or endpoint |
| `REELKIT_MAX_TOKENS` | 16000 | Output limit per request |
| `REELKIT_DATA` | `app/data` | Uploads and results |
| `REELKIT_KEEP_HOURS` | 24 | Everything is deleted after this |

## Choosing the LLM

Storyboards go through one interface (`reelkit/llm`), and a factory builds the provider by name. `python -m reelkit providers` lists them all.

```bash
export REELKIT_PROVIDER=openai OPENAI_API_KEY=...                       # GPT (default gpt-5.5)
export REELKIT_PROVIDER=gemini GEMINI_API_KEY=...                       # Gemini (default gemini-flash-latest)
export REELKIT_PROVIDER=ollama REELKIT_MODEL=qwen2.5vl                  # local; also lmstudio, vllm
export REELKIT_PROVIDER=openrouter OPENROUTER_API_KEY=... REELKIT_MODEL=...   # also groq, mistral, together, xai, fireworks
export REELKIT_PROVIDER=openai-compatible REELKIT_BASE_URL=https://.../v1 REELKIT_MODEL=...   # any OpenAI-style server
export REELKIT_PROVIDER=litellm REELKIT_MODEL=bedrock/...               # anything LiteLLM reaches (pip install litellm)
export REELKIT_PROVIDER=mypackage.llm:MyProvider                        # your own class
```

Photos are only sent to a provider someone named: a stray `OPENAI_API_KEY` alone never switches the planner. Choose a model that can read images.

To add a provider, subclass `LLMProvider` and translate the neutral `Message` / `Text` / `Image` / `ToolCall` / `ToolResult` types in `_send`:

```python
from reelkit import llm

@llm.register_provider('acme')
class Acme(llm.LLMProvider):
    label, default_model, key_env = 'Acme', 'acme-vision-1', ('ACME_API_KEY',)
    def _send(self, system, messages, tool) -> llm.Reply: ...
```

A service with an OpenAI-compatible endpoint needs one line: `llm.openai_compatible('acme', 'Acme', 'https://api.acme.ai/v1', ['ACME_API_KEY'])`.

## Use the engine directly

```bash
export PYTHONPATH=reel-maker/scripts
python -m reelkit inspect media
python -m reelkit draft media --style story --brief "our trip"   # --provider gemini --model ...
python -m reelkit sheet plan.json media
python -m reelkit render plan.json media
```

To rebuild the sample reel above, with no API key:

```bash
python -m reelkit render examples/four-skies/plan.json examples/four-skies/media -o four-skies.mp4
```

Its four pictures are drawn by code, not photographs, and its storyboard is written by hand.

The storyboard format is in `reel-maker/references/storyboard.md`. The app's planner sends the LLM the same guide, so improving it improves both.

## Code map

| File | Job |
|---|---|
| `media.py` | Reading (HDR, rotation), relighting, person and sky cutouts, clip slow motion |
| `plan.py` | Checks a storyboard and reports every problem at once |
| `engine.py` | Camera, words, transitions, finishing, encoding |
| `music.py` | Original music written to the storyboard's own cuts |
| `planner.py` | LLM planner that repairs its own mistakes, plus the offline template |
| `llm/` | Provider interface (`base.py`), registry and factory (`factory.py`), adapters (`providers/`) |

`pytest tests` runs the checks.

## Before opening it to the public

It has no logins, payments or rate limits, and makes one reel at a time. Anyone with a reel's link can open it until it is deleted. Add accounts, a job queue with separate workers, object storage, abuse reporting for uploaded photos, and a privacy policy. Check the licence of the person-cutout model (`u2net_human_seg`, via rembg) for commercial use.

## Licence

[MIT](LICENSE). The bundled fonts are under the SIL Open Font License 1.1, see [their licence note](reel-maker/assets/fonts/LICENSE.txt).
