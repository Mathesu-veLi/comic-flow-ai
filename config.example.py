"""
Configuration template for dc-comics-ai.
Copy to config.py and fill in the values. Never commit config.py.

Linux example:
    COMICS_ROOT = "/mnt/HDD/Document/comics"

Windows example:
    COMICS_ROOT = r"D:\Comics"
"""

COMICS_ROOT     = "/mnt/HDD/Document/comics"
DATA_DIR        = "/mnt/HDD/Document/comics/.data"
LIBRARY_DIR     = f"{COMICS_ROOT}/DC Comics"
INPUT_DIR       = f"{DATA_DIR}/input"
WORKSPACE_DIR   = f"{DATA_DIR}/workspace"
LOGS_DIR        = f"{DATA_DIR}/logs"
CACHE_PESQUISAS = f"{DATA_DIR}/cache/pesquisas"
CACHE_CAPAS     = f"{DATA_DIR}/cache/capas"

SERPAPI_KEY      = ""
KOMGA_BASE_URL   = "http://localhost:25600"
KOMGA_API_KEY    = ""
KOMGA_LIBRARY_ID = ""

# Path to 7-Zip executable.
# Linux:   "7z" or "7zz" (whichever is on PATH)
# Windows: r"C:\Program Files\7-Zip\7z.exe"  (or just "7z" if on PATH)
SEVENZIP_BIN = "7z"
