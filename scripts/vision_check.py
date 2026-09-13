"""
vision_check.py — Does the LLM that runs the agents have native image input?

The orchestrator calls this ONCE per session and passes the result to every
subagent as ``VISION_MODE=<native|none>``. Subagents then never probe for
vision themselves (no ``describe_image`` round-trips, no OCR workarounds).

Usage:
    python3 scripts/vision_check.py                  # check (cached 12h)
    python3 scripts/vision_check.py --refresh        # ignore cache
    python3 scripts/vision_check.py --model opencode/mimo-v2.6-flash-free
    python3 scripts/vision_check.py probe-make       # unknown model: build a test image
    python3 scripts/vision_check.py probe-verify XK3QP   # compare what the model read

Stdout (key=value, one per line):
    VISION_MODE=native|none|unknown
    VISION_MODEL=<provider/model>
    VISION_SOURCE=cache|opencode-json|opencode-models|probe|none

Exit codes: 0 native · 2 none · 3 unknown (run the probe) · 1 error

Detection order (cheapest first):
  1. explicit override in opencode.json (provider.<p>.models.<m>.modalities/capabilities)
  2. `opencode api get /api/model` (the catalog OpenCode itself enforces)
  3. unknown -> orchestrator runs probe-make / `read` / probe-verify once

The catalog is what OpenCode enforces ("this model does not support image
input"), so it is the right source of truth. The probe exists for models whose
catalog entry is missing or wrong.
"""

import json
import os
import random
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CACHE_TTL = 12 * 3600
PROBE_DIR = "/tmp/opencode/vision_probe"
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I ambiguity


# ---------------------------------------------------------------------------
# Model resolution
# ---------------------------------------------------------------------------

def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def resolve_model(cli_model: str | None) -> str | None:
    """The model that cover-reader (the only agent that looks at images) really runs on."""
    if cli_model:
        return cli_model
    if os.environ.get("OPENCODE_MODEL"):
        return os.environ["OPENCODE_MODEL"]

    for name in ("cover-reader", "orchestrator"):
        md = os.path.join(ROOT, ".opencode", "agents", f"{name}.md")
        try:
            with open(md, encoding="utf-8") as f:
                head = f.read(2000)
            m = re.search(r"^model:\s*(\S+)\s*$", head, re.M)
            if m:
                return m.group(1)
        except OSError:
            pass

    cfg = _read_json(os.path.join(ROOT, "opencode.json"))
    agent = (cfg.get("agent") or {}).get("cover-reader") or {}
    return agent.get("model") or cfg.get("model")


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

def _cache_path() -> str:
    try:
        import config  # type: ignore
        base = os.path.join(config.DATA_DIR, "cache")
        os.makedirs(base, exist_ok=True)
        return os.path.join(base, "vision.json")
    except Exception:
        return "/tmp/dc-comics-ai-vision.json"


def _cache_load() -> dict:
    return _read_json(_cache_path())


def _cache_store(model: str, vision: str, source: str) -> None:
    data = _cache_load()
    data[model] = {"vision": vision, "source": source, "ts": int(time.time())}
    try:
        with open(_cache_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def _cache_get(model: str) -> str | None:
    entry = _cache_load().get(model)
    if entry and time.time() - entry.get("ts", 0) < CACHE_TTL:
        return entry.get("vision")
    return None


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def _image_flag(info) -> bool | None:
    """Extract 'accepts image input' from the different shapes OpenCode emits."""
    if not isinstance(info, dict):
        return None
    caps = info.get("capabilities")
    if isinstance(caps, dict):
        inp = caps.get("input")
        if isinstance(inp, dict) and "image" in inp:
            return bool(inp["image"])
        if isinstance(inp, list):
            return "image" in inp
        if "attachment" in caps:
            return bool(caps["attachment"])
    elif isinstance(caps, list):
        return any(c in ("vision", "image") for c in caps)
    mods = info.get("modalities")
    if isinstance(mods, dict) and isinstance(mods.get("input"), list):
        return "image" in mods["input"]
    return None


def from_opencode_json(model: str) -> bool | None:
    provider, _, mid = model.partition("/")
    cfg = _read_json(os.path.join(ROOT, "opencode.json"))
    info = (((cfg.get("provider") or {}).get(provider) or {}).get("models") or {}).get(mid)
    return _image_flag(info)


def from_opencode_models(model: str) -> bool | None:
    """Ask the running server for the model catalog (`opencode api get /api/model`).

    `opencode models` only prints bare ids; the catalog endpoint returns each
    model's `capabilities.input`, which is what OpenCode enforces on attachments.
    """
    if not shutil.which("opencode"):
        return None
    provider, _, mid = model.partition("/")
    try:
        res = subprocess.run(
            ["opencode", "api", "get", "/api/model"],
            capture_output=True, text=True, timeout=45,
        )
    except Exception:
        return None
    if res.returncode != 0:
        return None
    try:
        payload = json.loads(res.stdout)
    except ValueError:
        return None
    for info in payload.get("data") or []:
        pid = info.get("providerID", "")
        mid_info = info.get("modelID") or info.get("id", "")
        if (pid, mid_info) == (provider, mid) or info.get("id") == model:
            return _image_flag(info)
    return None


def check(model: str, refresh: bool) -> tuple[str, str]:
    if not refresh:
        cached = _cache_get(model)
        if cached:
            return cached, "cache"
    for source, fn in (("opencode-json", from_opencode_json),
                       ("opencode-models", from_opencode_models)):
        flag = fn(model)
        if flag is not None:
            vision = "native" if flag else "none"
            _cache_store(model, vision, source)
            return vision, source
    return "unknown", "none"


# ---------------------------------------------------------------------------
# Probe (only for models the catalog cannot classify)
# ---------------------------------------------------------------------------

def probe_make() -> str:
    from PIL import Image, ImageDraw, ImageFont

    os.makedirs(PROBE_DIR, exist_ok=True)
    code = "".join(random.choice(ALPHABET) for _ in range(5))
    img = Image.new("RGB", (640, 240), (250, 235, 120))
    draw = ImageDraw.Draw(img)
    draw.rectangle([4, 4, 635, 235], outline=(200, 30, 30), width=8)
    try:
        font = ImageFont.load_default(size=120)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    draw.text((40, 50), code, fill=(20, 20, 20), font=font)
    path = os.path.join(PROBE_DIR, f"probe_{code}.png")
    img.save(path)
    with open(os.path.join(PROBE_DIR, "expected.txt"), "w") as f:
        f.write(code)
    return path


def probe_verify(answer: str, model: str) -> bool:
    try:
        with open(os.path.join(PROBE_DIR, "expected.txt")) as f:
            expected = f.read().strip()
    except OSError:
        print("ERRO: run probe-make first", file=sys.stderr)
        sys.exit(1)
    ok = answer.strip().upper().replace(" ", "") == expected
    _cache_store(model, "native" if ok else "none", "probe")
    return ok


# ---------------------------------------------------------------------------

def main() -> None:
    args = sys.argv[1:]
    refresh = "--refresh" in args
    cli_model = None
    if "--model" in args:
        cli_model = args[args.index("--model") + 1]
    pos = [a for i, a in enumerate(args)
           if not a.startswith("--") and (i == 0 or args[i - 1] != "--model")]
    cmd = pos[0] if pos else "check"

    if cmd == "probe-make":
        print(probe_make())
        return

    model = resolve_model(cli_model)
    if not model:
        print("ERRO: cannot resolve the agent model (opencode.json / agent frontmatter)", file=sys.stderr)
        sys.exit(1)

    if cmd == "probe-verify":
        if len(pos) < 2:
            print("Usage: vision_check.py probe-verify <code you read>", file=sys.stderr)
            sys.exit(1)
        ok = probe_verify(pos[1], model)
        print(f"VISION_MODE={'native' if ok else 'none'}")
        print(f"VISION_MODEL={model}")
        print("VISION_SOURCE=probe")
        sys.exit(0 if ok else 2)

    vision, source = check(model, refresh)
    print(f"VISION_MODE={vision}")
    print(f"VISION_MODEL={model}")
    print(f"VISION_SOURCE={source}")
    sys.exit({"native": 0, "none": 2}.get(vision, 3))


if __name__ == "__main__":
    main()
