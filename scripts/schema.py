"""
schema.py — Portuguese-to-English schema keys for dc-comics-ai.

Readers accept both spellings; writers emit English only. The mapping is the
one defined in docs/architecture/language-and-schema.md, section 5: keys are
translated, values never are.

Precedence: when both spellings exist at the same path and hold different
values, the English key wins and the caller's `warn` callback is invoked. An
unknown key is preserved as-is, at every depth.
"""

from typing import Callable

Warn = Callable[[str], None] | None


RESEARCH_ALIASES = {
    "arquivo": "file",
    "fontes": "sources",
    "metadados": "metadata",
    "notas": "notes",
    "creditos": "credits",
    "sinopse": "synopsis",
    "personagens": "characters",
    "nucleo": "nucleus",
    "personagem": "character",
    "serie": "series",
    "oneshot": "one_shot",
    "seriesgroup": "series_group",
    "seriesgroupid": "series_group_id",
    "storyarc": "story_arc",
    "storyarcid": "story_arc_id",
    "storyarcnumber": "story_arc_number",
    "storyarcsource": "story_arc_source",
    "alternateseries": "alternate_series",
    "alternatenumber": "alternate_number",
}

ROUTER_ALIASES = {
    "destino": "destination",
    "pasta_serie": "series_folder",
    "nova_pasta": "new_folder",
    "nova_serie": "new_series",
    "aviso": "warning",
    "erro": "error",
    "mensagem": "message",
}

ROUTER_ERROR_CODES = {
    "reprocessamento": "already_processed",
}

QUEUE_STATUS_ALIASES = {
    "novo": "new",
    "capa_lida": "cover_read",
    "pesquisa_parcial": "research_partial",
    "pesquisado": "researched",
    "convertido": "converted",
}

# Cover sidecars (`CACHE_COVERS/<slug>.meta.json`). The writer has always used
# the English keys; the map exists so a hand-written or third-party sidecar is
# normalized by the same migration command as the research artifacts.
COVER_ALIASES = {
    "selo": "badge",
    "titulo": "title",
    "editora": "publisher",
    "grupo_scan": "scan_group",
    "codigo_barras": "barcode",
    "eh_capa": "is_cover",
}


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _normalize_value(value, aliases: dict, warn: Warn, path: str):
    if isinstance(value, dict):
        return _normalize_mapping(value, aliases, warn, path)
    if isinstance(value, list):
        return [
            _normalize_value(item, aliases, warn, f"{path}[{index}]")
            for index, item in enumerate(value)
        ]
    return value


def _merge(english: dict, legacy: dict, aliases: dict, warn: Warn, path: str) -> dict:
    """Merge the legacy mapping into the English one, English leaves winning.

    Used when both spellings of the same object exist at one path
    (`metadados` + `metadata`): each leaf pair is compared, so a conflict is
    reported with its Portuguese and English names instead of the two objects.
    """
    out: dict = {}
    for key, value in legacy.items():
        target = aliases.get(key, key)
        if target in english:
            english_value = english[target]
            if isinstance(value, dict) and isinstance(english_value, dict):
                out[target] = _merge(english_value, value, aliases, warn, _join(path, target))
                continue
            if english_value != value and warn is not None:
                warn(
                    f"{_join(path, key)} and {_join(path, target)} disagree; "
                    f"keeping {_join(path, target)}"
                )
            out[target] = _normalize_value(english_value, aliases, warn, _join(path, target))
        else:
            out[target] = _normalize_value(value, aliases, warn, _join(path, target))
    for key, value in english.items():
        target = aliases.get(key, key)
        if target not in out:
            out[target] = _normalize_value(value, aliases, warn, _join(path, target))
    return out


def _normalize_mapping(data: dict, aliases: dict, warn: Warn, path: str) -> dict:
    out: dict = {}
    merged: set = set()
    for key, value in data.items():
        target = aliases.get(key)
        if target is None:
            if key in merged:
                continue        # already merged with its legacy counterpart
            out[key] = _normalize_value(value, aliases, warn, _join(path, key))
            continue
        if target in data:
            if isinstance(value, dict) and isinstance(data[target], dict):
                out[target] = _merge(data[target], value, aliases, warn, _join(path, target))
            else:
                if data[target] != value and warn is not None:
                    warn(
                        f"{_join(path, key)} and {_join(path, target)} disagree; "
                        f"keeping {_join(path, target)}"
                    )
                out[target] = _normalize_value(data[target], aliases, warn, _join(path, target))
            merged.add(target)
            continue
        out[target] = _normalize_value(value, aliases, warn, _join(path, target))
    return out


def normalize_research(data, warn: Warn = None):
    """Return `data` with legacy Portuguese research keys renamed to English."""
    return _normalize_value(data, RESEARCH_ALIASES, warn, "")


def normalize_router_result(result, warn: Warn = None):
    """Return a router result with English keys and English error codes."""
    if not isinstance(result, dict):
        return result
    out = _normalize_mapping(result, ROUTER_ALIASES, warn, "")
    error = out.get("error")
    if isinstance(error, str):
        out["error"] = ROUTER_ERROR_CODES.get(error, error)
    return out


def normalize_cover(data, warn: Warn = None):
    """Return a cover sidecar with legacy Portuguese keys renamed to English."""
    return _normalize_value(data, COVER_ALIASES, warn, "")


def normalize_queue_status(status: str) -> str:
    """Return the English spelling of a derived queue phase."""
    return QUEUE_STATUS_ALIASES.get(status, status)
