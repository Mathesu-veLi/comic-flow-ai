"""
config_compat.py — read config values through their schema-compatibility names.

The cache paths were renamed in docs/architecture/language-and-schema.md:
CACHE_RESEARCH replaces CACHE_PESQUISAS and CACHE_COVERS replaces CACHE_CAPAS.
A config.py written before the rename keeps working here.

LIBRARY_LANGUAGE is required: the public template ships it empty and the
pipeline refuses to run until the owner fills it. There is no silent default,
because a Brazilian default is exactly the assumption this tool removes.
METADATA_MODE defaults to "library"; SUPPORTED_LANGUAGES defaults to the three
languages that ship a complete locale pack.
"""

import json 
import os 
import sys 

DEFAULT_METADATA_MODE ="library"
DEFAULT_SUPPORTED_LANGUAGES =("en-US","pt-BR","de-DE")

LOCALES_DIR =os .path .join (
os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))),"locales"
)

_warned :set =set ()


class ConfigError (RuntimeError ):
    """A required config value is missing or invalid."""


def _cfg ():
    import config 
    return config 


def _warn_once (key :str ,message :str )->None :
    if key in _warned :
        return 
    _warned .add (key )
    print (f"[WARN] {message }",file =sys .stderr )


def cache_research ()->str :
    """Research artifact directory: CACHE_RESEARCH, or legacy CACHE_PESQUISAS."""
    cfg =_cfg ()
    value =getattr (cfg ,"CACHE_RESEARCH","")or getattr (cfg ,"CACHE_PESQUISAS","")
    if not value :
        raise AttributeError (
        "config.py must define CACHE_RESEARCH (or the legacy CACHE_PESQUISAS)."
        )
    return value 


def cache_covers ()->str :
    """Cover cache directory: CACHE_COVERS, or legacy CACHE_CAPAS."""
    cfg =_cfg ()
    value =getattr (cfg ,"CACHE_COVERS","")or getattr (cfg ,"CACHE_CAPAS","")
    if not value :
        raise AttributeError (
        "config.py must define CACHE_COVERS (or the legacy CACHE_CAPAS)."
        )
    return value 


def library_language ()->str :
    """Canonical library language; a missing or unsupported value is an error."""
    value =str (getattr (_cfg (),"LIBRARY_LANGUAGE","")or "").strip ()
    if not value :
        raise ConfigError (
        "LIBRARY_LANGUAGE is required in config.py. Set it to the BCP 47 tag "
        "of your library (for example 'en-US', 'pt-BR' or 'de-DE') and run "
        "again. The public config.example.py ships it empty on purpose."
        )
    supported =supported_languages ()
    for tag in supported :
        if value .casefold ()==tag .casefold ():
            return tag 
    raise ConfigError (
    f"LIBRARY_LANGUAGE {value !r } is not in SUPPORTED_LANGUAGES "
    f"({', '.join (supported )}). Add its locale pack or fix config.py."
    )


METADATA_MODES =("library","edition")


def metadata_mode ()->str :
    """Metadata language mode: "library" (default) or "edition"."""
    value =getattr (_cfg (),"METADATA_MODE","")
    if not value :
        _warn_once (
        "metadata_mode",
        f"METADATA_MODE is not set in config.py — reading it as "
        f"{DEFAULT_METADATA_MODE !r }.",
        )
        return DEFAULT_METADATA_MODE 
    text =str (value ).strip ().lower ()
    if text not in METADATA_MODES :
        raise ConfigError (
        f"METADATA_MODE {value !r } is invalid. Use 'library' (metadata in "
        "LIBRARY_LANGUAGE) or 'edition' (metadata in metadata.language)."
        )
    return text 


def cache_languages ()->str :
    """Language probe directory: sibling `languages/` of CACHE_RESEARCH."""
    return os .path .join (os .path .dirname (cache_research ()),"languages")


def _pack_path (tag :str )->str :
    return os .path .join (LOCALES_DIR ,tag .lower ()+".json")


def _declared_language (path :str )->str :
    """The `language` field of a locale pack, or "" when it cannot be read."""
    try :
        with open (path ,encoding ="utf-8")as fh :
            pack =json .load (fh )
    except (OSError ,json .JSONDecodeError ):
        return ""
    return str (pack .get ("language")or "")if isinstance (pack ,dict )else ""


def supported_languages ()->tuple :
    """Languages with a complete locale pack, validated.

    A string, an empty list, a duplicate or a tag whose pack is missing or
    declares another language is a configuration error, never a silent
    downgrade. The default applies only when the key is absent.
    """
    value =getattr (_cfg (),"SUPPORTED_LANGUAGES",None )
    if value is None or value =="":
        _warn_once (
        "supported_languages",
        f"SUPPORTED_LANGUAGES is not set in config.py — reading it as "
        f"{DEFAULT_SUPPORTED_LANGUAGES }.",
        )
        value =DEFAULT_SUPPORTED_LANGUAGES 
    if isinstance (value ,str )or not isinstance (value ,(tuple ,list )):
        raise ConfigError (
        "SUPPORTED_LANGUAGES must be a tuple or list of BCP 47 tags "
        f"(for example ('en-US', 'pt-BR')), not {type (value ).__name__ }."
        )
    if not value :
        raise ConfigError ("SUPPORTED_LANGUAGES must list at least one language.")
    tags :list [str ]=[]
    seen :set [str ]=set ()
    for item in value :
        if not isinstance (item ,str )or not item .strip ():
            raise ConfigError (
            f"SUPPORTED_LANGUAGES contains a non-string tag: {item !r }."
            )
        tag =item .strip ()
        path =_pack_path (tag )
        if not os .path .isfile (path ):
            raise ConfigError (
            f"SUPPORTED_LANGUAGES contains {tag !r }, but its locale pack is "
            f"missing: {path }."
            )
        declared =_declared_language (path )
        if declared !=tag :
            raise ConfigError (
            f"SUPPORTED_LANGUAGES contains {tag !r }, but {path } declares "
            f"{declared !r }. Use the pack's canonical tag."
            )
        if tag .casefold ()in seen :
            raise ConfigError (f"SUPPORTED_LANGUAGES lists {tag !r } more than once.")
        seen .add (tag .casefold ())
        tags .append (tag )
    return tuple (tags )


def reading_order_enabled ()->bool :
    """Whether the pipeline creates the reading-order guide after conversion.

    Defaults to True when the key is absent from config.py. Can be overridden
    per-run with the --order / --no-order CLI flags.
    """
    return bool (getattr (_cfg (),"READING_ORDER_ENABLED",True ))
