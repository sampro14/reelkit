"""LiteLLM: one adapter for the 100+ providers it routes to (Bedrock, Vertex, Azure, Cohere, ...).

Set REELKIT_MODEL to a LiteLLM model string such as 'bedrock/<model id>' or 'azure/<deployment>'.
LiteLLM reads each provider's own credentials from the environment.
"""
from ..factory import register_provider
from .openai_provider import OpenAIChatProvider


@register_provider('litellm')
class LiteLLMProvider(OpenAIChatProvider):
    label = 'LiteLLM'
    needs_key = False

    def __init__(self, **kw):
        super().__init__(**kw)
        try: import litellm
        except ImportError as e: raise ImportError('pip install litellm') from e
        self.litellm = litellm
        self.label = self.model.split('/')[0].capitalize() if '/' in self.model else 'LiteLLM'

    def _create(self, **kw):
        if self.api_key: kw['api_key'] = self.api_key
        if self.base_url: kw['api_base'] = self.base_url
        return self.litellm.completion(**kw)
