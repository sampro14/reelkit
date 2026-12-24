"""Gemini, through the google-genai SDK (Gemini API or Vertex AI)."""
from ..base import Image, LLMProvider, Message, ProviderError, Reply, Text, ToolCall, ToolResult
from ..factory import register_provider


@register_provider('gemini', aliases=['google'])
class GeminiProvider(LLMProvider):
    label = 'Gemini'
    default_model = 'gemini-flash-latest'
    key_env = ('GEMINI_API_KEY', 'GOOGLE_API_KEY')
    needs_key = False  # genai.Client() also reads Vertex AI settings (GOOGLE_GENAI_USE_VERTEXAI, project, location)

    def __init__(self, **kw):
        super().__init__(**kw)
        try: from google import genai; from google.genai import types
        except ImportError as e: raise ImportError('pip install google-genai') from e
        self.types = types
        opts = dict(api_key=self.api_key) if self.api_key else {}
        if self.base_url: opts['http_options'] = types.HttpOptions(base_url=self.base_url)
        self.client = genai.Client(**opts)

    def _content(self, m: Message):
        T = self.types
        if m.role == 'assistant' and m.raw is not None: return m.raw  # keeps thought signatures, which Gemini requires back
        parts = []
        for p in m.parts:
            if isinstance(p, Text): parts.append(T.Part.from_text(text=p.text))
            elif isinstance(p, Image): parts.append(T.Part.from_bytes(data=p.data, mime_type=p.media_type))
            elif isinstance(p, ToolCall): parts.append(T.Part(function_call=T.FunctionCall(id=p.id, name=p.name, args=p.input)))
            elif isinstance(p, ToolResult):
                parts.append(T.Part(function_response=T.FunctionResponse(id=p.call.id, name=p.call.name, response={'error' if p.is_error else 'result': p.content})))
        return T.Content(role='model' if m.role == 'assistant' else 'user', parts=parts)

    def _send(self, system, messages, tool):
        T = self.types
        cfg = T.GenerateContentConfig(
            system_instruction=system, max_output_tokens=self.max_tokens,
            tools=[T.Tool(function_declarations=[T.FunctionDeclaration(name=tool.name, description=tool.description, parameters_json_schema=tool.schema)])],
            tool_config=T.ToolConfig(function_calling_config=T.FunctionCallingConfig(mode='ANY', allowed_function_names=[tool.name])),
            automatic_function_calling=T.AutomaticFunctionCallingConfig(disable=True))
        r = self.client.models.generate_content(model=self.model, contents=[self._content(m) for m in messages], config=cfg)
        cand = (r.candidates or [None])[0]
        if cand is None or cand.content is None:
            why = getattr(cand, 'finish_reason', None) or getattr(getattr(r, 'prompt_feedback', None), 'block_reason', None)
            raise ProviderError(f'Gemini sent no answer ({why})')
        ps = cand.content.parts or []
        fc = next((p.function_call for p in ps if p.function_call), None)
        text = ''.join(p.text for p in ps if p.text and not p.thought)
        call = ToolCall(fc.id or 'call_0', fc.name, dict(fc.args or {})) if fc else None
        if call and str(cand.finish_reason).endswith('MAX_TOKENS'): call.error = 'The storyboard was cut off. Send it again, shorter.'
        return Reply(Message('assistant', ([Text(text)] if text else []) + ([call] if call else []), raw=cand.content), call, text)
