import json, os, subprocess, sys
import cv2, numpy as np, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'reel-maker', 'scripts'))
from reelkit import media
from reelkit.engine import Reel, render
from reelkit.plan import normalise, PlanError
from reelkit.planner import template


@pytest.fixture(scope='module')
def lib(tmp_path_factory):
    d = tmp_path_factory.mktemp('m'); r = np.random.default_rng(1)
    for i in range(4):
        im = np.zeros((800, 600, 3), np.uint8); im[:] = (225, 170, 110); x = np.arange(600); y = (420 + 60 * np.sin(x / 90 + i)).astype(int)
        for c in x: im[y[c]:, c] = r.integers(30, 90, (800 - y[c], 3))
        cv2.imwrite(str(d / f'p{i}.jpg'), im)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=640x480:r=24:d=3', '-pix_fmt', 'yuv420p', str(d / 'v.mp4')], check=True); return str(d)


def test_sky_follows_horizon(lib):
    m = media.sky_mask(cv2.imread(lib + '/p0.jpg')); assert m[:300].mean() > 240 and m[560:].mean() < 10


def test_no_sky_indoors(): assert media.sky_mask(np.random.default_rng(0).integers(0, 255, (400, 300, 3), np.uint8)) is None


def test_reports_every_problem(lib):
    with pytest.raises(PlanError) as e: normalise(dict(assets=[dict(id='v', file='v.mp4')], shots=[dict(asset='v', beats=20), dict(asset='nope'), dict(asset='v', look='x', **{'in': 'y'})]), lib)
    assert len(e.value.errs) >= 4 and any('only 3.0s long' in x for x in e.value.errs)


def test_cannot_leave_media_folder(lib):
    with pytest.raises(PlanError): normalise(dict(assets=[dict(id='a', file='../../../etc/passwd')], shots=[dict(asset='a')]), lib)


@pytest.mark.parametrize('style', ['cinematic', 'story', 'cute'])
def test_template_renders(lib, tmp_path, style):
    p = template(lib, style); R = Reel(normalise(p, lib), lib, str(tmp_path / 'w'), 180); out, sil = render(R, str(tmp_path / 'r.mp4'), media_dir=lib)
    for f in (out, sil):
        j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,height,nb_frames', '-of', 'json', f], capture_output=True, text=True).stdout)['streams']
        assert {s['codec_type'] for s in j} == {'video', 'audio'} and int(j[0]['nb_frames']) == R.P['frames']


def test_hero_word_tucks_but_stays_readable(lib, tmp_path):
    R = Reel(normalise(dict(assets=[dict(id='a', file='p0.jpg')], shots=[dict(asset='a', beats=8, text=[dict(t='earth')])]), lib), lib, str(tmp_path), 360); o = R.shots[0]['_t'][0]
    assert o['mode'] == 'sky' and not R.notes


GOOD = dict(title='x', style='cute', assets=[dict(id='a', file='p0.jpg')], shots=[dict(asset='a', beats=8)])
BAD = dict(GOOD, shots=[dict(asset='missing', beats=8)])


def ns(**k):
    import types; return types.SimpleNamespace(**k)


def test_factory_builds_registered_presets_and_import_paths(monkeypatch):
    from reelkit import llm
    for k in ('REELKIT_PROVIDER', 'REELKIT_MODEL', 'REELKIT_BASE_URL', 'REELKIT_API_KEY', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN'): monkeypatch.delenv(k, raising=False)
    p = llm.create_provider('ollama', model='llava'); assert p.base_url == 'http://localhost:11434/v1' and p.label == 'Ollama'
    assert type(llm.create_provider('claude')).name == 'anthropic'
    assert llm.get_provider_class('reelkit.llm.providers.gemini_provider:GeminiProvider').name == 'gemini'
    with pytest.raises(llm.ConfigError, match='unknown provider'): llm.create_provider('nope')
    with pytest.raises(llm.ConfigError, match='REELKIT_MODEL'): llm.create_provider('groq', api_key='k')
    with pytest.raises(llm.ConfigError, match='OPENAI_API_KEY'): llm.create_provider('openai')
    assert llm.detect() is None  # a stray key for another service never sends photos anywhere
    monkeypatch.setenv('OPENAI_API_KEY', 'k'); assert llm.detect() is None
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'k'); assert llm.detect() == 'anthropic'
    monkeypatch.setenv('REELKIT_PROVIDER', 'none'); assert llm.detect() is None
    monkeypatch.setenv('REELKIT_PROVIDER', 'openai'); monkeypatch.setenv('REELKIT_MODEL', 'm'); assert llm.create_provider().model == 'm'


def test_any_registered_provider_repairs_a_bad_storyboard(lib):
    from reelkit import llm, planner
    seen = []

    @llm.register_provider('fake-test')
    class Fake(llm.LLMProvider):
        default_model = 'fake-1'; needs_key = False
        def _send(s, system, messages, tool):
            seen.append(list(messages)); n = len(seen)
            if n == 1: return llm.Reply(llm.Message('assistant', [llm.Text('thinking about it')]), None, 'thinking about it')  # no call at all
            if n == 2: return llm.Reply(llm.Message('assistant', [llm.Text('```json\n' + json.dumps(BAD) + '\n```')]), None, '```json\n' + json.dumps(BAD) + '\n```')
            c = llm.ToolCall('t', tool.name, GOOD); return llm.Reply(llm.Message('assistant', [c]), c)
    plan, how = planner.draft(lib, 'cute', 'fun', provider='fake-test')
    assert how == 'fake-test' and plan == GOOD and len(seen) == 3
    assert sum(isinstance(p, llm.Image) for p in seen[0][0].parts) == 5
    assert isinstance(seen[2][-1].parts[0], llm.Text) and 'missing' in seen[2][-1].parts[0].text  # JSON-in-text gets plain-text feedback


def test_planner_falls_back_to_template_when_provider_fails(lib):
    from reelkit import planner
    plan, how = planner.draft(lib, 'story', provider='groq')  # no key, no model
    assert how == planner.TEMPLATE and plan['shots']


def test_anthropic_adapter(lib, monkeypatch):
    import anthropic
    from reelkit import planner
    seen = []
    class Fake:
        def __init__(s, **k): s.messages = s; s.beta = ns(messages=s)
        def create(s, **k):
            seen.append(k); plan = GOOD if len(seen) > 1 else BAD
            return ns(stop_reason='tool_use', content=[ns(type='thinking'), ns(type='tool_use', id='t', name='write_storyboard', input=plan)])
    monkeypatch.setattr(anthropic, 'Anthropic', Fake); monkeypatch.setenv('ANTHROPIC_API_KEY', 'test'); monkeypatch.delenv('REELKIT_PROVIDER', raising=False); monkeypatch.delenv('REELKIT_MODEL', raising=False)
    plan, how = planner.draft(lib, 'cute', 'fun')
    assert how == 'Claude' and plan == GOOD and len(seen) == 2
    k = seen[1]; assert k['tool_choice']['type'] == 'auto' and k['fallbacks'] == 'default' and k['model'] == 'claude-sonnet-5-6'
    assert k['messages'][1]['content'][0].type == 'thinking'  # the assistant turn goes back unchanged
    r = k['messages'][-1]['content'][0]; assert r['type'] == 'tool_result' and r['is_error'] and 'missing' in r['content']
    assert sum(b['type'] == 'image' for b in seen[0]['messages'][0]['content']) == 5


def test_openai_adapter(lib, monkeypatch):
    import openai
    from reelkit import planner
    seen = []
    class Fake:
        def __init__(s, **k): s.k = k; s.chat = ns(completions=s)
        def create(s, **k):
            seen.append(k); args = json.dumps(GOOD) if len(seen) > 1 else '{"title": '
            return ns(choices=[ns(finish_reason='tool_calls', message=ns(content=None, tool_calls=[ns(id='c1', function=ns(name='write_storyboard', arguments=args))]))])
    monkeypatch.setattr(openai, 'OpenAI', Fake); monkeypatch.setenv('OPENAI_API_KEY', 'test')
    plan, how = planner.draft(lib, 'cute', 'fun', provider='openai', model='gpt-test')
    assert how == 'GPT' and plan == GOOD and len(seen) == 2
    k = seen[1]; assert k['max_completion_tokens'] and k['tool_choice'] == 'required' and k['messages'][0]['role'] == 'system'
    assert k['messages'][2]['tool_calls'][0]['id'] == 'c1' and k['messages'][3]['role'] == 'tool' and 'not valid JSON' in k['messages'][3]['content']
    assert sum(b['type'] == 'image_url' and b['image_url']['url'].startswith('data:image/jpeg;base64,') for b in k['messages'][1]['content']) == 5


def test_gemini_adapter(lib, monkeypatch):
    from google import genai
    from google.genai import types
    from reelkit import planner
    seen = []
    class Fake:
        def __init__(s, **k): s.models = s
        def generate_content(s, model, contents, config):
            seen.append((contents, config)); plan = GOOD if len(seen) > 1 else BAD
            c = types.Content(role='model', parts=[types.Part(function_call=types.FunctionCall(id='g1', name='write_storyboard', args=plan), thought_signature=b'sig')])
            return ns(candidates=[ns(content=c, finish_reason='STOP')])
    monkeypatch.setattr(genai, 'Client', Fake); monkeypatch.setenv('GEMINI_API_KEY', 'test')
    plan, how = planner.draft(lib, 'cute', 'fun', provider='gemini')
    assert how == 'Gemini' and plan == GOOD and len(seen) == 2
    contents, cfg = seen[1]
    assert cfg.tool_config.function_calling_config.mode == 'ANY' and contents[1].parts[0].thought_signature == b'sig'
    fr = contents[2].parts[0].function_response; assert fr.id == 'g1' and 'missing' in fr.response['error']
    assert sum(p.inline_data is not None for p in contents[0].parts) == 5
