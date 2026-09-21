"""
Configuration template for dc-comics-ai.
Copy to config.py and fill in the values. Never commit config.py.

Linux example:
    COMICS_ROOT = "/mnt/HDD/Document/comics"

Windows example:
    COMICS_ROOT = r"D:\Comics"
    (the CLI wrappers are bash — run them from WSL or Git Bash)
"""

COMICS_ROOT     = "/mnt/HDD/Document/comics"
DATA_DIR        = "/mnt/HDD/Document/comics/.data"
LIBRARY_DIR     = f"{COMICS_ROOT}/DC Comics"
INPUT_DIR       = f"{DATA_DIR}/input"
LOGS_DIR        = f"{DATA_DIR}/logs"
CACHE_PESQUISAS = f"{DATA_DIR}/cache/pesquisas"
CACHE_CAPAS     = f"{DATA_DIR}/cache/capas"

SERPAPI_KEY      = ""
KOMGA_BASE_URL   = "http://localhost:25600"
KOMGA_API_KEY    = ""
KOMGA_LIBRARY_ID = ""

# TeraBox login cookie `ndus` (only for `download.sh` with a TeraBox share link).
# Browser: log in to TeraBox -> DevTools -> Application -> Cookies -> copy `ndus`.
# The environment variable NDUS is the fallback when this is empty. Never commit it.
TERABOX_NDUS = ""
