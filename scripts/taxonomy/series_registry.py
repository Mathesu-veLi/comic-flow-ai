"""
series_registry.py — canonical series identity across languages.

The registry is local, untracked state at `DATA_DIR/series/index.json`
(docs/architecture/language-and-schema.md, section 4). It never writes to the
library: `sync` only reads folder names and `series.json` files, and the
pipeline only adds a record after a CBZ has landed in its destination folder.

A record keeps a stable ID, the canonical display language, the original
published name and every verified published name. `display_name()` is the value
the router writes to `Series` and the folder name; changing `LIBRARY_LANGUAGE`
never renames an existing folder.

CLI:
    python3 scripts/series_registry.py list
    python3 scripts/series_registry.py show <name-or-id>
    python3 scripts/series_registry.py lookup <name> [--volume YYYY]
    python3 scripts/series_registry.py sync [--apply]
    python3 scripts/series_registry.py add-name <id> <language> <name>
"""

import argparse 
import hashlib 
import json 
import os 
import re 
import sys 
import unicodedata 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))

import config 
from scripts .util import config_compat 
from scripts .locales import locales 
from scripts .util .logger import get_logger 

INDEX_VERSION =1 
YEAR_SUFFIX_RE =re .compile (r"\s*\((\d{4})(?:-(\d{0,4}))?\)\s*$")


class SeriesRegistryError (RuntimeError ):
    """The registry file is missing, unreadable or malformed."""


def index_path ()->str :
    """Absolute path of the local series registry."""
    return os .path .join (config .DATA_DIR ,"series","index.json")


def empty_index ()->dict :
    return {"version":INDEX_VERSION ,"series":{}}


def load_index (strict :bool =True )->dict :
    """Load the registry; a missing file is an empty registry.

    A malformed file raises `SeriesRegistryError` when `strict` is true. Callers
    on the conversion path use `strict=False` so a corrupt local index cannot
    block a batch; the CLI uses the default and reports the problem.
    """
    path =index_path ()
    try :
        with open (path ,encoding ="utf-8")as fh :
            data =json .load (fh )
    except FileNotFoundError :
        return empty_index ()
    except (OSError ,json .JSONDecodeError )as exc :
        if strict :
            raise SeriesRegistryError (f"unreadable series registry: {path } ({exc })")from exc 
        return empty_index ()
    if not isinstance (data ,dict )or not isinstance (data .get ("series"),dict ):
        if strict :
            raise SeriesRegistryError (
            f"series registry must be an object with a 'series' object: {path }"
            )
        return empty_index ()
    data .setdefault ("version",INDEX_VERSION )
    return data 


def save_index (index :dict )->None :
    """Write the registry atomically; the directory is local state."""
    path =index_path ()
    os .makedirs (os .path .dirname (path ),exist_ok =True )
    tmp =f"{path }.tmp"
    with open (tmp ,"w",encoding ="utf-8")as fh :
        json .dump (index ,fh ,ensure_ascii =False ,indent =2 ,sort_keys =True )
        fh .write ("\n")
    os .replace (tmp ,path )


def normalize (value :str )->str :
    """Canonical comparison form: NFC, single spaces, trimmed."""
    return " ".join (unicodedata .normalize ("NFC",str (value or "")).split ())


def fold (value :str )->str :
    """Case-insensitive comparison form."""
    return normalize (value ).casefold ()


def _slug (value :str )->str :
    """ASCII slug for a stable ID; non-Latin names get a deterministic suffix."""
    text =unicodedata .normalize ("NFKD",normalize (value ))
    text ="".join (char for char in text if not unicodedata .combining (char ))
    text =text .casefold ()
    text =re .sub (r"['’`]","",text )
    text =re .sub (r"[^a-z0-9]+","_",text ).strip ("_")
    if text :
        return text 
    digest =hashlib .sha1 (normalize (value ).encode ("utf-8")).hexdigest ()[:8 ]
    return f"series_{digest }"


def make_id (original_name :str ,volume :str ="")->str :
    """Stable ID `<slug(original_name)>-<volume year>` (year omitted when unknown)."""
    base =_slug (original_name )
    year =str (volume or "").strip ()
    return f"{base }-{year }"if year .isdigit ()else base 


def _unique_id (index :dict ,candidate :str )->str :
    if candidate not in index ["series"]:
        return candidate 
    number =2 
    while f"{candidate }-{number }"in index ["series"]:
        number +=1 
    return f"{candidate }-{number }"


def record_names (record :dict )->list [str ]:
    """Every name the record is known by, canonical spelling first."""
    names =record .get ("names")if isinstance (record .get ("names"),dict )else {}
    out :list [str ]=[]
    for value in names .values ():
        if value and value not in out :
            out .append (str (value ))
    original =record .get ("original_name")
    if original and original not in out :
        out .append (str (original ))
    return out 


def display_name (record :dict |None )->str :
    """Name written to `Series`, `AlternateSeries` and a new folder."""
    if not record :
        return ""
    names =record .get ("names")if isinstance (record .get ("names"),dict )else {}
    canonical =record .get ("canonical_language")or ""
    return str (names .get (canonical )or record .get ("original_name")or "")


def find (index :dict ,name :str ,volume :str ="")->dict |None :
    """Record for `name` (and `volume` when given), or None when ambiguous."""
    text =normalize (name )
    if not text :
        return None 
    folded =text .casefold ()
    if text in index ["series"]:
        return index ["series"][text ]
    matches =[
    record for record in index ["series"].values ()
    if any (folded ==fold (candidate )for candidate in record_names (record ))
    ]
    year =str (volume or "").strip ()
    if year :
        exact =[r for r in matches if str (r .get ("volume")or "")==year ]
        if exact :
            return exact [0 ]


        unknown =[r for r in matches if not str (r .get ("volume")or "").strip ()]
        if len (unknown )==1 :
            return unknown [0 ]

        return None 
    return matches [0 ]if len (matches )==1 else None 


def lookup (name :str ,volume :str ="")->dict |None :
    """Read-only lookup by name and optional volume."""
    return find (load_index (),name ,volume )


def lookup_for (meta :dict ,strict :bool =False )->dict |None :
    """Read-only lookup for a research artifact's `metadata` object."""
    series =normalize (meta .get ("series")if isinstance (meta ,dict )else "")
    if not series :
        return None 
    return find (load_index (strict =strict ),series ,str (meta .get ("volume")or ""))


def canonicalize_metadata (meta :dict ,strict :bool =False )->dict :
    """Return `meta` with `series`/`alternate_series` set to display names.

    Read-only: the registry is only read. A name with no unambiguous record is
    left untouched, so an unknown series still uses the researched name.
    """
    if not isinstance (meta ,dict ):
        return meta 
    result =dict (meta )
    record =lookup_for (result ,strict =strict )
    name =display_name (record )
    if name :
        result ["series"]=name 
    alternate =normalize (result .get ("alternate_series")or "")
    if alternate :
        alternate_name =display_name (find (load_index (strict =strict ),alternate ))
        if alternate_name :
            result ["alternate_series"]=alternate_name 
    return result 


def relative_folder (folder :str )->str :
    """Library-relative POSIX path for `folder`, or "" when outside the library."""
    library =getattr (config ,"LIBRARY_DIR","")
    if not library or not folder :
        return ""
    folder =os .path .abspath (folder )
    library =os .path .abspath (library )
    if folder !=library and not folder .startswith (library +os .sep ):
        return ""
    relative =os .path .relpath (folder ,library ).replace (os .sep ,"/")
    return ""if relative =="."else relative 


def existing_folder (record :dict |None )->str :
    """First stored folder that still exists on disk, as an absolute path."""
    if not record :
        return ""
    library =getattr (config ,"LIBRARY_DIR","")
    for relative in record .get ("folders")or ():
        path =os .path .join (library ,*str (relative ).split ("/"))
        if os .path .isdir (path ):
            return path 
    return ""


def _add_folder (record :dict ,folder :str )->bool :
    relative =relative_folder (folder )
    if not relative :
        return False 
    folders =record .setdefault ("folders",[])
    if relative not in folders :
        folders .append (relative )
        return True 
    return False 


def ensure_record (index :dict ,meta :dict ,folder :str ="")->dict |None :
    """Register the artifact's series in `index`; return the record.

    A new record uses the library language and the artifact's `series` as the
    name. An existing record is matched by name and volume; a different volume
    is a different series. The folder is recorded only when it is inside
    `LIBRARY_DIR`.
    """
    if not isinstance (meta ,dict ):
        return None 
    series =normalize (meta .get ("series")or "")
    if not series :
        return None 
    library =config_compat .library_language ()
    volume =str (meta .get ("volume")or "").strip ()
    record =find (index ,series ,volume )
    if record is None :
        record_id =_unique_id (index ,make_id (series ,volume ))
        record ={
        "id":record_id ,
        "canonical_language":library ,
        "original_language":library ,
        "original_name":series ,
        "names":{library :series },
        "volume":volume ,
        }
        index ["series"][record_id ]=record 
    else :
        names =record .setdefault ("names",{})


        if series not in record_names (record ):
            names .setdefault (library ,series )
        if not record .get ("volume")and volume :
            record ["volume"]=volume 
    _add_folder (record ,folder )
    return record 


def register (meta :dict ,folder :str ="")->dict |None :
    """Persist the artifact's series in the local registry.

    A malformed index raises `SeriesRegistryError` instead of being silently
    replaced; the caller decides whether that is fatal.
    """
    index =load_index ()
    before =json .dumps (index ,sort_keys =True )
    record =ensure_record (index ,meta ,folder )
    if record is not None and json .dumps (index ,sort_keys =True )!=before :
        save_index (index )
    return record 


def add_name (record_id :str ,language :str ,name :str )->dict :
    """Add a verified published name to an existing record."""
    index =load_index ()
    record =index ["series"].get (record_id )
    if record is None :
        raise SeriesRegistryError (f"unknown series ID: {record_id }")
    tag =locales .load_locale (language )["language"]
    value =normalize (name )
    if not value :
        raise SeriesRegistryError ("a series name cannot be empty")
    record .setdefault ("names",{})[tag ]=value 
    save_index (index )
    return record 


def _folder_volume (folder :str )->str :
    match =YEAR_SUFFIX_RE .search (os .path .basename (os .path .normpath (folder )))
    return match .group (1 )if match else ""


def _folder_base (folder :str )->str :
    base =os .path .basename (os .path .normpath (folder ))
    return YEAR_SUFFIX_RE .sub ("",base ).strip ()


def _adopt_folder_language (record :dict ,folder_base :str ,library :str )->None :
    """Set `canonical_language` from the folder name (contract section 4).

    Used the first time an existing folder is registered: when the folder name
    matches a published name for a supported language, that language becomes
    canonical (LIBRARY_LANGUAGE wins a tie).
    """
    names =record .get ("names")if isinstance (record .get ("names"),dict )else {}
    matches =[
    tag for tag ,value in names .items ()
    if _safe_fs_name (normalize (value ))==folder_base 
    ]
    if not matches :
        return 
    record ["canonical_language"]=library if library in matches else matches [0 ]


def _series_json_meta (folder :str )->dict :
    path =os .path .join (folder ,"series.json")
    try :
        with open (path ,encoding ="utf-8")as fh :
            data =json .load (fh )
    except (OSError ,json .JSONDecodeError ):
        return {}
    meta =data .get ("metadata")if isinstance (data ,dict )else None 
    return meta if isinstance (meta ,dict )else {}


def sync (apply :bool =False )->tuple [list ,list ,dict ]:
    """Register every series folder on disk; read-only unless `apply`.

    Returns `(plans, problems, index)`. A plan is `(relative_folder, action)`
    with action `add`, `update` or `unchanged`; problems are unreadable folders
    or names. The library is never written.
    """
    from scripts .util import library 

    index =load_index ()
    plans :list =[]
    problems :list =[]
    library_root =getattr (config ,"LIBRARY_DIR","")
    if not library_root or not os .path .isdir (library_root ):
        return plans ,problems ,index 
    library_language =config_compat .library_language ()
    log =get_logger ()
    log .step (f"series_registry sync (apply={apply }) in {library_root }",console =False )
    folders =0 
    for relative ,absolute ,_cbz ,_other in library .iter_series (library_root ):
        folders +=1 
        if folders %250 ==0 :
            log .note (f"checked {folders } folder(s)...")
        parts =relative .split (os .sep )
        if parts [-1 ].startswith ("_")or "_oneshots"in parts :
            continue 
        base =_folder_base (absolute )
        if not base :
            problems .append (f"{relative }: cannot derive a series name")
            continue 
        meta =_series_json_meta (absolute )


        name =str (meta .get ("name")or "").strip ()or base 
        if _safe_fs_name (name )!=base :
            name =base 
        volume =str (meta .get ("volume")or meta .get ("year")or "").strip ()
        if not volume :
            volume =_folder_volume (absolute )
        before =find (index ,name ,volume )
        relative_posix =relative .replace (os .sep ,"/")
        already =before is not None and relative_posix in (before .get ("folders")or [])
        record =ensure_record (index ,{
        "series":name ,"volume":volume ,
        "language":library_language ,
        },absolute )
        if record is None :
            problems .append (f"{relative }: cannot register the series")
            continue 
        if before is not None and not already :
            _adopt_folder_language (record ,base ,library_language )
        if before is None :
            action ="add"
        elif already :
            action ="unchanged"
        else :
            action ="update"
        plans .append ((relative ,action ))
    if apply and any (action !="unchanged"for _relative ,action in plans ):
        save_index (index )
    log .ok (f"series_registry sync done: {folders } folder(s), "
    f"{len (plans )} plan(s), {len (problems )} problem(s)",console =False )
    return plans ,problems ,index 


def _safe_fs_name (name :str )->str :
    """Same filesystem mapping as the router: ':' becomes ' - ' on disk."""
    return name .replace (": "," - ").replace (":","-")


def cmd_list (_args )->int :
    get_logger ().step ("series_registry list",console =False )
    index =load_index ()
    for record in sorted (index ["series"].values (),key =lambda r :display_name (r ).casefold ()):
        print (
        f"{record ['id']}\t{display_name (record )}\t"
        f"{record .get ('canonical_language','')}\t"
        f"{len (record .get ('names')or {})} name(s)"
        )
    return 0 


def cmd_show (args )->int :
    get_logger ().step (f"series_registry show {args .record }",console =False )
    index =load_index ()
    record =index ["series"].get (args .record )or find (index ,args .record )
    if record is None :
        print (f"ERROR: unknown series: {args .record }",file =sys .stderr )
        return 1 
    print (json .dumps (record ,ensure_ascii =False ,indent =2 ,sort_keys =True ))
    return 0 


def cmd_lookup (args )->int :
    get_logger ().step (f"series_registry lookup {args .name !r } volume={args .volume or '-'}",
    console =False )
    record =lookup (args .name ,args .volume )
    if record is None :
        print ("NOT_FOUND")
        return 1 
    print (json .dumps (record ,ensure_ascii =False ,indent =2 ,sort_keys =True ))
    return 0 


def cmd_sync (args )->int :
    log =get_logger ()
    log .step (f"series_registry sync command (apply={args .apply })",console =False )
    plans ,problems ,_index =sync (apply =args .apply )
    for relative ,action in plans :
        print (f"{'OK  'if args .apply else 'DRY '} {action :<6} {relative }")
    for problem in problems :
        print (f"[WARN] {problem }",file =sys .stderr )
    added =sum (1 for _relative ,action in plans if action =="add")
    updated =sum (1 for _relative ,action in plans if action =="update")
    unchanged =len (plans )-added -updated 
    suffix =""if args .apply else " (dry run; use --apply)"
    print (
    f"series sync: {len (plans )} folder(s), {added } new, {updated } updated, "
    f"{unchanged } unchanged{suffix }"
    )
    return 1 if problems else 0 


def cmd_add_name (args )->int :
    log =get_logger ()
    log .step (f"series_registry add-name {args .record } {args .language }",console =False )
    try :
        record =add_name (args .record ,args .language ,args .name )
    except (SeriesRegistryError ,config_compat .ConfigError ,locales .LocaleError )as exc :
        print (f"ERROR: {exc }",file =sys .stderr )
        return 1 
    print (json .dumps (record ,ensure_ascii =False ,indent =2 ,sort_keys =True ))
    return 0 


def main ()->int :
    parser =argparse .ArgumentParser (description ="Canonical series registry.")
    sub =parser .add_subparsers (dest ="command",required =True )

    p_list =sub .add_parser ("list",help ="List every registered series")
    p_list .set_defaults (func =cmd_list )

    p_show =sub .add_parser ("show",help ="Show one record by ID or name")
    p_show .add_argument ("record")
    p_show .set_defaults (func =cmd_show )

    p_lookup =sub .add_parser ("lookup",help ="Find a record by name")
    p_lookup .add_argument ("name")
    p_lookup .add_argument ("--volume",default ="")
    p_lookup .set_defaults (func =cmd_lookup )

    p_sync =sub .add_parser ("sync",help ="Register series folders found on disk")
    p_sync .add_argument ("--apply",action ="store_true")
    p_sync .set_defaults (func =cmd_sync )

    p_add =sub .add_parser ("add-name",help ="Add a verified published name to a record")
    p_add .add_argument ("record")
    p_add .add_argument ("language")
    p_add .add_argument ("name")
    p_add .set_defaults (func =cmd_add_name )

    args =parser .parse_args ()
    log =get_logger ()
    log .step (f"series_registry command={args .command }",console =False )
    try :
        rc =args .func (args )
        log .ok (f"series_registry {args .command } exit={rc }",console =False )
        return rc 
    except (SeriesRegistryError ,config_compat .ConfigError ,locales .LocaleError )as exc :
        print (f"ERROR: {exc }",file =sys .stderr )
        return 1 


if __name__ =="__main__":
    sys .exit (main ())
