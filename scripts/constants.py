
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
VALID_SERIES_GROUPS = {e.value for e in SeriesGroup} | {""}
VALID_STATUS = {e.value for e in Status}

COLLECTED_FORMATS = {
    Format.TPB.value,
    Format.HARDCOVER.value,
    Format.OMNIBUS.value,
    Format.ABSOLUTE.value,
    Format.GRAPHIC_NOVEL.value,
}

STORYARC_EVENTS: dict[str, tuple[str, ...]] = {
    "Hora Zero": (
        "zero hour", "zero hora", "evento dc: hora zero", "evento dc: zero hour",
    ),
    "Crise nas Infinitas Terras": (
        "crisis on infinite earths", "crise nas infinitas terras!",
        "evento dc: crise nas infinitas terras",
    ),
    "Armageddon 2001": ("evento dc: armageddon 2001",),
    "Terra de Ninguém": (
        "no man's land", "no mans land", "batman: no man's land",
        "terra de ninguem",
    ),
    "Contágio": ("contagio", "contagion", "batman: contagio", "batman: contágio",
                 "batman: contagion"),
    "O Legado do Demônio": (
        "batman: legacy", "legacy", "batman: o legado do demonio",
        "o legado do demonio",
    ),
    "Reino dos Supermen": (
        "reign of the supermen!", "reign of the supermen", "reino dos supermen!",
    ),
    "Genesis": (),
    "Day of Judgment": (),
    "Joker's Last Laugh": (),
    "Black Circle: Urban Knights": (),
    "Justice League: Breakdowns": (),
    "Gorilla Warfare": (),
    "Capital Punishment": (),
    "The Siege of the Zi Charam": (),
    "Underworld Unleashed": (),
    "The Final Night": (),
    "Hard-Traveling Heroes: The Next Generation": (),
    "DCU: Trinity": (),
    "A Noite dos Homens-Monstro": (
        "night of the monster men", "the monster men",
    ),
    "Resistência Gotham": ("gotham resistance",),
    "Ano do Vilão": ("year of the villain",),
    "Estado de Medo": (
        "fear state", "nightwing: fear state", "batman: fear state",
        "estado de miedo",
    ),
    "Os Melhores Filhos do Mundo": (),
    "Terrores dos Cavaleiros": (
        "knight terrors", "knight terrors: nightwing",
    ),
}


STORYARC_CANONICAL = {c.casefold(): c for c in STORYARC_EVENTS}
STORYARC_ALIASES: dict[str, str] = {}
for _canon, _aliases in STORYARC_EVENTS.items():
    for _alias in _aliases:
        STORYARC_ALIASES.setdefault(_alias.casefold(), _canon)
del _canon, _aliases, _alias # não exportar as variáveis do loop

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
    {_tag_norm(c) for c in STORYARC_CANONICAL.values()}
    | {_tag_norm(a) for a in STORYARC_ALIASES}
    | {_tag_norm("Evento DC: " + c) for c in STORYARC_CANONICAL.values()}
    | {_tag_norm(x) for x in STORYARC_TAG_DENY}
)
del _tag_norm

SERIESGROUP_TAG_DENY: tuple[str, ...] = (
    "Renascimento", "DC Rebirth", "Rebirth",
    "Dawn of DC", "Alvorecer DC",
    "Fronteira Infinita", "Infinite Frontier",
    "Os Novos 52", "Novos 52", "The New 52", "New 52",
    "Pré-Crisis", "Pre-Crisis", "Pós-Crise", "Post-Crisis",
    "DC All In", "DC All-In", "All In", "Absolute Universe",
    "Elseworlds / Black Label", "Elseworlds", "Black Label",
    "Saga do Batman",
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
