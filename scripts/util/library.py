"""library.py — Read-only helpers over the library ON DISK (the only source of truth).

Nothing here is cached between runs and nothing is written: audits re-walk the folders,
so they can never disagree with what is really there.
"""

import os 
import re 

NUM_RE =re .compile (r"#\s*(\d+(?:\.\d+)?)\s*$")
VOLUME_RE =re .compile (r"\bVolume\s+(\d+)\b",re .I )
ANNUAL_RE =re .compile (r"\bAnua?l\b|\bAnnual\b",re .I )
SKIP_DIRS ={"_oneshots"}


def library_root (cli_lib :str |None =None )->str :
    if cli_lib :
        return os .path .abspath (cli_lib )
    import config 
    return config .LIBRARY_DIR 


def parse_name (filename :str )->dict :
    """'Asa Noturna Annual #002.cbz' -> {kind:'annual', number:2, raw:'002', width:3}.

    kind: issue | annual | volume | other.  `Volume N` files count as issue N for gap
    purposes (Panini monthlies are released as volumes of the same numbering).
    """
    stem =os .path .splitext (filename )[0 ]
    stem =re .sub (r"\s*\(\d{4}(?:-\d{0,4})?\)\s*$","",stem )
    kind ="annual"if ANNUAL_RE .search (stem )else "issue"
    m =NUM_RE .search (stem )
    if m :
        raw =m .group (1 )
        whole =raw .split (".")[0 ]
        number =int (whole )if "."not in raw else None 
        return {"kind":kind ,"number":number ,"raw":raw ,"width":len (whole ),"decimal":"."in raw }
    v =VOLUME_RE .search (stem )
    if v and kind =="issue":
        return {"kind":"volume","number":int (v .group (1 )),"raw":v .group (1 ),"width":0 ,"decimal":False }
    return {"kind":"other","number":None ,"raw":"","width":0 ,"decimal":False }


def compress (numbers )->str :
    """[4,5,6,9,12,13] -> '4-6, 9, 12-13'."""
    nums =sorted (set (numbers ))
    out ,i =[],0 
    while i <len (nums ):
        j =i 
        while j +1 <len (nums )and nums [j +1 ]==nums [j ]+1 :
            j +=1 
        out .append (str (nums [i ])if i ==j else f"{nums [i ]}-{nums [j ]}")
        i =j +1 
    return ", ".join (out )


def parse_ranges (spec :str )->set :
    """'70-77, 110' -> {70..77, 110}."""
    out =set ()
    for part in re .split (r"[,\s]+",spec .strip ()):
        if not part :
            continue 
        a ,_ ,b =part .partition ("-")
        out .update (range (int (a ),int (b or a )+1 ))
    return out 


def iter_series (root :str ):
    """Yield (relpath, abspath, [cbz filenames], [other filenames]) for each series folder.

    A series folder is any directory that directly holds .cbz files. `_oneshots`
    folders are yielded with relpath ending in '_oneshots' (callers decide what to do).
    """
    for dirpath ,dirnames ,filenames in os .walk (root ):
        dirnames .sort ()
        cbz =sorted (f for f in filenames if f .lower ().endswith (".cbz"))
        other =sorted (f for f in filenames if not f .lower ().endswith (".cbz"))
        if cbz or any (f =="series.json"for f in filenames ):
            yield os .path .relpath (dirpath ,root ),dirpath ,cbz ,other 
