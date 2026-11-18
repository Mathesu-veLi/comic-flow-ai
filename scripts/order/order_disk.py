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


def number_key (raw :str ,anual :bool )->str :
    """'035' -> 'n:35'; '0.5' -> 'n:0.5'; annual -> 'a:2'. Empty when unusable."""
    raw =(raw or "").strip ()
    m =re .search (r"\d+(?:\.\d+)?",raw )
    if not m or not NUM_OK .match (m .group (0 )):
        return ""
    val =m .group (0 )
    val =val if "."in val else (val .lstrip ("0")or "0")
    return f"{'a'if anual else 'n'}:{val }"


def read_comicinfo (path :str )->dict :
    """Lower-cased ComicInfo fields (Series, Number, Volume, Format, Title, Year, Characters, StoryArc)."""
    try :
        with zipfile .ZipFile (path )as zf :
            nome =next ((n for n in zf .namelist ()if n .lower ()=="comicinfo.xml"),None )
            if not nome :
                return {}
            root =ET .fromstring (zf .read (nome ))
    except (OSError ,zipfile .BadZipFile ,ET .ParseError ,KeyError ):
        return {}
    return {child .tag .lower ():(child .text or "").strip ()for child in root }


def _csv (valor :str )->list :
    return [p .strip ()for p in (valor or "").split (",")if p .strip ()]


def _input (abspath :str ,rel :str ,folder_rel :str )->dict :
    info =read_comicinfo (abspath )
    fname =os .path .basename (abspath )
    stem =os .path .splitext (fname )[0 ]
    pasta =os .path .basename (folder_rel )
    anual =info .get ("format","").lower ()=="annual"or bool (bib .ANNUAL_RE .search (stem ))
    p =bib .parse_name (fname )
    key =number_key (info .get ("number",""),anual )
    if not key and p ["raw"]:
        key =number_key (p ["raw"],anual )
    ym =YEAR_SUFFIX .search (stem )
    pasta_serie =""if pasta =="_oneshots"else YEAR_SUFFIX .sub ("",pasta )
    do_arquivo =bib .NUM_RE .sub ("",YEAR_SUFFIX .sub ("",stem )).strip ()if p ["raw"]else ""
    series ={norm (x )for x in (info .get ("series",""),pasta_serie ,do_arquivo )if x }
    folder_year =YEAR_SUFFIX .search (pasta )
    ano_info =info .get ("year","")
    mes_info =info .get ("month","").zfill (2 )
    if re .fullmatch (r"\d{4}",ano_info ):
        data =f"{ano_info }-{mes_info }"if re .fullmatch (r"(0[1-9]|1[0-2])",mes_info )else ano_info 
    else :
        data =(ym .group (1 )if ym else "")or (folder_year .group (1 )if folder_year else "")
    return {
    "data":data ,
    "path":abspath ,"rel":rel .replace (os .sep ,"/"),"series":series ,"numero_key":key ,
    "volume":info .get ("volume")or (folder_year .group (1 )if folder_year else ""),
    "titulo":norm (info .get ("title","")),"stem":norm (YEAR_SUFFIX .sub ("",stem )),
    "anos":{y for y in (info .get ("year",""),ym .group (1 )if ym else "")if y },
    "personagens":_csv (info .get ("characters","")),"storyarc":_csv (info .get ("storyarc","")),
    "formato":info .get ("format",""),
    }


class Indice :
    def __init__ (self ,entradas :list ):
        self .entradas =entradas 
        self .por_numero :dict ={}
        self .por_obra :dict ={}
        for e in entradas :
            for s in e ["series"]:
                if e ["numero_key"]:
                    self .por_numero .setdefault ((s ,e ["numero_key"]),[]).append (e )
            for chave in {e ["stem"],e ["titulo"],*e ["series"]}:
                if chave :
                    self .por_obra .setdefault (chave ,[]).append (e )

    def match (self ,item :dict ):
        """First matching entry for an item (issue or obra), or None."""
        if item ["tipo"]=="obra":
            cands =self .por_obra .get (norm (item ["obra"]),[])
            if item .get ("ano"):
                cands =[e for e in cands if str (item ["ano"])in e ["anos"]]
            return cands [0 ]if cands else None 
        key =f"{'a'if item ['anual']else 'n'}:{item ['numero']}"
        cands =self .por_numero .get ((norm (item ["serie"]),key ),[])
        if item .get ("volume"):
            cands =[e for e in cands if not e ["volume"]or e ["volume"]==str (item ["volume"])]
        return cands [0 ]if cands else None 


def index (root :str )->Indice :
    entradas =[]
    for rel ,abspath ,cbz ,_other in bib .iter_series (root ):
        for fname in cbz :
            entradas .append (_input (os .path .join (abspath ,fname ),os .path .join (rel ,fname ),rel ))
    return Indice (entradas )


def _resolver_edicao (refs :list ,indice :Indice )->dict :
    itens ,faltam =[],[]
    for item in ref_items (refs ):
        e =indice .match (item )
        itens .append ({**item ,"path":e ["path"]if e else None ,"rel":e ["rel"]if e else None })
        if not e :
            faltam .append (item ["rotulo"])
    tem =len (itens )-len (faltam )
    estado ="tem"if itens and not faltam else ("falta"if tem ==0 else "parcial")
    return {"estado":estado ,"faltam":faltam ,"itens":itens ,"_tem":tem }


def resolve_unit (unit :dict ,indice :Indice )->dict :
    """{'estado','faltam','itens','edicao'} — picks the first COMPLETE edition (main, then `alternativas`);
    when none is complete, the one with most items on disk (ties: the main edition)."""
    melhor ,rotulo =None ,"principal"
    for nome ,refs in unit_editions (unit ):
        res =_resolver_edicao (refs ,indice )
        if res ["estado"]=="tem":
            melhor ,rotulo =res ,nome 
            break 
        if melhor is None or res ["_tem"]>melhor ["_tem"]:
            melhor ,rotulo =res ,nome 
    melhor =dict (melhor )
    melhor .pop ("_tem",None )
    melhor ["edicao"]=rotulo 
    return melhor 
