"""
vocabulary.py — taxonomy packs: closed eras and an open story-arc vocabulary.

A taxonomy pack is tracked data under `data/taxonomy/<id>/`: a `manifest.json`
declares the pack identity, its imprints and the small recognition lists, and
names the two vocabularies that hold the data. The active pack is `dc`
(`DEFAULT_TAXONOMY`).

Eras (`series_group`) are a small, closed work taxonomy in the pack's
`series_groups.json`.

Story arcs are open. The pack's `story_arc_aliases.json` is an optional alias
overlay, used to recognise known cross-language names and keep their stable IDs.
A new arc does not require an edit here: a validated research artifact may
introduce it when it carries the published name and a source URL. Its stable ID
is a slug of that name.

Taxonomy belongs to the work, never to the publisher: a locale pack decides
which publisher an edition markets, the taxonomy pack decides the continuity of
the work. The loader takes a pack ID, never a publisher.

An index derived from research artifacts and the existing library
(`DATA_DIR/vocabulary/story_arcs.index.json`) supplies lookup and near-duplicate
warnings. `DATA_DIR/vocabulary/tags.index.json` records the accepted tags and
issue titles and is the baseline for tag provenance. Both are generated, never
edited by hand.

CLI:
    python3 scripts/vocabulary.py packs
    python3 scripts/vocabulary.py lookup "<name>"
    python3 scripts/vocabulary.py eras
    python3 scripts/vocabulary.py index
    python3 scripts/vocabulary.py add <id> --name pt-BR="..." --alias "..."
    python3 scripts/vocabulary.py check
"""

import argparse 
import difflib 
import glob 
import hashlib 
import json 
import os 
import re 
import sys 
import unicodedata 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
from scripts .util .logger import get_logger 
import zipfile 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))

from dataclasses import dataclass 
from datetime import datetime ,timezone 
from functools import lru_cache 
from xml .etree import ElementTree 

from scripts .util .tag_rules import normalize_tag 

REPO_ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
TAXONOMY_DIR =os .path .join (REPO_ROOT ,"data","taxonomy")
DEFAULT_TAXONOMY ="dc"

INDEX_VERSION =1 
NEAR_MATCH_RATIO =0.86 


class VocabularyError (RuntimeError ):
    """A taxonomy pack is missing, unreadable or malformed."""


@dataclass (frozen =True )
class TaxonomyPack :
    """One taxonomy pack: identity, imprints, pack lists and data files."""

    id :str 
    names :dict 
    imprints :tuple [str ,...]
    series_groups_file :str 
    story_arc_aliases_file :str 
    nuclei_without_character :frozenset [str ]
    root :str 
    raw :dict 


@dataclass (frozen =True )
class Entry :
    """One vocabulary entry: a stable ID, localized names and recognition aliases."""

    id :str 
    names :dict 
    aliases :tuple =()

    def display (self ,language :str ="",fallback_language :str ="")->str :
        """Display name for `language`, then `fallback_language`, then English.

        The last resort is the stable ID, never another language's display name.
        """
        for tag in (language ,fallback_language ,"en-US"):
            name =(self .names or {}).get (tag )
            if name :
                return str (name )
        return self .id 


def _read_json (path :str ,what :str ="vocabulary file")->dict :
    try :
        with open (path ,encoding ="utf-8")as fh :
            data =json .load (fh )
    except FileNotFoundError as exc :
        raise VocabularyError (f"missing {what }: {path }")from exc 
    except (OSError ,json .JSONDecodeError )as exc :
        raise VocabularyError (f"unreadable {what }: {path } ({exc })")from exc 
    if not isinstance (data ,dict ):
        raise VocabularyError (f"{what } must be a JSON object: {path }")
    return data 


def _entries (path :str ,kind :str )->dict :
    raw =_read_json (path )
    out :dict ={}
    for entry_id ,spec in raw .items ():
        if not isinstance (spec ,dict ):
            raise VocabularyError (f"{path }: entry {entry_id !r } must be an object")
        names =spec .get ("names")
        if not isinstance (names ,dict )or not names :
            raise VocabularyError (f"{path }: entry {entry_id !r } needs a non-empty names object")
        aliases =spec .get ("aliases")or []
        if not isinstance (aliases ,list ):
            raise VocabularyError (f"{path }: entry {entry_id !r } aliases must be a list")
        out [str (entry_id )]=Entry (
        id =str (entry_id ),
        names ={str (tag ):str (name )for tag ,name in names .items ()if name },
        aliases =tuple (str (alias )for alias in aliases if str (alias ).strip ()),
        )
    if not out :
        raise VocabularyError (f"{path }: the {kind } vocabulary is empty")
    return out 


def available_packs ()->tuple [str ,...]:
    """IDs of the discoverable taxonomy packs, in alphabetical order."""
    try :
        entries =sorted (os .scandir (TAXONOMY_DIR ),key =lambda entry :entry .name )
    except OSError :
        return ()
    return tuple (
    entry .name for entry in entries 
    if entry .is_dir ()
    and os .path .isfile (os .path .join (entry .path ,"manifest.json"))
    )


def _manifest_names (value :object ,path :str )->dict :
    if not isinstance (value ,dict )or not value :
        raise VocabularyError (f"{path }: 'names' must be a non-empty object")
    if "en-US"not in value :
        raise VocabularyError (f"{path }: 'names' needs an 'en-US' entry")
    names :dict ={}
    for tag ,name in value .items ():
        if not isinstance (tag ,str )or not tag .strip ():
            raise VocabularyError (f"{path }: 'names' has an empty language tag")
        if name is None :
            names [tag ]=None 
            continue 
        if not isinstance (name ,str )or not name .strip ():
            raise VocabularyError (
            f"{path }: 'names' value for {tag !r } must be a string or null"
            )
        names [tag ]=name 
    return names 


def _manifest_strings (value :object ,field :str ,path :str )->tuple [str ,...]:
    if not isinstance (value ,list ):
        raise VocabularyError (f"{path }: {field !r } must be a list of strings")
    out =[]
    for item in value :
        if not isinstance (item ,str )or not item .strip ():
            raise VocabularyError (f"{path }: {field !r } must be a list of strings")
        out .append (item )
    return tuple (out )


def _manifest_imprints (value :object ,path :str )->tuple [str ,...]:
    imprints =_manifest_strings (value ,"imprints",path )
    if not imprints :
        raise VocabularyError (f"{path }: 'imprints' must not be empty")
    if len (set (imprints ))!=len (imprints ):
        raise VocabularyError (f"{path }: 'imprints' must not repeat a value")
    return imprints 


def _manifest_reference (manifest :dict ,field :str ,root :str ,
manifest_path :str )->str :
    value =manifest .get (field )
    if not isinstance (value ,str )or not value .strip ():
        raise VocabularyError (
        f"{manifest_path }: {field !r } must name a file inside the pack"
        )
    text =value .strip ()
    parts =text .replace ("\\","/").split ("/")
    if os .path .isabs (text )or ".."in parts :
        raise VocabularyError (
        f"{manifest_path }: {field !r } must stay inside the pack: {text !r }"
        )
    if not os .path .isfile (os .path .join (root ,text )):
        raise VocabularyError (
        f"{manifest_path }: {field !r } points to a missing file: {text }"
        )
    return text 


@lru_cache (maxsize =8 )
def load_pack (pack_id :str |None =None )->TaxonomyPack :
    """Load and validate one taxonomy pack; the default is `dc`."""
    resolved =str (pack_id or DEFAULT_TAXONOMY )
    available =available_packs ()
    if resolved not in available :
        listing =", ".join (available )or "none"
        raise VocabularyError (
        f"unknown taxonomy pack {resolved !r }. Available: {listing }"
        )
    root =os .path .join (TAXONOMY_DIR ,resolved )
    manifest_path =os .path .join (root ,"manifest.json")
    raw =_read_json (manifest_path ,"taxonomy manifest")
    version =raw .get ("version")
    if version !=1 :
        raise VocabularyError (
        f"{manifest_path }: 'version' must be 1, got {version !r }"
        )
    manifest_id =raw .get ("id")
    if not isinstance (manifest_id ,str )or not manifest_id .strip ():
        raise VocabularyError (f"{manifest_path }: 'id' must be a non-empty string")
    if manifest_id !=resolved :
        raise VocabularyError (
        f"{manifest_path }: 'id' {manifest_id !r } does not match the "
        f"directory {resolved !r }"
        )
    return TaxonomyPack (
    id =manifest_id ,
    names =_manifest_names (raw .get ("names"),manifest_path ),
    imprints =_manifest_imprints (raw .get ("imprints"),manifest_path ),
    series_groups_file =_manifest_reference (
    raw ,"series_groups",root ,manifest_path ),
    story_arc_aliases_file =_manifest_reference (
    raw ,"story_arc_aliases",root ,manifest_path ),
    nuclei_without_character =frozenset (_manifest_strings (
    raw .get ("nuclei_without_character"),
    "nuclei_without_character",manifest_path )),
    root =root ,
    raw =raw ,
    )


def series_groups_path (pack_id :str |None =None )->str :
    """Path of the closed era vocabulary in the requested pack."""
    pack =load_pack (pack_id )
    return os .path .join (pack .root ,pack .series_groups_file )


def story_arc_aliases_path (pack_id :str |None =None )->str :
    """Path of the story-arc alias overlay in the requested pack."""
    pack =load_pack (pack_id )
    return os .path .join (pack .root ,pack .story_arc_aliases_file )


@lru_cache (maxsize =8 )
def load_series_groups (pack_id :str |None =None )->dict :
    """Closed era vocabulary, stable ID -> Entry."""
    return _entries (series_groups_path (pack_id ),"series group")


@lru_cache (maxsize =8 )
def load_story_arc_aliases (pack_id :str |None =None )->dict :
    """Optional story-arc alias overlay, stable ID -> Entry."""
    return _entries (story_arc_aliases_path (pack_id ),"story arc alias")


def clear_caches ()->None :
    """Drop the pack, era and story-arc caches (tests or a rewritten manifest)."""
    load_pack .cache_clear ()
    load_series_groups .cache_clear ()
    load_story_arc_aliases .cache_clear ()


def normalize (value :str )->str :
    """Canonical comparison form: NFC, single spaces, trimmed."""
    return " ".join (unicodedata .normalize ("NFC",str (value or "")).split ())


def fold (value :str )->str :
    """Case-insensitive comparison form."""
    return normalize (value ).casefold ()


def slugify (value :str )->str :
    """Stable, language-neutral ID from a display name.

    Accents are removed, punctuation becomes `_`, and non-Latin names fall back
    to a short deterministic hash so the ID stays stable and non-empty.
    """
    text =unicodedata .normalize ("NFKD",normalize (value ))
    text ="".join (char for char in text if not unicodedata .combining (char ))
    text =text .casefold ()
    text =re .sub (r"['’`]","",text )
    text =re .sub (r"[^a-z0-9]+","_",text ).strip ("_")
    if text :
        return text 
    digest =hashlib .sha1 (normalize (value ).encode ("utf-8")).hexdigest ()[:8 ]
    return f"arc_{digest }"


def _find (entries :dict ,value :str )->Entry |None :
    text =normalize (value )
    if not text :
        return None 
    folded =text .casefold ()
    for entry in entries .values ():
        if text ==entry .id :
            return entry 
    for entry in entries .values ():
        for name in entry .names .values ():
            if text ==name or folded ==name .casefold ():
                return entry 
        for alias in entry .aliases :
            if text ==alias or folded ==alias .casefold ():
                return entry 
    return None 


def series_group_id (value :str )->str |None :
    """Stable SeriesGroup ID for an ID, display name or alias; None when unknown."""
    entry =_find (load_series_groups (),value )
    return entry .id if entry else None 


def series_group_name (entry_id :str ,language :str )->str :
    """Display name of a SeriesGroup ID in `language` (never another language)."""
    entry =load_series_groups ().get (entry_id )
    return entry .display (language )if entry else entry_id 


def story_arc_lookup (value :str ,index :dict |None =None ,
pack_id :str |None =None )->Entry |None :
    """Known story arc for an ID, name or alias (overlay first, then index)."""
    entry =_find (load_story_arc_aliases (pack_id ),value )
    if entry is not None :
        return entry 
    if index :
        return _find (_index_entries (index ),value )
    return None 


def story_arc_id (value :str ,index :dict |None =None ,
pack_id :str |None =None )->str |None :
    """Stable ID for a story arc; unknown names get a slug, empty stays None."""
    text =normalize (value )
    if not text :
        return None 
    entry =story_arc_lookup (text ,index ,pack_id )
    return entry .id if entry else slugify (text )


def story_arc_name (entry_id :str ,language :str )->str :
    """Display name of a known StoryArc ID in `language`, else the stable ID."""
    entry =load_story_arc_aliases ().get (entry_id )
    return entry .display (language )if entry else entry_id 


def known_story_arc_terms ()->set :
    """Folded names and aliases of the tracked story-arc overlay."""
    terms :set =set ()
    for entry in load_story_arc_aliases ().values ():
        terms .add (fold (entry .id ))
        terms .update (fold (name )for name in entry .names .values ())
        terms .update (fold (alias )for alias in entry .aliases )
    return terms 


def _index_entries (index :dict )->dict :
    """Entry objects from an index document."""
    out :dict ={}
    for entry_id ,spec in (index .get ("entries")or {}).items ():
        names =spec .get ("names")or {}
        first ={}
        for tag ,values in names .items ():
            if isinstance (values ,list )and values :
                first [str (tag )]=str (values [0 ])
            elif isinstance (values ,str )and values :
                first [str (tag )]=values 
        aliases =[str (value )for values in names .values ()if isinstance (values ,list )
        for value in values ]
        out [str (entry_id )]=Entry (id =str (entry_id ),names =first ,aliases =tuple (aliases ))
    return out 


def default_index_path ()->str :
    """Generated index path under the configured DATA_DIR."""
    import config 

    return os .path .join (getattr (config ,"DATA_DIR",""),"vocabulary",
    "story_arcs.index.json")


def load_index (path :str ="")->dict :
    """Load a generated index; a missing or unreadable file is empty."""
    target =path or default_index_path ()
    try :
        with open (target ,encoding ="utf-8")as fh :
            data =json .load (fh )
    except (OSError ,json .JSONDecodeError ):
        return {"version":INDEX_VERSION ,"entries":{}}
    if not isinstance (data ,dict )or not isinstance (data .get ("entries"),dict ):
        return {"version":INDEX_VERSION ,"entries":{}}
    return data 


def save_index (index :dict ,path :str ="")->str :
    """Write the generated index, creating its directory."""
    target =path or default_index_path ()
    os .makedirs (os .path .dirname (target ),exist_ok =True )
    with open (target ,"w",encoding ="utf-8")as fh :
        json .dump (index ,fh ,ensure_ascii =False ,indent =2 ,sort_keys =True )
        fh .write ("\n")
    return target 


def _add_to_index (index :dict ,entry_id :str ,name :str ,language :str ,
source :str ,origin :str )->None :
    if not entry_id or not name :
        return 
    entries =index .setdefault ("entries",{})
    spec =entries .setdefault (
    entry_id ,{"names":{},"sources":[],"origins":[],"count":0 }
    )
    names =spec .setdefault ("names",{})
    tag =language or ""
    values =names .setdefault (tag ,[])
    if name not in values :
        values .append (name )
    if source and source not in spec ["sources"]:
        spec ["sources"].append (source )
    if origin not in spec ["origins"]:
        spec ["origins"].append (origin )
    spec ["count"]=int (spec .get ("count")or 0 )+1 


def _comicinfo_story_arc (path :str )->str :
    """`StoryArc` from a CBZ's ComicInfo.xml, or "" when absent/unreadable."""
    try :
        with zipfile .ZipFile (path )as archive :
            raw =archive .read ("ComicInfo.xml")
    except (KeyError ,OSError ,zipfile .BadZipFile ):
        return ""
    try :
        root =ElementTree .fromstring (raw )
    except ElementTree .ParseError :
        return ""
    node =root .find ("StoryArc")
    return (node .text or "").strip ()if node is not None else ""


def build_index (research_dir :str ,library_dir :str ="",warn =None )->dict :
    """Derive the story-arc index from research artifacts and the library.

    The library is read-only: CBZs are opened, never written. Unreadable
    artifacts and archives are reported through `warn` and skipped.
    """
    from scripts .language .schema import normalize_research 

    index ={"version":INDEX_VERSION ,
    "generated_at":datetime .now (timezone .utc ).isoformat (timespec ="seconds"),
    "entries":{}}

    for path in sorted (glob .glob (os .path .join (research_dir or "","*.json"))):
        try :
            with open (path ,encoding ="utf-8")as fh :
                data =json .load (fh )
        except (OSError ,json .JSONDecodeError )as exc :
            if warn :
                warn (f"{os .path .basename (path )}: unreadable research artifact ({exc })")
            continue 
        if not isinstance (data ,dict ):
            continue 
        data =normalize_research (data ,warn =None )
        meta =data .get ("metadata")or {}
        if not isinstance (meta ,dict ):
            continue 
        name =str (meta .get ("story_arc")or "").strip ()
        if not name :
            continue 
        known =story_arc_lookup (name )
        entry_id =str (meta .get ("story_arc_id")or "").strip ()
        if known :
            entry_id =known .id 
            display =known .display (str (meta .get ("language")or ""))
            name =display or name 
        elif not entry_id :
            entry_id =slugify (name )
        _add_to_index (index ,entry_id ,name ,str (meta .get ("language")or ""),
        str (meta .get ("story_arc_source")or "").strip (),"research")

    if library_dir and os .path .isdir (library_dir ):
        for root ,_dirs ,files in os .walk (library_dir ):
            for filename in sorted (files ):
                if not filename .lower ().endswith (".cbz"):
                    continue 
                name =_comicinfo_story_arc (os .path .join (root ,filename ))
                if not name :
                    continue 
                known =story_arc_lookup (name ,index )
                entry_id =known .id if known else slugify (name )
                _add_to_index (index ,entry_id ,name ,"","","library")

    return index 


def _comicinfo_mainchar (path :str )->str :
    """`MainCharacterOrTeam` from a CBZ's ComicInfo.xml, or "" when absent."""
    try :
        with zipfile .ZipFile (path )as archive :
            raw =archive .read ("ComicInfo.xml")
    except (KeyError ,OSError ,zipfile .BadZipFile ):
        return ""
    try :
        root =ElementTree .fromstring (raw )
    except ElementTree .ParseError :
        return ""
    node =root .find ("MainCharacterOrTeam")
    return (node .text or "").strip ()if node is not None else ""


def default_codenames_index_path ()->str :
    """Generated codenames index path under the configured DATA_DIR."""
    import config 

    return os .path .join (getattr (config ,"DATA_DIR",""),"vocabulary",
    "codenames.index.json")


def load_codenames_index (path :str ="")->dict :
    """Load the generated codenames index; missing/unreadable is empty."""
    target =path or default_codenames_index_path ()
    try :
        with open (target ,encoding ="utf-8")as fh :
            data =json .load (fh )
    except (OSError ,json .JSONDecodeError ):
        return {"version":INDEX_VERSION ,"entries":{}}
    if not isinstance (data ,dict )or not isinstance (data .get ("entries"),dict ):
        return {"version":INDEX_VERSION ,"entries":{}}
    return data 


def save_codenames_index (index :dict ,path :str ="")->str :
    """Write the generated codenames index, creating its directory."""
    target =path or default_codenames_index_path ()
    os .makedirs (os .path .dirname (target ),exist_ok =True )
    with open (target ,"w",encoding ="utf-8")as fh :
        json .dump (index ,fh ,ensure_ascii =False ,indent =2 ,sort_keys =True )
        fh .write ("\n")
    return target 


def build_codenames_index (library_dir :str ="")->dict :
    """Derive the codenames index from `MainCharacterOrTeam` of library CBZs.

    The library is read-only: CBZs are opened, never written. Each value found
    in `MainCharacterOrTeam` is treated as a known codename candidate. The
    index is additive: entries already present are kept, new ones are added.
    """
    from scripts .language .schema import normalize_research 

    index ={"version":INDEX_VERSION ,
    "generated_at":datetime .now (timezone .utc ).isoformat (timespec ="seconds"),
    "entries":{}}

    if not library_dir or not os .path .isdir (library_dir ):
        return index 

    for root ,_dirs ,files in os .walk (library_dir ):
        for filename in sorted (files ):
            if not filename .lower ().endswith (".cbz"):
                continue 
            raw =_comicinfo_mainchar (os .path .join (root ,filename ))
            if not raw :
                continue 
            for part in raw .split (","):
                name =part .strip ()
                if not name :
                    continue 
                entry_id =fold (name )
                if not entry_id :
                    continue 
                spec =index .setdefault ("entries",{}).setdefault (
                entry_id ,{"name":name ,"count":0 ,"origins":["library"]})
                spec ["count"]=int (spec .get ("count")or 0 )+1 
                if name !=spec .get ("name"):
                    spec ["name"]=name 

    return index 


def default_tags_index_path ()->str :
    """Generated tags index path under the configured DATA_DIR."""
    import config 

    return os .path .join (getattr (config ,"DATA_DIR",""),"vocabulary",
    "tags.index.json")


def load_tags_index (path :str ="")->dict :
    """Load the generated tags index; a missing or unreadable file is empty."""
    empty ={"version":INDEX_VERSION ,"entries":{},"titles":{}}
    target =path or default_tags_index_path ()
    try :
        with open (target ,encoding ="utf-8")as fh :
            data =json .load (fh )
    except (OSError ,json .JSONDecodeError ):
        return empty 
    if not isinstance (data ,dict )or not isinstance (data .get ("entries"),dict ):
        return empty 
    if not isinstance (data .get ("titles"),dict ):
        data ["titles"]={}
    return data 


def _http_url (value )->bool :
    from urllib .parse import urlparse 

    parsed =urlparse (str (value or "").strip ())
    return parsed .scheme in ("http","https")and bool (parsed .netloc )


def _add_tag_to_index (index :dict ,tag :str ,origin :str ,
source :str ="")->None :
    key =normalize_tag (tag )
    if not key :
        return 
    entries =index .setdefault ("entries",{})
    spec =entries .setdefault (
    key ,{"tag":str (tag ).strip (),"count":0 ,"origins":[],"sources":[]}
    )
    spec ["count"]=int (spec .get ("count")or 0 )+1 
    if origin and origin not in spec ["origins"]:
        spec ["origins"].append (origin )
    if source and source not in spec ["sources"]:
        spec ["sources"].append (source )


def _add_title_to_index (index :dict ,title :str )->None :
    key =normalize_tag (title )
    if not key :
        return 
    titles =index .setdefault ("titles",{})
    spec =titles .setdefault (key ,{"title":str (title ).strip (),"count":0 })
    spec ["count"]=int (spec .get ("count")or 0 )+1 


def _comicinfo_tags (path :str )->str :
    """`Tags` from a CBZ's ComicInfo.xml, or "" when absent/unreadable."""
    try :
        with zipfile .ZipFile (path )as archive :
            raw =archive .read ("ComicInfo.xml")
    except (KeyError ,OSError ,zipfile .BadZipFile ):
        return ""
    try :
        root =ElementTree .fromstring (raw )
    except ElementTree .ParseError :
        return ""
    node =root .find ("Tags")
    return (node .text or "").strip ()if node is not None else ""


def build_tags_index (research_dir :str ,library_dir :str ="",
warn =None )->dict :
    """Derive the tags index from research artifacts and the library.

    `entries` collects every accepted tag (normalized key) with its display
    value, count, origins and declared `sources.tags` URLs; `titles` collects
    the issue titles. The library is read-only.
    """
    from scripts .language .schema import normalize_research 

    index ={"version":INDEX_VERSION ,
    "generated_at":datetime .now (timezone .utc ).isoformat (timespec ="seconds"),
    "entries":{},"titles":{}}

    for path in sorted (glob .glob (os .path .join (research_dir or "","*.json"))):
        try :
            with open (path ,encoding ="utf-8")as fh :
                data =json .load (fh )
        except (OSError ,json .JSONDecodeError )as exc :
            if warn :
                warn (f"{os .path .basename (path )}: unreadable research artifact ({exc })")
            continue 
        if not isinstance (data ,dict ):
            continue 
        data =normalize_research (data ,warn =None )
        meta =data .get ("metadata")or {}
        if not isinstance (meta ,dict ):
            continue 
        sources =data .get ("sources")or {}
        declared :dict ={}
        if isinstance (sources ,dict )and isinstance (sources .get ("tags"),list ):
            for item in sources ["tags"]:
                if not isinstance (item ,dict ):
                    continue 
                tag =item .get ("tag")
                url =item .get ("url")
                if isinstance (tag ,str )and tag .strip ()and _http_url (url ):
                    declared .setdefault (normalize_tag (tag ),str (url ).strip ())
        title =str (meta .get ("title")or "").strip ()
        _add_title_to_index (index ,title )
        for tag in str (meta .get ("tags")or "").split (","):
            tag =tag .strip ()
            if tag :
                _add_tag_to_index (index ,tag ,"research",
                declared .get (normalize_tag (tag ),""))

    if library_dir and os .path .isdir (library_dir ):
        for root ,_dirs ,files in os .walk (library_dir ):
            for filename in sorted (files ):
                if not filename .lower ().endswith (".cbz"):
                    continue 
                tags =_comicinfo_tags (os .path .join (root ,filename ))
                for tag in tags .split (","):
                    tag =tag .strip ()
                    if tag :
                        _add_tag_to_index (index ,tag ,"library")

    return index 


def near_matches (value :str ,index :dict |None =None ,limit :int =3 ,
pack_id :str |None =None )->list :
    """Closest known story-arc names for a candidate (ID, name, ratio)."""
    text =normalize (value )
    if not text :
        return []
    candidates :dict ={}
    for entry in load_story_arc_aliases (pack_id ).values ():
        for name in entry .names .values ():
            candidates .setdefault (name ,entry .id )
        for alias in entry .aliases :
            candidates .setdefault (alias ,entry .id )
    if index :
        for entry_id ,spec in (index .get ("entries")or {}).items ():
            for values in (spec .get ("names")or {}).values ():
                if isinstance (values ,list ):
                    for name in values :
                        candidates .setdefault (str (name ),entry_id )
    folded =text .casefold ()
    scored =[]
    for name ,entry_id in candidates .items ():
        if name .casefold ()==folded :
            continue 
        ratio =difflib .SequenceMatcher (None ,folded ,name .casefold ()).ratio ()
        if ratio >=NEAR_MATCH_RATIO :
            scored .append ((entry_id ,name ,ratio ))
    scored .sort (key =lambda item :(-item [2 ],item [0 ],item [1 ]))
    return scored [:limit ]


def validate_data_files (languages :tuple ,pack_id :str |None =None )->list [str ]:
    """Completeness errors for one taxonomy pack's manifest and vocabularies.

    Every entry needs a name (or an explicit `null`) for every supported
    language. `null` means "no localized name verified"; the display falls back
    to English and then to the stable ID, never to another language.
    """
    pack =load_pack (pack_id )
    errors :list [str ]=[]
    for filename ,entries in (
    (pack .series_groups_file ,load_series_groups (pack .id )),
    (pack .story_arc_aliases_file ,load_story_arc_aliases (pack .id )),
    ):
        path =os .path .join (pack .root ,filename )
        raw =_read_json (path )
        for entry_id in entries :
            names =raw .get (entry_id ,{}).get ("names")or {}
            for tag in languages :
                if tag not in names :
                    errors .append (
                    f"{os .path .relpath (path )}: entry {entry_id !r } has no "
                    f"{tag !r } name (use null when no localized name is verified)"
                    )
    return errors 


def _emit (payload )->None :
    print (json .dumps (payload ,ensure_ascii =False ,indent =2 ))


def cmd_lookup (args )->int :
    vlog =get_logger ()
    vlog .step (f"vocabulary lookup {args .name !r } pack={args .pack }",console =False )
    entry =story_arc_lookup (args .name ,pack_id =args .pack )
    index :dict ={"version":INDEX_VERSION ,"entries":{}}
    if entry is None :
        try :
            index =load_index (args .index )
        except Exception :
            index ={"version":INDEX_VERSION ,"entries":{}}
        entry =story_arc_lookup (args .name ,index ,args .pack )
    if entry is None :
        vlog .warn (f"story arc not found: {args .name !r }",console =False )
        _emit ({"known":False ,"id":None ,"name":args .name ,
        "slug":slugify (args .name ),
        "suggestions":[name for _id ,name ,_ratio in 
        near_matches (args .name ,index ,
        pack_id =args .pack )]})
        return 1 
    vlog .ok (f"story arc resolved: {entry .id }",console =False )
    _emit ({"known":True ,"id":entry .id ,"name":entry .display (args .language ),
    "names":entry .names ,"aliases":list (entry .aliases ),
    "suggestions":[]})
    return 0 


def cmd_eras (args )->int :
    raw =_read_json (series_groups_path (args .pack ))
    _emit ([
    {"id":entry .id ,"name":entry .display (args .language ),"names":entry .names ,
    "aliases":list (entry .aliases ),"period":raw .get (entry .id ,{}).get ("period","")}
    for entry in load_series_groups (args .pack ).values ()
    ])
    return 0 


def cmd_index (args )->int :
    import config 
    from scripts .util import config_compat 

    vlog =get_logger ()
    vlog .step ("vocabulary index: building story arc, tags and codenames indexes",
    console =False )
    research_dir =config_compat .cache_research ()
    library_dir =getattr (config ,"LIBRARY_DIR","")
    warn =lambda message :print (f"[WARN] {message }",file =sys .stderr )
    index =build_index (research_dir ,library_dir ,warn =warn )
    path =save_index (index ,args .index )
    tags_index =build_tags_index (research_dir ,library_dir ,warn =warn )
    tags_path =save_index (tags_index ,
    getattr (args ,"tags_index","")or default_tags_index_path ())
    codenames_index =build_codenames_index (library_dir )
    codenames_path =save_codenames_index (codenames_index ,
    getattr (args ,"codenames_index","")
    or default_codenames_index_path ())
    vlog .ok (f"indexes written: {len (index ['entries'])} arc(s), "
    f"{len (tags_index ['entries'])} tag(s), "
    f"{len (codenames_index ['entries'])} codename(s)",console =False )
    print (f"{len (index ['entries'])} story arc(s) indexed in {path }")
    print (f"{len (tags_index ['entries'])} tag(s) indexed in {tags_path }")
    print (f"{len (codenames_index ['entries'])} codename(s) indexed in {codenames_path }")
    return 0 


def cmd_add (args )->int :
    vlog =get_logger ()
    path =args .file or story_arc_aliases_path (args .pack )
    vlog .step (f"vocabulary add id={args .id or args .id_opt !r } file={path }",console =False )
    data =_read_json (path )
    entry_id =slugify (args .id )if args .id else ""
    if not entry_id :
        print ("vocabulary add: --id is required",file =sys .stderr )
        return 1 
    if not args .name and entry_id not in data :
        print ("vocabulary add: --name LANG=VALUE is required for a new entry",
        file =sys .stderr )
        return 1 
    spec =data .setdefault (entry_id ,{"names":{},"aliases":[]})
    for item in args .name or []:
        if "="not in item :
            print (f"vocabulary add: --name expects LANG=VALUE, got {item !r }",
            file =sys .stderr )
            return 1 
        tag ,value =item .split ("=",1 )
        spec .setdefault ("names",{})[tag ]=value 
    for alias in args .alias or []:
        spec .setdefault ("aliases",[])
        if alias not in spec ["aliases"]:
            spec ["aliases"].append (alias )
    with open (path ,"w",encoding ="utf-8")as fh :
        json .dump (data ,fh ,ensure_ascii =False ,indent =2 ,sort_keys =True )
        fh .write ("\n")
    clear_caches ()
    vlog .ok (f"vocabulary entry written: {entry_id }",console =False )
    print (f"{entry_id } written to {os .path .relpath (path )}")
    return 0 


def cmd_packs (args )->int :
    _emit ([
    {"id":pack .id ,"names":pack .names ,"path":pack .root }
    for pack in (load_pack (pack_id )for pack_id in available_packs ())
    ])
    return 0 


def cmd_check (args )->int :
    from scripts .util import config_compat 

    vlog =get_logger ()
    vlog .step (f"vocabulary check pack={args .pack }",console =False )
    errors =validate_data_files (config_compat .supported_languages (),args .pack )
    if errors :
        vlog .error (f"taxonomy check failed: {len (errors )} error(s)",console =False )
    else :
        vlog .ok ("taxonomy check passed",console =False )
    for error in errors :
        print (f"[ERROR] {error }",file =sys .stderr )
    if errors :
        return 1 
    pack =load_pack (args .pack )
    print (f"taxonomy OK ({pack .id }: {len (load_series_groups (pack .id ))} eras, "
    f"{len (load_story_arc_aliases (pack .id ))} known story arcs, "
    f"{len (pack .imprints )} imprints, "
    f"{len (pack .nuclei_without_character )} nuclei)")
    return 0 


def main ()->int :
    parser =argparse .ArgumentParser (
    description ="Taxonomy packs: closed eras and an open story-arc vocabulary."
    )
    sub =parser .add_subparsers (dest ="command",required =True )

    p_packs =sub .add_parser ("packs",help ="List the discoverable taxonomy packs")
    p_packs .set_defaults (func =cmd_packs )

    p_lookup =sub .add_parser ("lookup",help ="Resolve a story-arc name, alias or ID")
    p_lookup .add_argument ("name")
    p_lookup .add_argument ("--language",default ="",help ="Display language (default: LIBRARY_LANGUAGE)")
    p_lookup .add_argument ("--index",default ="",help ="Generated index path")
    p_lookup .add_argument ("--pack",default =DEFAULT_TAXONOMY ,help ="Taxonomy pack (default: dc)")
    p_lookup .set_defaults (func =cmd_lookup )

    p_eras =sub .add_parser ("eras",help ="Print the closed era vocabulary")
    p_eras .add_argument ("--language",default ="",help ="Display language (default: LIBRARY_LANGUAGE)")
    p_eras .add_argument ("--pack",default =DEFAULT_TAXONOMY ,help ="Taxonomy pack (default: dc)")
    p_eras .set_defaults (func =cmd_eras )

    p_index =sub .add_parser ("index",help ="Rebuild the derived story-arc and tags indexes")
    p_index .add_argument ("--index",default ="",help ="Story-arc index path (default: DATA_DIR/vocabulary)")
    p_index .add_argument ("--tags-index",default ="",help ="Tags index path (default: DATA_DIR/vocabulary)")
    p_index .set_defaults (func =cmd_index )

    p_add =sub .add_parser ("add",help ="Add or extend an entry in the alias overlay")
    p_add .add_argument ("id",nargs ="?",default ="")
    p_add .add_argument ("--id",dest ="id_opt",default ="")
    p_add .add_argument ("--name",action ="append",metavar ="LANG=VALUE")
    p_add .add_argument ("--alias",action ="append")
    p_add .add_argument ("--file",default ="",help ="Overlay path (default: tracked file)")
    p_add .add_argument ("--pack",default =DEFAULT_TAXONOMY ,help ="Taxonomy pack (default: dc)")
    p_add .set_defaults (func =cmd_add )

    p_check =sub .add_parser ("check",help ="Validate the taxonomy pack")
    p_check .add_argument ("--pack",default =DEFAULT_TAXONOMY ,help ="Taxonomy pack (default: dc)")
    p_check .set_defaults (func =cmd_check )

    args =parser .parse_args ()
    vlog =get_logger ()
    vlog .step (f"vocabulary command={args .command }",console =False )
    if getattr (args ,"id_opt",""):
        args .id =args .id_opt 
    if getattr (args ,"language","")=="":
        try :
            from scripts .util import config_compat 

            args .language =config_compat .library_language ()
        except Exception :
            args .language ="en-US"
    try :
        rc =args .func (args )
        vlog .ok (f"vocabulary {args .command } exit={rc }",console =False )
        return rc 
    except VocabularyError as exc :
        vlog .error (str (exc ),console =False )
        print (f"[ERROR] {exc }",file =sys .stderr )
        return 1 


if __name__ =="__main__":
    sys .exit (main ())
