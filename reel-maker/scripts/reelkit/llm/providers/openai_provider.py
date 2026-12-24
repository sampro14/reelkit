"""OpenAI, and every service or local server that speaks the OpenAI chat completions API."""
import json

from ..base import ConfigError, Image, LLMProvider, Message, ProviderError, Reply, Text, ToolCall, ToolResult
from ..factory import register_provider


class OpenAIChatProvider(LLMProvider):
    """Shared translation to the OpenAI chat format. Subclasses choose the client in `_create`."""
    token_param = 'max_tokens'
    tool_choice = 'required'  # only one tool is offered, so 'required' means that tool

    def _messages(self, system, messages):
        out = [dict(role='system', content=system)]
        for m in messages:
            if m.role == 'assistant':
                calls = [p for p in m.parts if isinstance(p, ToolCall) and p.id]
                msg = dict(role='assistant', content=''.join(p.text for p in m.parts if isinstance(p, Text)) or None)
                if calls: msg['tool_calls'] = [dict(id=c.id, type='function', function=dict(name=c.name, arguments=json.dumps(c.input))) for c in calls]
                out.append(msg); continue
            for p in m.parts:  # tool results are their own messages and must come straight after the call
                if isinstance(p, ToolResult): out.append(dict(role='tool', tool_call_id=p.call.id, content=('ERROR: ' if p.is_error else '') + p.content))
            body = [dict(type='text', text=p.text) if isinstance(p, Text) else dict(type='image_url', image_url=dict(url=p.data_url))
                    for p in m.parts if isinstance(p, (Text, Image))]
            if body: out.append(dict(role='user', content=body))
        return out

    def _create(self, **kw):
        raise NotImplementedError

    def _send(self, system, messages, tool):
        r = self._create(model=self.model, messages=self._messages(system, messages), tool_choice=self.tool_choice,
                         tools=[dict(type='function', function=dict(name=tool.name, description=tool.description, parameters=tool.schema))],
                         **{self.token_param: self.max_tokens})
        if not r.choices: raise ProviderError(f'{self.label} sent no answer')
        c = r.choices[0]; m = c.message
        if c.finish_reason == 'content_filter': raise ProviderError(f'{self.label} blocked this request')
        call = None
        if m.tool_calls:
            t = m.tool_calls[0]
            try: args = json.loads(t.function.arguments or '{}'); err = None if isinstance(args, dict) else 'The arguments must be one JSON object.'
            except json.JSONDecodeError as e: args, err = {}, f'The arguments were not valid JSON ({e}). Send the whole storyboard again.'
            if c.finish_reason == 'length': err = 'The storyboard was cut off. Send it again, shorter.'
            call = ToolCall(t.id, t.function.name, args if isinstance(args, dict) else {}, err)
        text = m.content or ''
        return Reply(Message('assistant', ([Text(text)] if text else []) + ([call] if call else [])), call, text)


class OpenAICompatibleProvider(OpenAIChatProvider):
    """Any OpenAI-compatible endpoint. Give REELKIT_BASE_URL and REELKIT_MODEL; a key only if the server wants one."""
    label = 'OpenAI-compatible'
    needs_key = False

    def __init__(self, **kw):
        super().__init__(**kw)
        if not self.base_url: raise ConfigError(f'{self.name}: set REELKIT_BASE_URL, e.g. http://localhost:8000/v1')
        try: import openai
        except ImportError as e: raise ImportError('pip install openai') from e
        self.client = openai.OpenAI(api_key=self.api_key or 'not-needed', base_url=self.base_url)

    def _create(self, **kw): return self.client.chat.completions.create(**kw)


@register_provider('openai', aliases=['gpt', 'chatgpt'])
class OpenAIProvider(OpenAICompatibleProvider):
    label = 'GPT'
    default_model = 'gpt-5.5'
    key_env = ('OPENAI_API_KEY',)
    needs_key = True
    default_base_url = 'https://api.openai.com/v1'
    token_param = 'max_completion_tokens'  # reasoning models reject max_tokens


register_provider('openai-compatible', aliases=['compatible', 'custom'])(OpenAICompatibleProvider)
