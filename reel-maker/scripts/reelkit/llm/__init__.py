"""LLM providers behind one interface, chosen by name through a factory.

    from reelkit import llm
    p = llm.create_provider('openai', model='gpt-5.5')
    reply = p.ask(system, [llm.Message('user', [llm.Text('hi')])], tool)

Add your own with @llm.register_provider('name'), or point REELKIT_PROVIDER at 'package.module:Class'.
"""
from .base import (ConfigError, Image, LLMProvider, Message, ProviderError, Reply, Text, Tool, ToolCall, ToolResult,  # noqa: F401
                   extract_json)
from .factory import create_provider, detect, get_provider_class, list_providers, openai_compatible, register_provider  # noqa: F401
from . import providers  # noqa: F401,E402  registers the built-in providers
