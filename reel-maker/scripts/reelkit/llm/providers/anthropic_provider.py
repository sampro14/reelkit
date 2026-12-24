"""Claude, through the Anthropic SDK."""
import os
import re

from ..base import Image, LLMProvider, Message, ProviderError, Reply, Text, ToolCall, ToolResult
from ..factory import register_provider

# Models whose refusals can be rescued by the server-side fallback (beta). Haiku has no server-side fallback.
_FALLBACK_MODELS = re.compile(r'claude-(fable|mythos|opus|sonnet)-5')


@register_provider('anthropic', aliases=['claude'])
class AnthropicProvider(LLMProvider):
    label = 'Claude'
    default_model = 'claude-sonnet-5-6'
    key_env = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')
    needs_key = False  # the SDK also finds `ant auth login` profiles and workload identity on its own

    def __init__(self, **kw):
        super().__init__(**kw)
        try: import anthropic
        except ImportError as e: raise ImportError('pip install anthropic') from e
        self.client = anthropic.Anthropic(api_key=self.api_key, base_url=self.base_url)
        self.effort = self.options.get('effort') or os.getenv('REELKIT_EFFORT')
        self.fallbacks = self.options.get('fallbacks', os.getenv('REELKIT_FALLBACKS', '1') != '0') and bool(_FALLBACK_MODELS.match(self.model))

    @staticmethod
    def _content(m: Message):
        if m.role == 'assistant' and m.raw is not None: return m.raw  # thinking blocks must go back unchanged
        out = []
        for p in m.parts:
            if isinstance(p, Text): out.append(dict(type='text', text=p.text))
            elif isinstance(p, Image): out.append(dict(type='image', source=dict(type='base64', media_type=p.media_type, data=p.b64)))
            elif isinstance(p, ToolCall): out.append(dict(type='tool_use', id=p.id, name=p.name, input=p.input))
            elif isinstance(p, ToolResult): out.append(dict(type='tool_result', tool_use_id=p.call.id, content=p.content, is_error=p.is_error))
        return out

    def _send(self, system, messages, tool):
        kw = dict(model=self.model, max_tokens=self.max_tokens, system=system,
                  tools=[dict(name=tool.name, description=tool.description, input_schema=tool.schema)],
                  # Current models reject forced tool_choice, so ask with 'auto'; the planner re-asks if no call comes back.
                  tool_choice=dict(type='auto', disable_parallel_tool_use=True),
                  messages=[dict(role=m.role, content=self._content(m)) for m in messages])
        if self.effort: kw['output_config'] = dict(effort=self.effort)
        if self.fallbacks: r = self.client.beta.messages.create(**kw, betas=['server-side-fallback-2026-07-01'], fallbacks='default')
        else: r = self.client.messages.create(**kw)
        if r.stop_reason == 'refusal': raise ProviderError('Claude declined to write this storyboard')
        text = ''.join(b.text for b in r.content if b.type == 'text')
        u = next((b for b in r.content if b.type == 'tool_use'), None)
        call = None
        if u is not None:
            call = ToolCall(u.id, u.name, u.input if isinstance(u.input, dict) else {})
            if r.stop_reason == 'max_tokens': call.error = 'The storyboard was cut off. Send it again, shorter.'
        parts = ([Text(text)] if text else []) + ([call] if call else [])
        return Reply(Message('assistant', parts, raw=r.content), call, text)
