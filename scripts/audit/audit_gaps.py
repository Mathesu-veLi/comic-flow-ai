"""
audit_gaps.py — What is MISSING or INCONSISTENT in the library (read-only, disk is the truth).

Usage:
    python3 scripts/audit_gaps.py [--lib DIR] [--min 5] [--strict]
    python3 scripts/audit_gaps.py --ignore "Batman/Tim Drake/Robin (1993-2009)" 29-31,34

Sections:
  LACUNAS   numbered runs with holes (series with >= --min numbered issues). Collections
            are partial on purpose, so holes you accept are recorded with --ignore
            (stored in <DATA_DIR>/ignored_gaps.json; lacunas_ignoradas.json is still read
            until the English file exists) and stop being reported.
  PADDING   issue numbers whose digit width differs inside one series (the validator
            requires 3 digits: '#007').
  ESTRANHOS numbers that look wrong (>= 10000), series folders without series.json,
            stray non-cbz files.

Exit: 0 always, unless --strict (then 1 when anything non-ignored is reported).
"""

import argparse 
import json 
import os 
import sys 
from collections import defaultdict 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .util import library as bib 
from scripts .util .logger import get_logger 


IGNORE_FILE ="ignored_gaps.json"
LEGACY_IGNORE_FILE ="lacunas_ignoradas.json"


def ignore_path ()->str :
    try :
        import config 
        return os .path .join (config .DATA_DIR ,IGNORE_FILE )
    except Exception :
        return os .path .join (ROOT ,".data",IGNORE_FILE )


def legacy_ignore_path ()->str :
    return os .path .join (os .path .dirname (ignore_path ()),LEGACY_IGNORE_FILE )


def load_ignored ()->dict :
    """Accepted gaps; the English file wins and the legacy one is read until it exists."""
    for path in (ignore_path (),legacy_ignore_path ()):
        try :
            with open (path ,encoding ="utf-8")as fh :
                return json .load (fh )
        except Exception :
            continue 
    return {}


def analyse (root :str ,min_run :int =5 ,ignored :dict |None =None )->dict :
    log =get_logger ()
    ignored =ignored or {}
    res ={"gaps":[],"hidden":0 ,"mixed":[],"narrow":[],"odd":[],"no_json":[],"stray":[]}
    folders =0 
    for rel ,abspath ,cbz ,other in bib .iter_series (root ):
        folders +=1 
        if folders %250 ==0 :
            log .note (f"analysed {folders } folder(s)...")
        is_oneshots =os .path .basename (rel )=="_oneshots"
        stray =[f for f in other if f !="series.json"]
        if stray :
            res ["stray"].append ((rel ,stray ))
        if not is_oneshots and cbz and "series.json"not in other :
            res ["no_json"].append (rel )
        if is_oneshots :
            continue 

        issues ,widths ,annual_n =defaultdict (set ),defaultdict (list ),0 
        for f in cbz :
            p =bib .parse_name (f )
            if p ["number"]is None :
                continue 
            if p ["number"]>=10000 :
                res ["odd"].append ((rel ,f ))
                continue 
            if p ["kind"]=="annual":
                annual_n +=1 
                continue 
            issues ["n"].add (p ["number"])
            if not p ["decimal"]and p ["kind"]=="issue":
                widths [p ["width"]].append (f )

        nums =sorted (issues ["n"])
        if len (nums )>=min_run :
            missing =[i for i in range (nums [0 ],nums [-1 ]+1 )if i not in issues ["n"]]
            skip =bib .parse_ranges (",".join (ignored .get (rel ,[])))
            shown =[i for i in missing if i not in skip ]
            res ["hidden"]+=len (missing )-len (shown )
            if shown :
                res ["gaps"].append ((rel ,nums [0 ],nums [-1 ],len (nums ),shown ))

        if len (widths )>1 :
            res ["mixed"].append ((rel ,{w :len (fs )for w ,fs in sorted (widths .items ())}))
        elif len (widths )==1 :
            (w ,fs ),=widths .items ()
            if w !=3 :
                res ["narrow"].append ((rel ,w ,len (fs )))
    log .step (f"analysis complete: {folders } folder(s), {len (res ['gaps'])} gap(s)",console =False )
    return res 


def report (res :dict )->int :
    n =0 
    print (f"== LACUNAS ({len (res ['gaps'])} séries; {res ['hidden']} ausências já ignoradas) ==")
    for rel ,a ,b ,have ,miss in res ["gaps"]:
        n +=1 
        print (f"  {rel }\n      #{a }-#{b }: tem {have }, faltam {len (miss )}: {bib .compress (miss )}")
    print (f"\n== MIXED padding in same series — validator requires 3 digits ({len (res ['mixed'])}) ==")
    for rel ,w in res ["mixed"]:
        n +=1 
        print (f"  {rel }: "+", ".join (f"{k } digits × {v }"for k ,v in w .items ()))
    print (f"\n== UNIFORM padding with ≠3 digits ({len (res ['narrow'])}) — legacy or your decision ==")
    for rel ,w ,c in res ["narrow"]:
        print (f"  {rel }: {c } file(s) com {w } digit(s)")
    print ("\n== STRANGE ==")
    for rel ,f in res ["odd"]:
        n +=1 
        print (f"  suspicious number: {rel }/{f }")
    for rel in res ["no_json"]:
        n +=1 
        print (f"  without series.json: {rel }")
    for rel ,files in res ["stray"]:
        n +=1 
        print (f"  files outside pattern em {rel }: {', '.join (files [:4 ])}")
    print (f"\nTOTAL items to review (exceto uniform padding): {n }")
    return n 


def main ()->None :
    log =get_logger ()
    p =argparse .ArgumentParser (description ="Library gap/consistency audit (read-only).")
    p .add_argument ("--lib",default =None )
    p .add_argument ("--min",type =int ,default =5 ,help ="min numbered issues for a series to be gap-checked")
    p .add_argument ("--strict",action ="store_true")
    p .add_argument ("--ignore",nargs =2 ,metavar =("SERIE_RELPATH","FAIXAS"),
    help ='accept holes, e.g. "Batman/Tim Drake/Robin (1993-2009)" 29-31,34')
    args =p .parse_args ()

    if args .ignore :
        rel ,spec =args .ignore 
        log .step (f"recording ignored gap: {rel } {spec }",console =False )
        bib .parse_ranges (spec )
        data =load_ignored ()
        data .setdefault (rel ,[])
        if spec not in data [rel ]:
            data [rel ].append (spec )
        os .makedirs (os .path .dirname (ignore_path ()),exist_ok =True )
        with open (ignore_path (),"w",encoding ="utf-8")as fh :
            json .dump (data ,fh ,indent =2 ,ensure_ascii =False )
        log .ok (f"ignored gap saved: {ignore_path ()}",console =False )
        print (f"ignorado: {rel } -> {spec }  ({ignore_path ()})")
        return 

    root =bib .library_root (args .lib )
    log .step (f"audit_gaps start: library={root } min={args .min }",console =False )
    if not os .path .isdir (root ):
        log .error (f"library not found: {root }",console =False )
        print (f"ERROR: library not found: {root }",file =sys .stderr )
        sys .exit (1 )
    log .step ("scanning series folders",console =False )
    res =analyse (root ,args .min ,load_ignored ())
    log .step ("rendering report",console =False )
    n =report (res )
    log .ok (f"gap audit done: {n } item(s) to review",console =False )
    sys .exit (1 if (args .strict and n )else 0 )


if __name__ =="__main__":
    main ()
