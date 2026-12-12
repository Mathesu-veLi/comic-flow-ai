"""order_disk.py — Match reading-order items against the library ON DISK (read-only).

The index is rebuilt on every run from the CBZ files (ComicInfo.xml, falling back to the
folder/file names), so it can never disagree with the disk. Nothing is cached or written.
"""

import os 
import re 
import sys 
import zipfile 
import xml .etree .ElementTree as ET 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .util import library as bib 
from scripts .routing .order_graph import unit_editions ,ref_items ,norm 

YEAR_SUFFIX =re .compile (r"\s*\((\d{4})(?:-\d{0,4})?\)\s*$")
NUM_OK =re .compile (r"^\d+(?:\.\d+)?$")


def number_key (raw :str ,annual :bool )->str :
    """'035' -> 'n:35'; '0.5' -> 'n:0.5'; annual -> 'a:2'. Empty when unusable."""
    raw =(raw or "").strip ()
    m =re .search (r"\d+(?:\.\d+)?",raw )
    if not m or not NUM_OK .match (m .group (0 )):
        return ""
    val =m .group (0 )
    val =val if "."in val else (val .lstrip ("0")or "0")
    return f"{'a'if annual else 'n'}:{val }"


def read_comicinfo (path :str )->dict :
    """Lower-cased ComicInfo fields (Series, Number, Volume, Format, Title, Year, Characters, StoryArc)."""
    try :
        with zipfile .ZipFile (path )as zf :
            name =next ((n for n in zf .namelist ()if n .lower ()=="comicinfo.xml"),None )
            if not name :
                return {}
            root =ET .fromstring (zf .read (name ))
    except (OSError ,zipfile .BadZipFile ,ET .ParseError ,KeyError ):
        return {}
    return {child .tag .lower ():(child .text or "").strip ()for child in root }


def _csv (value :str )->list :
    return [p .strip ()for p in (value or "").split (",")if p .strip ()]


def _input (abspath :str ,rel :str ,folder_rel :str )->dict :
    info =read_comicinfo (abspath )
    fname =os .path .basename (abspath )
    stem =os .path .splitext (fname )[0 ]
    folder =os .path .basename (folder_rel )
    annual =info .get ("format","").lower ()=="annual"or bool (bib .ANNUAL_RE .search (stem ))
    p =bib .parse_name (fname )
    key =number_key (info .get ("number",""),annual )
    if not key and p ["raw"]:
        key =number_key (p ["raw"],annual )
    ym =YEAR_SUFFIX .search (stem )
    folder_series =""if folder =="_oneshots"else YEAR_SUFFIX .sub ("",folder )
    from_file =bib .NUM_RE .sub ("",YEAR_SUFFIX .sub ("",stem )).strip ()if p ["raw"]else ""
    series ={norm (x )for x in (info .get ("series",""),folder_series ,from_file )if x }
    folder_year =YEAR_SUFFIX .search (folder )
    year_info =info .get ("year","")
    month_info =info .get ("month","").zfill (2 )
    if re .fullmatch (r"\d{4}",year_info ):
        date =f"{year_info }-{month_info }"if re .fullmatch (r"(0[1-9]|1[0-2])",month_info )else year_info 
    else :
        date =(ym .group (1 )if ym else "")or (folder_year .group (1 )if folder_year else "")
    return {
    "date":date ,
    "path":abspath ,"rel":rel .replace (os .sep ,"/"),"series":series ,"number_key":key ,
    "volume":info .get ("volume")or (folder_year .group (1 )if folder_year else ""),
    "title":norm (info .get ("title","")),"stem":norm (YEAR_SUFFIX .sub ("",stem )),
    "years":{y for y in (info .get ("year",""),ym .group (1 )if ym else "")if y },
    "characters":_csv (info .get ("characters","")),"storyarc":_csv (info .get ("storyarc","")),
    "format":info .get ("format",""),
    }


class Indice :
    def __init__ (self ,entries :list ):
        self .entries =entries 
        self .by_number :dict ={}
        self .by_work :dict ={}
        for e in entries :
            for s in e ["series"]:
                if e ["number_key"]:
                    self .by_number .setdefault ((s ,e ["number_key"]),[]).append (e )
            for key in {e ["stem"],e ["title"],*e ["series"]}:
                if key :
                    self .by_work .setdefault (key ,[]).append (e )

    def match (self ,item :dict ):
        """First matching entry for an item (issue or work), or None."""
        if item ["type"]=="work":
            cands =self .by_work .get (norm (item ["work"]),[])
            if item .get ("year"):
                cands =[e for e in cands if str (item ["year"])in e ["years"]]
            return cands [0 ]if cands else None 
        key =f"{'a'if item ['annual']else 'n'}:{item ['number']}"
        cands =self .by_number .get ((norm (item ["series"]),key ),[])
        if item .get ("volume"):
            cands =[e for e in cands if not e ["volume"]or e ["volume"]==str (item ["volume"])]
        return cands [0 ]if cands else None 


def index (root :str )->Indice :
    entries =[]
    for rel ,abspath ,cbz ,_other in bib .iter_series (root ):
        for fname in cbz :
            entries .append (_input (os .path .join (abspath ,fname ),os .path .join (rel ,fname ),rel ))
    return Indice (entries )


def _resolve_edition (refs :list ,indice :Indice )->dict :
    items ,missing =[],[]
    for item in ref_items (refs ):
        e =indice .match (item )
        items .append ({**item ,"path":e ["path"]if e else None ,"rel":e ["rel"]if e else None })
        if not e :
            missing .append (item ["label"])
    has_count =len (items )-len (missing )
    state ="has"if items and not missing else ("missing"if has_count ==0 else "partial")
    return {"state":state ,"missing":missing ,"items":items ,"_has":has_count }


def resolve_unit (unit :dict ,indice :Indice )->dict :
    """{'state','missing','items','edition'} — picks the first COMPLETE edition (main, then `alternatives`);
    when none is complete, the one with most items on disk (ties: the main edition)."""
    best ,label =None ,"main"
    for name ,refs in unit_editions (unit ):
        result =_resolve_edition (refs ,indice )
        if result ["state"]=="has":
            best ,label =result ,name 
            break 
        if best is None or result ["_has"]>best ["_has"]:
            best ,label =result ,name 
    best =dict (best )
    best .pop ("_has",None )
    best ["edition"]=label 
    return best 