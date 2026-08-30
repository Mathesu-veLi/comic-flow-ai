"""
Configuration template for dc-comics-ai.
Copy to config.py and fill in the values. Never commit config.py.
"""

COMICS_ROOT     = "/mnt/HDD/Document/comics"
DATA_DIR        = "/mnt/HDD/Document/comics/.data"
LIBRARY_DIR     = f"{COMICS_ROOT}/DC Comics"
INPUT_DIR       = f"{DATA_DIR}/input"
WORKSPACE_DIR   = f"{DATA_DIR}/workspace"
LOGS_DIR        = f"{DATA_DIR}/logs"
CACHE_PESQUISAS = f"{DATA_DIR}/cache/pesquisas"
CACHE_CAPAS     = f"{DATA_DIR}/cache/capas"

SERPAPI_KEY        = ""
KOMGA_BASE_URL     = "http://localhost:25600"
KOMGA_API_KEY      = ""
KOMGA_LIBRARY_ID   = ""

# OpenRouter API key for vision classification in extrair_capa.py.
# Free models (e.g. google/gemini-flash-1.5-8b) work fine for cover vs. ad detection.
# Get a key at https://openrouter.ai — free tier is sufficient.
OPENROUTER_API_KEY   = ""
OPENROUTER_VISION_MODEL = "google/gemini-flash-1.5-8b"  # free, fast, vision-capable
