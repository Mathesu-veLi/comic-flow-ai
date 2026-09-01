# constants.py — Enums e constantes do projeto
#
# Use Enums para campos com lista fechada para evitar erros de digitação.

from enum import Enum


class Publisher(str, Enum):
    DC_COMICS = "DC Comics"
    PANINI_COMICS = "Panini Comics"
    EAGLEMOSS = "Eaglemoss Collections"


class Format(str, Enum):
    SINGLE_ISSUE = "Single Issue"
    TPB = "TPB"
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


# Valores válidos para uso em validação
VALID_PUBLISHERS = {e.value for e in Publisher}
VALID_FORMATS = {e.value for e in Format}
VALID_SERIES_GROUPS = {e.value for e in SeriesGroup} | {""}
VALID_STATUS = {e.value for e in Status}
