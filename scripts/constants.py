
from enum import Enum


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


SERIESGROUP_REGISTRY: dict[str, dict] = {
    "pre_crisis": {
        "names": {
            "pt-BR": "Pré-Crise",
            "en-US": "Pre-Crisis",
            "de-DE": "Pre-Crisis",
        },
        "aliases": ("pré-crise", "pre-crisis", "pré crise", "pre crisis"),
    },
    "post_crisis": {
        "names": {
            "pt-BR": "Pós-Crise",
            "en-US": "Post-Crisis",
            "de-DE": "Post-Crisis",
        },
        "aliases": ("pós-crise", "post-crisis", "pós crise", "post crisis"),
    },
    "new_52": {
        "names": {
            "pt-BR": "Os Novos 52",
            "en-US": "The New 52",
            "de-DE": "The New 52",
        },
        "aliases": ("os novos 52", "novos 52", "the new 52", "new 52"),
    },
    "rebirth": {
        "names": {
            "pt-BR": "Renascimento",
            "en-US": "DC Rebirth",
            "de-DE": "Rebirth",
        },
        "aliases": ("renascimento", "dc rebirth", "rebirth"),
    },
    "infinite_frontier": {
        "names": {
            "pt-BR": "Fronteira Infinita",
            "en-US": "Infinite Frontier",
            "de-DE": "Infinite Frontier",
        },
        "aliases": ("fronteira infinita", "infinite frontier"),
    },
    "dawn_of_dc": {
        "names": {
            "pt-BR": "Dawn of DC",
            "en-US": "Dawn of DC",
            "de-DE": "Dawn of DC",
        },
        "aliases": ("dawn of dc", "alvorecer dc"),
    },
    "dc_all_in": {
        "names": {
            "pt-BR": "DC All In",
            "en-US": "DC All In",
            "de-DE": "DC All In",
        },
        "aliases": ("dc all in", "dc all-in", "all in"),
    },
    "dc_all_in_absolute": {
        "names": {
            "pt-BR": "DC All In, Absolute Universe",
            "en-US": "DC All In, Absolute Universe",
            "de-DE": "DC All In, Absolute Universe",
        },
        "aliases": (
            "dc all in, absolute universe", "dc all-in, absolute universe",
            "dc all in absolute universe", "absolute universe",
        ),
    },
    "elseworlds": {
        "names": {
            "pt-BR": "Elseworlds / Black Label",
            "en-US": "Elseworlds / Black Label",
            "de-DE": "Elseworlds / Black Label",
        },
        "aliases": ("elseworlds / black label", "elseworlds", "black label"),
    },
}

SERIESGROUP_IDS: tuple[str, ...] = tuple(SERIESGROUP_REGISTRY)
SERIESGROUP_NAMES: dict[str, dict[str, str]] = {
    group_id: dict(spec["names"])
    for group_id, spec in SERIESGROUP_REGISTRY.items()
}
SERIESGROUP_ALIASES_BY_ID: dict[str, tuple[str, ...]] = {
    group_id: tuple(spec.get("aliases") or ())
    for group_id, spec in SERIESGROUP_REGISTRY.items()
}

VALID_SERIES_GROUPS = {
    names["pt-BR"] for names in SERIESGROUP_NAMES.values()
} | {""}

COLLECTED_FORMATS = {
    Format.TPB.value,
    Format.HARDCOVER.value,
    Format.OMNIBUS.value,
    Format.ABSOLUTE.value,
    Format.GRAPHIC_NOVEL.value,
}

STORYARC_EVENTS: dict[str, dict] = {
    "zero_hour": {
        "names": {
            "pt-BR": "Hora Zero",
            "en-US": "Zero Hour",
            "de-DE": "Zero Hour",
        },
        "aliases": (
            "zero hour", "zero hora", "evento dc: hora zero",
            "evento dc: zero hour",
        ),
    },
    "crisis_on_infinite_earths": {
        "names": {
            "pt-BR": "Crise nas Infinitas Terras",
            "en-US": "Crisis on Infinite Earths",
            "de-DE": "Crisis on Infinite Earths",
        },
        "aliases": (
            "crisis on infinite earths", "crise nas infinitas terras!",
            "evento dc: crise nas infinitas terras",
        ),
    },
    "armageddon_2001": {
        "names": {
            "pt-BR": "Armageddon 2001",
            "en-US": "Armageddon 2001",
            "de-DE": "Armageddon 2001",
        },
        "aliases": ("evento dc: armageddon 2001",),
    },
    "no_mans_land": {
        "names": {
            "pt-BR": "Terra de Ninguém",
            "en-US": "No Man's Land",
            "de-DE": "No Man's Land",
        },
        "aliases": (
            "no man's land", "no mans land", "batman: no man's land",
            "terra de ninguem",
        ),
    },
    "contagion": {
        "names": {
            "pt-BR": "Contágio",
            "en-US": "Batman: Contagion",
            "de-DE": "Batman: Contagion",
        },
        "aliases": (
            "contagio", "contagion", "batman: contagio", "batman: contágio",
            "batman: contagion",
        ),
    },
    "legacy": {
        "names": {
            "pt-BR": "O Legado do Demônio",
            "en-US": "Batman: Legacy",
            "de-DE": "Batman: Legacy",
        },
        "aliases": (
            "batman: legacy", "legacy", "batman: o legado do demonio",
            "o legado do demonio",
        ),
    },
    "reign_of_the_supermen": {
        "names": {
            "pt-BR": "Reino dos Supermen",
            "en-US": "Reign of the Supermen!",
            "de-DE": "Reign of the Supermen!",
        },
        "aliases": (
            "reign of the supermen!", "reign of the supermen",
            "reino dos supermen!",
        ),
    },
    "genesis": {
        "names": {"pt-BR": "Genesis", "en-US": "Genesis", "de-DE": "Genesis"},
        "aliases": (),
    },
    "day_of_judgment": {
        "names": {
            "pt-BR": "Day of Judgment",
            "en-US": "Day of Judgment",
            "de-DE": "Day of Judgment",
        },
        "aliases": (),
    },
    "jokers_last_laugh": {
        "names": {
            "pt-BR": "Joker's Last Laugh",
            "en-US": "Joker's Last Laugh",
            "de-DE": "Joker's Last Laugh",
        },
        "aliases": (),
    },
    "black_circle_urban_knights": {
        "names": {
            "pt-BR": "Black Circle: Urban Knights",
            "en-US": "Black Circle: Urban Knights",
            "de-DE": "Black Circle: Urban Knights",
        },
        "aliases": (),
    },
    "justice_league_breakdowns": {
        "names": {
            "pt-BR": "Justice League: Breakdowns",
            "en-US": "Justice League: Breakdowns",
            "de-DE": "Justice League: Breakdowns",
        },
        "aliases": (),
    },
    "gorilla_warfare": {
        "names": {
            "pt-BR": "Gorilla Warfare",
            "en-US": "Gorilla Warfare",
            "de-DE": "Gorilla Warfare",
        },
        "aliases": (),
    },
    "capital_punishment": {
        "names": {
            "pt-BR": "Capital Punishment",
            "en-US": "Capital Punishment",
            "de-DE": "Capital Punishment",
        },
        "aliases": (),
    },
    "siege_of_the_zi_charam": {
        "names": {
            "pt-BR": "The Siege of the Zi Charam",
            "en-US": "The Siege of the Zi Charam",
            "de-DE": "The Siege of the Zi Charam",
        },
        "aliases": (),
    },
    "underworld_unleashed": {
        "names": {
            "pt-BR": "Underworld Unleashed",
            "en-US": "Underworld Unleashed",
            "de-DE": "Underworld Unleashed",
        },
        "aliases": (),
    },
    "final_night": {
        "names": {
            "pt-BR": "The Final Night",
            "en-US": "The Final Night",
            "de-DE": "The Final Night",
        },
        "aliases": (),
    },
    "hard_traveling_heroes": {
        "names": {
            "pt-BR": "Hard-Traveling Heroes: The Next Generation",
            "en-US": "Hard-Traveling Heroes: The Next Generation",
            "de-DE": "Hard-Traveling Heroes: The Next Generation",
        },
        "aliases": (),
    },
    "dcu_trinity": {
        "names": {
            "pt-BR": "DCU: Trinity",
            "en-US": "DCU: Trinity",
            "de-DE": "DCU: Trinity",
        },
        "aliases": (),
    },
    "night_of_the_monster_men": {
        "names": {
            "pt-BR": "A Noite dos Homens-Monstro",
            "en-US": "Night of the Monster Men",
            "de-DE": "Night of the Monster Men",
        },
        "aliases": ("night of the monster men", "the monster men"),
    },
    "gotham_resistance": {
        "names": {
            "pt-BR": "Resistência Gotham",
            "en-US": "Gotham Resistance",
            "de-DE": "Gotham Resistance",
        },
        "aliases": ("gotham resistance",),
    },
    "year_of_the_villain": {
        "names": {
            "pt-BR": "Ano do Vilão",
            "en-US": "Year of the Villain",
            "de-DE": "Year of the Villain",
        },
        "aliases": ("year of the villain",),
    },
    "fear_state": {
        "names": {
            "pt-BR": "Estado de Medo",
            "en-US": "Fear State",
            "de-DE": "Fear State",
        },
        "aliases": (
            "fear state", "nightwing: fear state", "batman: fear state",
            "estado de miedo",
        ),
    },
    "worlds_finest_children": {
        "names": {
            "pt-BR": "Os Melhores Filhos do Mundo",
            "en-US": "World's Finest Sons",
            "de-DE": "World's Finest Sons",
        },
        "aliases": (),
    },
    "knight_terrors": {
        "names": {
            "pt-BR": "Terrores dos Cavaleiros",
            "en-US": "Knight Terrors",
            "de-DE": "Knight Terrors",
        },
        "aliases": ("knight terrors", "knight terrors: nightwing"),
    },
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
    """Display name of a SeriesGroup ID in `language`, falling back to pt-BR."""
    names = SERIESGROUP_NAMES.get(group_id) or {}
    return names.get(language) or names.get("pt-BR") or group_id


def story_arc_name(arc_id: str, language: str) -> str:
    """Display name of a StoryArc ID in `language`, then the original English, then the ID."""
    names = STORYARC_NAMES.get(arc_id) or {}
    return names.get(language) or names.get("en-US") or arc_id


def _vocabulary_id(value: str, ids: tuple, names: dict, aliases: dict) -> str | None:
    """Stable ID for an ID, display name or alias; None when unknown."""
    text = str(value or "").strip()
    if not text:
        return None
    if text in ids:
        return text
    folded = text.casefold()
    for entry_id in ids:
        candidates = list((names.get(entry_id) or {}).values())
        candidates.extend(aliases.get(entry_id) or ())
        if any(text == candidate for candidate in candidates):
            return entry_id
        if any(folded == candidate.casefold() for candidate in candidates):
            return entry_id
    return None


def series_group_id(value: str) -> str | None:
    """Stable SeriesGroup ID for a stable ID, display name or legacy alias."""
    return _vocabulary_id(
        value, SERIESGROUP_IDS, SERIESGROUP_NAMES, SERIESGROUP_ALIASES_BY_ID
    )


def story_arc_id(value: str) -> str | None:
    """Stable StoryArc ID for a stable ID, display name or legacy alias."""
    return _vocabulary_id(
        value, STORYARC_IDS, STORYARC_NAMES, STORYARC_ALIASES_BY_ID
    )


STORYARC_CANONICAL = {
    names["pt-BR"].casefold(): names["pt-BR"]
    for names in STORYARC_NAMES.values()
}
STORYARC_ALIASES: dict[str, str] = {}
for _arc_id, _aliases in STORYARC_ALIASES_BY_ID.items():
    for _alias in _aliases:
        STORYARC_ALIASES.setdefault(
            _alias.casefold(), STORYARC_NAMES[_arc_id]["pt-BR"]
        )
del _arc_id, _aliases, _alias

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
    }
    | {_tag_norm(x) for x in STORYARC_TAG_DENY}
)
del _tag_norm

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
