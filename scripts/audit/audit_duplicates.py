"""
audit_duplicates.py — Same comic present twice? (read-only; never deletes anything)

Usage:
    python3 scripts/audit_duplicates.py [--lib DIR] [--fast] [--dist 3] [--limit 40] [--strict]

Three detectors, strongest first:
  EXATO  identical bytes (size match first, then sha256) — anywhere in the library.
  NOME   same series folder + same kind + same issue number under different names
         ('#01' vs '#001', annual vs annual) — also identical normalized one-shot names.
  CAPA   cover look-alike (256-bit difference hash (dHash) of the first page, hamming <= --dist) — catches
         the same issue re-zipped, or from two scan groups. Skipped with --fast.

For each group a keep-suggestion is printed. Heuristic (edit here if you disagree):
  1) legitimate Brazilian edition (ComicInfo Publisher: Panini Comics / Editora Abril /
     Eaglemoss Collections) beats 'DC Comics' (scans keep the original publisher)
  2) more pages  3) bigger file.
The hash cache (<DATA_DIR>/cache/hashes.json) is derived from the disk and validated by
size+mtime on every run; delete it any time.

Exit: 0 always, unless --strict (then 1 when any group is found).
"""

import argparse 
import hashlib 
import io 
import json 
import os 
import re 
import sys 
import unicodedata 
import xml .etree .ElementTree as ET 
import zipfile 
from collections import defaultdict 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .util import library as bib 
from scripts .util .logger import get_logger 

BR_PUBLISHERS ={"Panini Comics","Editora Abril","Eaglemoss Collections"}
IMG_EXT =(".jpg",".jpeg",".png",".webp",".gif")


def cache_path ()->str :
    try :
        import config 
        base =os .path .join (config .DATA_DIR ,"cache")
    except Exception :
        base =os .path .join (ROOT ,".data","cache")
    os .makedirs (base ,exist_ok =True )
    return os .path .join (base ,"hashes.json")


def load_cache ()->dict :
    try :
        with open (cache_path (),encoding ="utf-8")as fh :
            return json .load (fh )
    except Exception :
        return {}


def sha256_of (path :str )->str :
    h =hashlib .sha256 ()
    with open (path ,"rb")as fh :
        for chunk in iter (lambda :fh .read (1 <<20 ),b""):
            h .update (chunk )
    return h .hexdigest ()


def ahash_bits (data :bytes )->int |None :
    try :
        from PIL import Image 
        img =Image .open (io .BytesIO (data ))
        img .draft ("L",(64 ,64 ))
        img =img .convert ("L").resize ((17 ,16 ))
        px ,bits ,k =img .tobytes (),0 ,0 
        for y in range (16 ):
            for x in range (16 ):
                if px [y *17 +x ]>px [y *17 +x +1 ]:
                    bits |=1 <<k 
                k +=1 
        return bits 
    except Exception :
        return None 


def zip_facts (path :str )->dict :
    """{ahash, pages, publisher} read from the CBZ itself."""
    facts ={"ahash":None ,"pages":0 ,"publisher":""}
    try :
        with zipfile .ZipFile (path )as z :
            imgs =sorted (n for n in z .namelist ()if n .lower ().endswith (IMG_EXT ))
            facts ["pages"]=len (imgs )
            if imgs :
                facts ["ahash"]=ahash_bits (z .read (imgs [0 ]))
            if "ComicInfo.xml"in z .namelist ():
                root =ET .fromstring (z .read ("ComicInfo.xml"))
                facts ["publisher"]=(root .findtext ("Publisher")or "").strip ()
    except Exception :
        pass 
    return facts 


def norm_name (filename :str )->str :
    s =unicodedata .normalize ("NFKD",os .path .splitext (filename )[0 ])
    s ="".join (c for c in s if not unicodedata .combining (c )).casefold ()
    s =re .sub (r"\(\d{4}(?:-\d{0,4})?\)","",s )
    return re .sub (r"[^a-z0-9#]+"," ",s ).strip ()


def suggest (entries :list )->tuple [dict ,str ]:
    def key (e ):
        return (0 if e ["publisher"]in BR_PUBLISHERS else 1 ,-e ["pages"],-e ["size"])
    best =min (entries ,key =key )
    others =[e for e in entries if e is not best ]
    if all (e ["size"]==best ["size"]and e ["pages"]==best ["pages"]and e ["publisher"]==best ["publisher"]for e in others ):
        return best ,"idênticos — qualquer um"
    if best ["publisher"]in BR_PUBLISHERS and any (o ["publisher"]not in BR_PUBLISHERS for o in others ):
        return best ,f"edição brasileira ({best ['publisher']})"
    if any (o ["pages"]<best ["pages"]for o in others ):
        return best ,f"mais páginas ({best ['pages']})"
    return best ,"largest file"


def collect (root :str ,with_cover :bool )->list :
    log =get_logger ()
    log .step (f"loading hash cache",console =False )
    cache ,entries ,fresh =load_cache (),[],{}
    for rel ,abspath ,cbz ,_ in bib .iter_series (root ):
        for f in cbz :
            path =os .path .join (abspath ,f )
            st =os .stat (path )
            key =os .path .relpath (path ,root )
            e ={"rel":key ,"series":rel ,"name":f ,"size":st .st_size ,"mtime":int (st .st_mtime )}
            c =cache .get (key )
            if c and c .get ("size")==e ["size"]and c .get ("mtime")==e ["mtime"]:
                e .update ({k :c .get (k )for k in ("sha","ahash","pages","publisher")})
            entries .append (e )
            fresh [key ]=e 
            if len (entries )%250 ==0 :
                log .note (f"scanned {len (entries )} CBZ...")
    log .step (f"indexed {len (entries )} CBZ; computing hashes",console =False )
    by_size =defaultdict (list )
    for e in entries :
        by_size [e ["size"]].append (e )
    hashed =0 
    for group in by_size .values ():
        if len (group )>1 :
            for e in group :
                if not e .get ("sha"):
                    e ["sha"]=sha256_of (os .path .join (root ,e ["rel"]))
                    hashed +=1 
    log .step (f"sha256 computed for {hashed } file(s)",console =False )
    facts_n =0 
    for e in entries :
        if (e .get ("pages")is None or (with_cover and e .get ("ahash")is None and not e .get ("_tried"))):
            facts =zip_facts (os .path .join (root ,e ["rel"]))
            e .update (facts )
            e ["_tried"]=True 
            facts_n +=1 
        e .setdefault ("sha",None )
        e ["pages"]=e .get ("pages")or 0 
        e ["publisher"]=e .get ("publisher")or ""
    log .step (f"cover/metadata facts read for {facts_n } CBZ",console =False )
    try :
        with open (cache_path (),"w",encoding ="utf-8")as fh :
            json .dump ({k :{f :v .get (f )for f in ("size","mtime","sha","ahash","pages","publisher")}
            for k ,v in fresh .items ()},fh )
        log .ok ("hash cache saved",console =False )
    except OSError :
        log .warn ("could not save hash cache",console =False )
    return entries 


def find_groups (entries :list ,with_cover :bool =True ,dist :int =10 )->list :
    groups ,seen =[],set ()

    def add (kind ,members ):
        ids =frozenset (e ["rel"]for e in members )
        if len (ids )>1 and ids not in seen :
            seen .add (ids )
            groups .append ((kind ,members ))

    by_sha =defaultdict (list )
    for e in entries :
        if e .get ("sha"):
            by_sha [e ["sha"]].append (e )
    for members in by_sha .values ():
        add ("EXATO",members )

    by_name =defaultdict (list )
    for e in entries :
        if os .path .basename (e ["series"])=="_oneshots":
            by_name [("one",norm_name (e ["name"]))].append (e )
            continue 
        p =bib .parse_name (e ["name"])
        if p ["number"]is not None :
            by_name [(e ["series"],p ["kind"],p ["number"])].append (e )
    for members in by_name .values ():
        add ("NOME",members )

    if with_cover :
        covered =[ids for ids in seen ]
        hashed =[e for e in entries if e .get ("ahash")is not None ]
        for i ,a in enumerate (hashed ):
            for b in hashed [i +1 :]:
                if bin (a ["ahash"]^b ["ahash"]).count ("1")>dist :
                    continue 
                pair ={a ["rel"],b ["rel"]}
                if any (pair <=ids for ids in covered ):
                    continue 
                add ("CAPA",[a ,b ])
    return groups 


def report (groups :list ,limit :int )->int :
    order ={"EXATO":0 ,"NOME":1 ,"CAPA":2 }
    groups =sorted (groups ,key =lambda g :(order [g [0 ]],g [1 ][0 ]["rel"]))
    counts =defaultdict (int )
    for kind ,_ in groups :
        counts [kind ]+=1 
    print (f"== DUPLICATAS: {counts ['EXATO']} exatas · {counts ['NOME']} por nome · {counts ['CAPA']} por capa ==")
    shown =defaultdict (int )
    for kind ,members in groups :
        shown [kind ]+=1 
        if shown [kind ]>limit :
            continue 
        print (f"\n[{kind }]")
        for e in members :
            pub =e ["publisher"]or "?"
            print (f"  {e ['rel']}  ({pub }, {e ['pages']} págs, {e ['size']/1e6 :.1f} MB)")
        best ,why =suggest (members )
        print (f"  → suggestion (heuristic): manter «{best ['name']}» — {why }")
    for kind ,c in counts .items ():
        if c >limit :
            print (f"\n… {c -limit } grupo(s) [{kind }] omitidos (--limit)")
    return len (groups )


def main ()->None :
    log =get_logger ()
    p =argparse .ArgumentParser (description ="Duplicate audit (read-only).")
    p .add_argument ("--lib",default =None )
    p .add_argument ("--fast",action ="store_true",help ="skip cover look-alike detection")
    p .add_argument ("--dist",type =int ,default =10 ,help ="max dHash hamming distance (0-256)")
    p .add_argument ("--limit",type =int ,default =40 ,help ="max groups printed per detector")
    p .add_argument ("--strict",action ="store_true")
    args =p .parse_args ()
    root =bib .library_root (args .lib )
    log .step (f"audit_duplicates start: library={root } fast={args .fast } dist={args .dist }",console =False )
    if not os .path .isdir (root ):
        log .error (f"library not found: {root }",console =False )
        print (f"ERROR: library not found: {root }",file =sys .stderr )
        sys .exit (1 )
    entries =collect (root ,with_cover =not args .fast )
    log .step ("detecting duplicate groups",console =False )
    groups =find_groups (entries ,not args .fast ,args .dist )
    log .step (f"rendering report ({len (groups )} group(s))",console =False )
    n =report (groups ,args .limit )
    log .ok (f"duplicate audit done: {len (entries )} CBZ, {n } group(s)",console =False )
    print (f"\n{len (entries )} CBZs analyzed. Nothing was changed.")
    sys .exit (1 if (args .strict and n )else 0 )


if __name__ =="__main__":
    main ()
