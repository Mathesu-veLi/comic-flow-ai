#!/usr/bin/env bash
# log.sh — shared shell logging for scripts/cli/*.sh.
#
# Source it near the top of every shell script:
#   source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
#
# What it does:
#   * creates LOGS_DIR/YYYY-MM-DD/<HHMMSS>_<pid>_<script>.log (LOGS_DIR comes
#     from DC_LOGS_DIR, else config.LOGS_DIR, else <repo>/.data/logs);
#   * tees the script's entire stdout/stderr into that file, so child Python
#     scripts and every printed line are preserved;
#   * appends a start header and an exit-code line to the log file;
#   * exports DC_LOG_NAME so Python heredocs (`python3 - <<'PY'`) also write
#     their progress lines into a log named after the shell script;
#   * provides log_step / log_ok / log_warn / log_error / log_info helpers
#     (they print without changing the output format parsed by the pipeline).
#
# It intentionally does NOT print anything extra to stdout on startup so
# machine-readable CLI outputs (JSON, KEY=value) keep working.

_dc_log_script="${1:-$(basename "${BASH_SOURCE[0]}")}"
_dc_log_script="${_dc_log_script##*/}"
_dc_log_script="${_dc_log_script%.sh}"

_dc_log_helper_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_dc_log_repo="$(cd "$_dc_log_helper_dir/../.." && pwd)"

if [ -n "${DC_LOGS_DIR:-}" ]; then
    _dc_logs_root="$DC_LOGS_DIR"
else
    _dc_logs_root=""
    if [ -f "$_dc_log_repo/config.py" ] || [ -f "$_dc_log_repo/config.example.py" ]; then
        _dc_logs_root="$(cd "$_dc_log_repo" && python3 -c 'import config; print(config.LOGS_DIR)' 2>/dev/null || true)"
    fi
    [ -n "$_dc_logs_root" ] || _dc_logs_root="$_dc_log_repo/.data/logs"
fi

# Um único arquivo de log por execução do pipeline (DC_RUN_ID), ou um por
# processo quando não há run ID (scripts individuais). Nunca uma subpasta por
# dia com vários arquivos para a mesma chamada.
if [ -n "${DC_RUN_ID:-}" ]; then
    LOG_DIR="$_dc_logs_root"
    LOG_FILE="$LOG_DIR/${DC_RUN_ID}.log"
else
    LOG_DIR="$_dc_logs_root/$(date +%F)"
    LOG_FILE="$LOG_DIR/$(date +%H%M%S)_$$_${_dc_log_script}.log"
fi
export DC_LOG_NAME="$_dc_log_script"

# When the sourcing script is itself being sourced (`source setup_venv.sh`),
# do not hijack the caller's stdout or install an EXIT trap — just keep a log
# file and append helper lines explicitly.
_dc_log_sourced=0
if [ -n "${BASH_SOURCE[1]:-}" ] && [ "${BASH_SOURCE[1]}" != "${0}" ]; then
    _dc_log_sourced=1
fi

if mkdir -p "$LOG_DIR" 2>/dev/null && : > "$LOG_FILE" 2>/dev/null; then
    {
        printf '# %s start script=%s pid=%s cwd=%s\n' \
            "$(date '+%F %T')" "$_dc_log_script" "$$" "$PWD"
        printf '# log: %s\n' "$LOG_FILE"
    } >> "$LOG_FILE" 2>/dev/null || true
    if [ "$_dc_log_sourced" -eq 0 ]; then
        # Send everything the script writes through tee into the log file.
        exec > >(tee -a "$LOG_FILE") 2>&1
        _dc_log_exit() {
            local _code=$?
            printf '[%s] [exit] script=%s pid=%s code=%s\n' \
                "$(date '+%H:%M:%S')" "$_dc_log_script" "$$" "$_code" \
                >> "$LOG_FILE" 2>/dev/null || true
        }
        trap '_dc_log_exit' EXIT
    fi
fi

# In sourced mode there is no tee, so helpers persist what they print.
_dc_log_emit() {
    printf '%s\n' "$1"
    if [ "$_dc_log_sourced" -eq 1 ] && [ -n "${LOG_FILE:-}" ]; then
        printf '[%s]    [%s] %s\n' "$(date '+%H:%M:%S')" "$_dc_log_script" "$1" \
            >> "$LOG_FILE" 2>/dev/null || true
    fi
}

log_step()  { _dc_log_emit "[-->] $*"; }
log_ok()    { _dc_log_emit "[ OK] $*"; }
log_warn()  { _dc_log_emit "[WARN] $*"; }
log_error() { _dc_log_emit "[ERROR] $*"; }
log_info()  { _dc_log_emit "$*"; }
# File-only line (keeps machine-readable stdout clean).
log_note() {
    [ -n "${LOG_FILE:-}" ] || return 0
    printf '[%s]    [%s] %s\n' "$(date '+%H:%M:%S')" "$_dc_log_script" "$*" \
        >> "$LOG_FILE" 2>/dev/null || true
}
