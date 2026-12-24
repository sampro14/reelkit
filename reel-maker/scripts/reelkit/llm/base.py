"""Provider-neutral conversation types and the interface every LLM provider implements.

The planner speaks only these types. Each provider translates them to and from its own SDK,
so adding a provider never touches the planner.
"""
from __future__ import annotations

import base64
import json
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal, Optional, Union


@dataclass
class Text:
    text: str


@dataclass
class Image:
    data: bytes
    media_type: str = 'image/jpeg'

    @property
    def b64(self) -> str: return base64.b64encode(self.data).decode()

    @property
    def data_url(self) -> str: return f'data:{self.media_type};base64,{self.b64}'


@dataclass
class ToolCall:
    """A call to the tool. `id` is None when the model wrote the JSON as plain text instead of calling the tool."""
    id: Optional[str]
    name: str
    input: dict
    error: Optional[str] = None  # set when the arguments could not be read, e.g. broken JSON


@dataclass
class ToolResult:
    call: ToolCall
    content: str
    is_error: bool = False


Part = Union[Text, Image, ToolCall, ToolResult]


@dataclass
class Message:
    role: Literal['user', 'assistant']
    parts: list
    raw: Any = None  # the provider's own form of an assistant turn, replayed unchanged (keeps thinking blocks, signatures)


@dataclass
class Tool:
    name: str
    description: str
    schema: dict


@dataclass
class Reply:
    message: Message                  # append this to the conversation as is
    call: Optional[ToolCall] = None
    text: str = ''


class ConfigError(ValueError):
    """The provider cannot be built: unknown name, missing key, model or SDK."""


class ProviderError(RuntimeError):
    """The provider answered, but not with anything usable (refusal, safety block, truncation)."""


def extract_json(text: str) -> Optional[dict]:
    """Finds a JSON object in plain text, for models that answer in text instead of calling the tool."""
    if not text: return None
    m = re.search(r'```(?:json)?\s*(\{.*\})\s*```', text, re.S)
    s = m[1] if m else text[text.find('{'):text.rfind('}') + 1]
    try: v = json.loads(s)
    except ValueError: return None
    return v if isinstance(v, dict) else None


class LLMProvider(ABC):
    """One LLM backend. Subclass it, set the class attributes, implement `_send`, and register it.

    Class attributes:
        name           registry key, e.g. 'openai'
        label          shown to people, e.g. 'GPT'
        default_model  used when no model is given; None means a model is required
        key_env        environment variables that may hold the API key, first match wins
        needs_key      False when the SDK finds credentials itself or the server needs none
        default_base_url  endpoint used when none is given
    """
    name: ClassVar[str] = ''
    label: ClassVar[str] = ''
    default_model: ClassVar[Optional[str]] = None
    key_env: ClassVar[tuple] = ()
    needs_key: ClassVar[bool] = True
    default_base_url: ClassVar[Optional[str]] = None

    def __init__(self, model: str = None, api_key: str = None, base_url: str = None, max_tokens: int = None, **options):
        self.model = model or self.default_model
        self.api_key = api_key or self.env_key()
        self.base_url = base_url or self.default_base_url
        self.max_tokens = max_tokens or 16000
        self.options = options
        if not self.model: raise ConfigError(f'{self.name}: choose a model with REELKIT_MODEL or --model')
        if self.needs_key and not self.api_key: raise ConfigError(f'{self.name}: set {" or ".join(self.key_env) or "REELKIT_API_KEY"}')

    @classmethod
    def env_key(cls) -> Optional[str]:
        return next((os.environ[k] for k in cls.key_env if os.environ.get(k)), None)

    def ask(self, system: str, messages: list, tool: Tool) -> Reply:
        """Sends the conversation and asks for one call to `tool`. Falls back to JSON written in the reply's text."""
        r = self._send(system, messages, tool)
        if r.call is None and (data := extract_json(r.text)) is not None:
            r.call = ToolCall(None, tool.name, data)
        return r

    @abstractmethod
    def _send(self, system: str, messages: list, tool: Tool) -> Reply:
        """Translate, call the SDK once, translate back. Raise ProviderError when the answer is unusable."""

    def __repr__(self): return f'{type(self).__name__}(model={self.model!r})'
