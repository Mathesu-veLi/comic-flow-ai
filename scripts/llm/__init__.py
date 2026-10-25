"""
scripts.llm — the project's own LLM layer (no OpenCode dependency).

  settings  — `.env` / environment settings for any OpenAI-compatible endpoint
  client    — chat + vision calls, retries, JSON extraction
  tools     — bash / read / write / websearch / webfetch for the tool loop
  agent     — the tool-calling loop that replaces an agent run
"""

from scripts.llm.client import (  # noqa: F401
    LLMError,
    chat,
    content_of,
    extract_json,
    finish_reason,
    tool_calls_of,
    vision,
)
# NOTE: the submodule `scripts.llm.settings` keeps the package attribute
# `settings`; the accessor function is exported as `get_settings` to avoid
# shadowing it (`from scripts.llm import settings` must return the module).
from scripts.llm.settings import configured, settings as get_settings  # noqa: F401
