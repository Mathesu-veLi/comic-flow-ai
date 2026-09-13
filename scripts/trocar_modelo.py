"""trocar_modelo.py — set the model of the OpenCode agents (agents/*.md + opencode.json)."""

import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Every agent that carries a model: `build` lives only in opencode.json, `commit`
# only in .opencode/agents/, the others in both places.
AGENTS = ("build", "orchestrator", "cover-reader", "issue-researcher", "order-planner", "commit")


def is_free(model: str) -> bool:
    return model.endswith("-free") or model.endswith(":free")


def main() -> None:
    args = sys.argv[1:]
    allow_paid = "--permitir-pago" in args
    args = [a for a in args if a != "--permitir-pago"]
    if not args or "/" not in args[0]:
        print("Usage: trocar_modelo.sh [--permitir-pago] <provider/model> [agent ...]", file=sys.stderr)
        sys.exit(1)
    model, targets = args[0], args[1:] or list(AGENTS)
    bad = [t for t in targets if t not in AGENTS]
    if bad:
        print(f"ERRO: unknown agent(s) {bad}; valid: {', '.join(AGENTS)}", file=sys.stderr)
        sys.exit(1)
    if not is_free(model) and not allow_paid:
        print(f"ERRO: '{model}' does not look free (*-free / *:free). Use --permitir-pago to force.", file=sys.stderr)
        sys.exit(1)

    cfg_path = os.path.join(ROOT, "opencode.json")
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    json_agents = cfg.setdefault("agent", {})

    for name in targets:
        path = os.path.join(ROOT, ".opencode", "agents", f"{name}.md")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            new, n = re.subn(r"^model:.*$", f"model: {model}", text, count=1, flags=re.M)
            if n == 0:
                print(f"ERRO: no `model:` line in {path}", file=sys.stderr)
                sys.exit(1)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
            print(f"agents/{name}.md -> {model}")
        if name in json_agents:
            json_agents[name]["model"] = model
        elif not os.path.exists(path):
            print(f"ERRO: agent '{name}' is defined nowhere", file=sys.stderr)
            sys.exit(1)

    if set(targets) == set(AGENTS):
        cfg["model"] = model
    with open(cfg_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    print("opencode.json updated")

    if "cover-reader" in targets:
        res = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "vision_check.py"), "--refresh"],
                             capture_output=True, text=True, cwd=ROOT)
        print(res.stdout.strip() or res.stderr.strip())
        if res.returncode == 2:
            print("AVISO: cover-reader's model has no image input — the orchestrator will skip cover reading.")
        elif res.returncode == 3:
            print("AVISO: vision unknown for this model — the orchestrator will run the probe next session.")


if __name__ == "__main__":
    main()
