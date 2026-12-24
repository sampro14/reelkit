"""Built-in providers. Importing this package registers them."""
from . import anthropic_provider, gemini_provider, litellm_provider, openai_provider  # noqa: F401
from ..factory import openai_compatible

# Services with an OpenAI-compatible endpoint. They need REELKIT_MODEL, and a model that can see images.
openai_compatible('ollama', 'Ollama', 'http://localhost:11434/v1', needs_key=False)
openai_compatible('lmstudio', 'LM Studio', 'http://localhost:1234/v1', needs_key=False, aliases=['lm-studio'])
openai_compatible('vllm', 'vLLM', 'http://localhost:8000/v1', needs_key=False)
openai_compatible('openrouter', 'OpenRouter', 'https://openrouter.ai/api/v1', ['OPENROUTER_API_KEY'])
openai_compatible('groq', 'Groq', 'https://api.groq.com/openai/v1', ['GROQ_API_KEY'])
openai_compatible('mistral', 'Mistral', 'https://api.mistral.ai/v1', ['MISTRAL_API_KEY'])
openai_compatible('together', 'Together', 'https://api.together.xyz/v1', ['TOGETHER_API_KEY'])
openai_compatible('xai', 'Grok', 'https://api.x.ai/v1', ['XAI_API_KEY'], aliases=['grok'])
openai_compatible('fireworks', 'Fireworks', 'https://api.fireworks.ai/inference/v1', ['FIREWORKS_API_KEY'])
