
from enum import Enum

from scripts import vocabulary


class Publisher(str, Enum):
    DC_COMICS = "DC Comics"
    PANINI_COMICS = "Panini Comics"
    EAGLEMOSS = "Eaglemoss Collections"
    ABRIL = "Editora Abril"


class Format(str, Enum):
    SINGLE_ISSUE = "Single Issue"
    TPB = "TPB"
    HARDCOVER = "Hardcover"
    ANNUAL = "Annual"
    OMNIBUS = "Omnibus"
    ABSOLUTE = "Absolute"
    ONE_SHOT = "One-Shot"
    GRAPHIC_NOVEL = "Graphic Novel"


class SeriesGroup(str, Enum):
    """Legacy pt-BR display values for the DC publishing eras.

    The stable IDs used by the research schema are in SERIESGROUP_REGISTRY; this
    enum stays for callers that still need the pt-BR display value.
    """

    PRE_CRISE = "Pré-Crise"
    POS_CRISE = "Pós-Crise"
    NOVOS_52 = "Os Novos 52"
    RENASCIMENTO = "Renascimento"
    FRONTEIRA_INFINITA = "Fronteira Infinita"
    DAWN_OF_DC = "Dawn of DC"
    DC_ALL_IN = "DC All In"
    DC_ALL_IN_ABSOLUTE = "DC All In, Absolute Universe"
    ELSEWORLDS = "Elseworlds / Black Label"


class Status(str, Enum):
    CONTINUING = "Continuing"
    ENDED = "Ended"


VALID_PUBLISHERS = {e.value for e in Publisher}
VALID_FORMATS = {e.value for e in Format}
VALID_STATUS = {e.value for e in Status}

COLLECTED_FORMATS = {
    Format.TPB.value,
    Format.HARDCOVER.value,
    Format.OMNIBUS.value,
    Format.ABSOLUTE.value,
    Format.GRAPHIC_NOVEL.value,
}


SERIESGROUP_REGISTRY: dict[str, dict] = {
    entry_id: {"names": dict(entry.names), "aliases": list(entry.aliases)}
    for entry_id, entry in vocabulary.load_series_groups().items()
}
SERIESGROUP_IDS: tuple[str, ...] = tuple(SERIESGROUP_REGISTRY)
SERIESGROUP_NAMES: dict[str, dict[str, str]] = {
    entry_id: dict(spec["names"])
    for entry_id, spec in SERIESGROUP_REGISTRY.items()
}
SERIESGROUP_ALIASES_BY_ID: dict[str, tuple[str, ...]] = {
    entry_id: tuple(spec.get("aliases") or ())
    for entry_id, spec in SERIESGROUP_REGISTRY.items()
}

STORYARC_EVENTS: dict[str, dict] = {
    entry_id: {"names": dict(entry.names), "aliases": list(entry.aliases)}
    for entry_id, entry in vocabulary.load_story_arc_aliases().items()
}
STORYARC_IDS: tuple[str, ...] = tuple(STORYARC_EVENTS)
STORYARC_NAMES: dict[str, dict[str, str]] = {
    arc_id: dict(spec["names"]) for arc_id, spec in STORYARC_EVENTS.items()
}
STORYARC_ALIASES_BY_ID: dict[str, tuple[str, ...]] = {
    arc_id: tuple(spec.get("aliases") or ())
    for arc_id, spec in STORYARC_EVENTS.items()
}


def series_group_name(group_id: str, language: str) -> str:
    """Display name of a SeriesGroup ID in `language`, then English, then the ID."""
    return vocabulary.series_group_name(group_id, language)


def story_arc_name(arc_id: str, language: str) -> str:
    """Display name of a StoryArc ID in `language`, then English, then the ID."""
    return vocabulary.story_arc_name(arc_id, language)


def series_group_id(value: str) -> str | None:
    """Stable SeriesGroup ID for a stable ID, display name or legacy alias."""
    return vocabulary.series_group_id(value)


def story_arc_id(value: str) -> str | None:
    """Stable StoryArc ID for a known name/alias, or a slug for an open arc."""
    return vocabulary.story_arc_id(value)


STORYARC_TAG_DENY: tuple[str, ...] = (
    "Emerald Twilight", "Emerald Knights", "Brightest Day", "Blackest Night",
    "Sinestro Corps War", "War of the Light", "Knightfall", "Knight Terrors",
    "Dark Crisis", "Dark Nights: Metal", "Dark Nights: Death Metal",
    "Year of the Villain", "Flashpoint", "Infinite Crisis", "Final Crisis",
    "The Final Night", "Reign of the Supermen!", "No Man's Land", "Zero Hour",
    "Dark Web", "Fear State", "Gang War", "Shadow War", "Beast World",
    "Lazarus Planet",
)


def _tag_norm(s: str) -> str:
    return " ".join(str(s).replace("&", "and").split()).casefold()


EVENT_TAG_DENY: set[str] = (
    {_tag_norm(name) for names in STORYARC_NAMES.values() for name in names.values()}
    | {
        _tag_norm(alias)
        for aliases in STORYARC_ALIASES_BY_ID.values()
        for alias in aliases
    }
    | {
        _tag_norm("Evento DC: " + names["pt-BR"])
        for names in STORYARC_NAMES.values()
        if names.get("pt-BR")
    }
    | {_tag_norm(x) for x in STORYARC_TAG_DENY}
)

SERIESGROUP_TAG_DENY: tuple[str, ...] = (
    tuple(
        name for names in SERIESGROUP_NAMES.values() for name in names.values()
    )
    + tuple(
        alias
        for aliases in SERIESGROUP_ALIASES_BY_ID.values()
        for alias in aliases
    )
    + ("Saga do Batman",)
)
SERIESGROUP_TAG_DENY_SET: set[str] = {
    " ".join(x.replace("-", " ").split()).casefold() for x in SERIESGROUP_TAG_DENY
}
del _tag_norm

DOWNLOAD_HOSTS = {
    "mediafire.com": "mediafire",
    "mega.nz": "mega",
    "mega.co.nz": "mega",
    "4shared.com": "4shared",
    "terabox.com": "terabox",
    "terabox.app": "terabox",
    "teraboxapp.com": "terabox",
    "1024terabox.com": "terabox",
    "1024tera.com": "terabox",
    "4funbox.com": "terabox",
    "mirrobox.com": "terabox",
    "nephobox.com": "terabox",
    "momerybox.com": "terabox",
    "tibibox.com": "terabox",
    "freeterabox.com": "terabox",
}
DOWNLOAD_RETRIES = 3           # attempts per file
DOWNLOAD_RETRY_SLEEP = 5       # seconds between attempts of the same file
DOWNLOAD_ITEM_SLEEP = (1, 3)   # random seconds between files
DOWNLOAD_PAGE_TIMEOUT = 60     # seconds, host page / API request
DOWNLOAD_TIMEOUT = 600         # seconds, file transfer
DOWNLOAD_MIN_BYTES = 1000      # smaller than this is never a comic
DOWNLOAD_MIN_FREE_MB = 1024    # free space required in INPUT_DIR before starting
DOWNLOAD_HEARTBEAT = 60        # seconds; a line only when ONE file takes longer than this
TERABOX_ARIA2_TIMEOUT = 3600   # seconds per file
