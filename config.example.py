"""
Configuration template for comic-flow-ai.
Copy to config.py and fill in the values. Never commit config.py.

Linux example:
    COMICS_ROOT = "/mnt/HDD/Document/comics"

Windows example:
    COMICS_ROOT = r"D:\Comics"
    (the CLI wrappers are bash — run them from WSL or Git Bash)
"""

COMICS_ROOT     = "/mnt/HDD/Document/comics"
DATA_DIR        = "/mnt/HDD/Document/comics/.data"
LIBRARY_DIR     = f"{COMICS_ROOT}/ComicFlow"
INPUT_DIR       = f"{DATA_DIR}/input"
LOGS_DIR        = f"{DATA_DIR}/logs"
CACHE_RESEARCH  = f"{DATA_DIR}/cache/research"
CACHE_COVERS    = f"{DATA_DIR}/cache/covers"

# Required. BCP 47 tag of the language your library is catalogued in.
# There is no default on purpose: set it to your own language, for example
# "en-US", "pt-BR" or "de-DE". The pipeline refuses to run while it is empty.
LIBRARY_LANGUAGE    = ""
METADATA_MODE       = "library"
SUPPORTED_LANGUAGES = ("en-US", "pt-BR", "de-DE")

SERPAPI_KEY      = ""
KOMGA_BASE_URL   = "http://localhost:25600"
KOMGA_API_KEY    = ""
KOMGA_LIBRARY_ID = ""

# TeraBox login cookie `ndus` (only for `download.sh` with a TeraBox share link).
# Browser: log in to TeraBox -> DevTools -> Application -> Cookies -> copy `ndus`.
# The environment variable NDUS is the fallback when this is empty. Never commit it.
TERABOX_NDUS = ""

# When True (default), the pipeline offers to add converted comics to the
# reading order after conversion. Set to False to skip the reading-order
# guide creation entirely. Can be overridden per-run with --order/--no-order.
READING_ORDER_ENABLED = True
