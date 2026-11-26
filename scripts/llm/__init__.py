"""
scripts.llm — the project's own LLM layer (no agent runtime dependency).

  settings  — `.env` / environment settings for any OpenAI-compatible endpoint
  client    — chat + vision calls, retries, JSON extraction

The scripts gather every input deterministically and call the model as a
function; there is no tool-calling agent.
"""

from scripts .llm .client import (
LLMError ,
chat ,
content_of ,
extract_json ,
finish_reason ,
vision ,
)



from scripts .llm .settings import configured ,settings as get_settings 
