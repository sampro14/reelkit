"""Registry and factory for LLM providers.

    @register_provider('mine', aliases=['my-llm'])
    class Mine(LLMProvider): ...

    create_provider('mine', model='x')          # by name
    create_provider('mypkg.llm:Mine')           # or by import path, no registration needed
    create_provider()                           # from REELKIT_PROVIDER, REELKIT_MODEL, REELKIT_API_KEY, REELKIT_BASE_URL
"""
from __future__ import annotations

import importlib
import os
from typing import Optional

from .base import ConfigError, LLMProvider

_REGISTRY: dict[str, type[LLMProvider]] = {}
_ALIASES: dict[str, str] = {}
OFF = ('none', 'off', 'template', '')


def register_provider(name: str = None, *, aliases=()):
    """Class decorator that makes a provider available by name."""
    def add(cls):
        if not (isinstance(cls, type) and issubclass(cls, LLMProvider)): raise TypeError(f'{cls!r} is not an LLMProvider')
        key = (name or cls.name).lower()
        if not key: raise ValueError('a provider needs a name')
        cls.name = cls.name or key; cls.label = cls.label or key
        _REGISTRY[key] = cls
        for a in aliases: _ALIASES[a.lower()] = key
        return cls
    return add


def openai_compatible(name: str, label: str, base_url: str, key_env=(), default_model: str = None, needs_key=True, aliases=()):
    """Registers a preset for a service that speaks the OpenAI chat API."""
    from .providers.openai_provider import OpenAICompatibleProvider
    cls = type(f'{label.replace(" ", "")}Provider', (OpenAICompatibleProvider,), dict(
        name=name, label=label, default_base_url=base_url, key_env=tuple(key_env), default_model=default_model, needs_key=needs_key,
        __doc__=f'{label} through its OpenAI-compatible endpoint.'))
    return register_provider(name, aliases=aliases)(cls)


def get_provider_class(name: str) -> type[LLMProvider]:
    if ':' in name:  # 'package.module:ClassName'
        mod, _, attr = name.partition(':')
        try: cls = getattr(importlib.import_module(mod), attr)
        except (ImportError, AttributeError) as e: raise ConfigError(f'cannot load provider {name}: {e}') from e
        if not (isinstance(cls, type) and issubclass(cls, LLMProvider)): raise ConfigError(f'{name} is not an LLMProvider subclass')
        return cls
    key = _ALIASES.get(name.lower(), name.lower())
    if key not in _REGISTRY: raise ConfigError(f'unknown provider "{name}". Choose one of: {", ".join(sorted(_REGISTRY))}, or give module:Class')
    return _REGISTRY[key]


def detect() -> Optional[str]:
    """The provider to use when none is named. REELKIT_PROVIDER wins; otherwise Claude when its key is set.

    Other providers are never picked from a stray API key alone, so photos only go to a service
    someone chose on purpose.
    """
    v = os.getenv('REELKIT_PROVIDER')
    if v is not None: return None if v.strip().lower() in OFF else v.strip()
    return 'anthropic' if _REGISTRY['anthropic'].env_key() else None


def create_provider(name: str = None, *, model: str = None, api_key: str = None, base_url: str = None,
                    max_tokens: int = None, **options) -> LLMProvider:
    """Builds a provider. Arguments win over REELKIT_* environment variables, which win over the provider's defaults."""
    name = name or detect()
    if not name: raise ConfigError('no provider chosen: set REELKIT_PROVIDER or ANTHROPIC_API_KEY')
    cls = get_provider_class(name)
    return cls(model=model or os.getenv('REELKIT_MODEL'), api_key=api_key or os.getenv('REELKIT_API_KEY'),
               base_url=base_url or os.getenv('REELKIT_BASE_URL'),
               max_tokens=max_tokens or int(os.getenv('REELKIT_MAX_TOKENS') or 0) or None, **options)


def list_providers() -> list[dict]:
    return [dict(name=k, label=c.label, model=c.default_model or '(set REELKIT_MODEL)', key=' / '.join(c.key_env) or '-',
                 base_url=c.default_base_url or '-', ready=bool(c.env_key()) if c.key_env else True,
                 aliases=sorted(a for a, t in _ALIASES.items() if t == k)) for k, c in _REGISTRY.items()]
