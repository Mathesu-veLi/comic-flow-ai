"""
read_covers.py — vision cover reading for ONE prepared batch.

Sends the montages that `prepare_batch.sh` built to the configured vision
model, merges the JSON the model transcribes, writes `<lote dir>/covers.json`
and hands it to `write_sidecars.sh`. The fallback for MISMATCH/REEXTRACT/
MISSING: one re-prepare of the flagged raw, one more read, then report.

Usage:
    python3 scripts/read_covers.py <manifest.json> [--model M] [--no-fallback]
    python3 scripts/read_covers.py --manifest <manifest.json>

Stdout (the pipeline parses it):
    COVERS DONE
    OK: 01, 02
    ERROR: 03 | badge mismatch
    Scan groups seen: Darkseid Club
    Reads: 3 (barcode: 1)

Exit codes: 0 all covers OK · 2 some files failed · 3 vision unavailable.
"""

from __future__ import annotations 

import argparse 
import json 
import os 
import subprocess 
import sys 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
if ROOT not in sys .path :
    sys .path .insert (0 ,ROOT )

from scripts .cli .progress import log 
from scripts .util .logger import get_logger 
from scripts .llm import client 
from scripts .llm .settings import settings 

PROMPT_PATH =os .path .join (ROOT ,"prompts","cover-reading.txt")
MONTAGE_KINDS =("top","bottom","barcode")

with open (PROMPT_PATH ,encoding ="utf-8")as _fh :
    PROMPT =_fh .read ().strip ()

KIND_INSTRUCTION ={
"top":("This is the TOP montage. Fill `badge`, `title`, `publisher`, "
"`scan_group` and `ad_page` for every label you can read."),
"bottom":("This is the BOTTOM montage. Fill `scan_group`, `publisher` and, "
"when visible, `badge`; leave other fields empty (\"\")."),
"barcode":("This is the BARCODE montage. Fill `barcode` (digits only) for "
"non-scan covers (scan_by_name=no); a scan keeps \"\"."),
}


class VisionUnavailable (RuntimeError ):
    """The configured vision model refused or failed the request."""


def load_manifest (path :str )->dict :
    with open (path ,encoding ="utf-8")as fh :
        return json .load (fh )


def pending (manifest :dict )->list :
    return [e for e in manifest .get ("files",[])
    if e .get ("status")=="READY"and not e .get ("sidecar")and e .get ("cover")]


def labels (entries :list )->str :
    return ", ".join (f"{e ['idx']:02d}=#{e .get ('number')or '?'}"for e in entries )


def manifest_block (entries :list )->str :
    lines =["idx | number | scan_by_name | file"]
    for e in entries :
        lines .append (
        f"{e ['idx']:02d} | #{e .get ('number')or '?'} | "
        f"{'yes'if e .get ('scan_guess')else 'no'} | {e .get ('name')}"
        )
    return "\n".join (lines )


def ask_montage (kind :str ,path :str ,entries :list ,model :str |None ,
retry :bool =True )->list :
    prompt =(
    f"{PROMPT }\n\n"
    f"Expected labels (idx=number): {labels (entries )}\n\n"
    f"Manifest:\n{manifest_block (entries )}\n\n"
    f"{KIND_INSTRUCTION [kind ]}\n"
    "Answer with the JSON array only."
    )
    try :
        text =client .vision (prompt ,[path ],model =model )
    except client .LLMError as exc :
        raise VisionUnavailable (str (exc ))from None 
    try :
        data =client .extract_json (text )
    except ValueError :
        if not retry :
            raise 
        try :
            text =client .vision (
            prompt +"\n\nYour previous answer was not valid JSON. "
            "Answer with the JSON array only, no prose.",
            [path ],model =model ,
            )
            data =client .extract_json (text )
        except client .LLMError as exc :
            raise VisionUnavailable (str (exc ))from None 
    if isinstance (data ,dict ):
        data =data .get ("covers")or [data ]
    if not isinstance (data ,list ):
        raise ValueError (f"montage {kind }: model did not return a JSON array")
    return [c for c in data if isinstance (c ,dict )and c .get ("idx")is not None ]


def merge (into :dict ,part :list )->None :
    for cover in part :
        try :
            idx =int (cover ["idx"])
        except (TypeError ,ValueError ):
            continue 
        target =into .setdefault (idx ,{"idx":idx })
        for field in ("badge","title","series","publisher","scan_group","barcode"):
            value =str (cover .get (field )or "").strip ()
            if value :
                target [field ]=value 
        if cover .get ("ad_page")or cover .get ("is_cover")is False :
            target ["ad_page"]=True 


def run_sidecars (manifest_path :str ,covers_path :str )->tuple [int ,list [str ]]:
    proc =subprocess .run (
    ["bash",os .path .join (ROOT ,"scripts","cli","write_sidecars.sh"),
    manifest_path ,covers_path ],
    cwd =ROOT ,capture_output =True ,text =True ,
    )
    out =(proc .stdout or "")+(proc .stderr or "")
    return proc .returncode ,[line for line in out .splitlines ()if line .strip ()]


def statuses (lines :list [str ])->dict [int ,tuple [str ,str ]]:
    """Map idx -> (status, detail) from write_sidecars' lines."""
    result :dict [int ,tuple [str ,str ]]={}
    for line in lines :
        for status in ("OK","MISMATCH","REEXTRACT","MISSING"):
            if line .startswith (status ):
                head =line [len (status ):].strip ()
                idx =head [:2 ]
                if idx .isdigit ():
                    result [int (idx )]=(status ,line .strip ())
                break 
    return result 


def read_one (manifest :dict ,model :str |None )->tuple [dict ,int ]:
    """Read every montage of `manifest`; returns ({idx: cover}, reads_done)."""
    entries =pending (manifest )
    covers :dict ={}
    reads =0 
    montages =manifest .get ("montages")or {}
    for kind in MONTAGE_KINDS :
        path =montages .get (kind )
        if not path or not os .path .exists (path ):
            continue 
        log (f"[-->] reading montage {kind }: {path }")
        merge (covers ,ask_montage (kind ,path ,entries ,model ))
        reads +=1 
    return covers ,reads 


def fallback_one (entry :dict ,batch_id :str ,model :str |None )->tuple [bool ,str ]:
    """One retry for a flagged file: re-prepare it, read again, write sidecars."""
    from scripts .conversion .batch import LOTES_DIR 

    raw =entry ["raw"]
    fix_id =f"{batch_id }-fix-{entry ['idx']:02d}"
    log (f"[-->] fallback: re-preparing {entry ['name']} as {fix_id }")
    proc =subprocess .run (
    ["bash",os .path .join (ROOT ,"scripts","cli","prepare_batch.sh"),
    raw ,"--id",fix_id ],
    cwd =ROOT ,capture_output =True ,text =True ,
    )
    if proc .returncode !=0 :
        return False ,f"re-prepare failed (exit {proc .returncode })"
    fix_manifest_path =os .path .join (LOTES_DIR ,fix_id ,"manifest.json")
    if not os .path .exists (fix_manifest_path ):
        return False ,"re-prepare produced no manifest"
    fix_manifest =load_manifest (fix_manifest_path )
    if not pending (fix_manifest ):
        return False ,"re-prepare found no cover to read"
    covers ,_ =read_one (fix_manifest ,model )
    if not covers :
        return False ,"vision returned no cover"
    covers_path =os .path .join (fix_manifest ["dir"],"covers_fix.json")
    with open (covers_path ,"w",encoding ="utf-8")as fh :
        json .dump (sorted (covers .values (),key =lambda c :c ["idx"]),fh ,
        indent =2 ,ensure_ascii =False )
    code ,lines =run_sidecars (fix_manifest_path ,covers_path )
    for line in lines :
        log (line )
    if code ==0 :
        return True ,"fixed"
    return False ,lines [0 ]if lines else "still failing"


def main (argv :list [str ])->int :
    rlog =get_logger ()
    rlog .step ("read_covers start",console =False )
    parser =argparse .ArgumentParser (description ="Vision cover reading for one batch.")
    parser .add_argument ("manifest",nargs ="?",help ="manifest.json path")
    parser .add_argument ("--manifest",dest ="manifest_opt",default ="")
    parser .add_argument ("--model",default ="",help ="vision model override")
    parser .add_argument ("--no-fallback",action ="store_true")
    args =parser .parse_args (argv )

    path =args .manifest or args .manifest_opt 
    if not path or not os .path .exists (path ):
        print (f"Usage: {sys .argv [0 ]} <manifest.json>",file =sys .stderr )
        return 1 
    manifest =load_manifest (path )
    entries =pending (manifest )
    rlog .step (f"manifest={path } batch={manifest .get ('id','')} pending={len (entries )}",
    console =False )
    if not entries :
        log ("READ_MONTAGES: none — every cover already has a sidecar")
        print ("COVERS DONE")
        print ("OK: none")
        print ("ERROR: none")
        print ("Scan groups seen: none")
        print ("Reads: 0 (barcode: 0)")
        return 0 

    model =args .model or settings ().vision_model 
    log (f"[-->] vision model: {model } · {len (entries )} covers")
    try :
        covers ,reads =read_one (manifest ,model )
    except VisionUnavailable as exc :
        rlog .error (f"vision unavailable: {exc }",console =False )
        print (f"VISION_ERROR={exc }",file =sys .stderr )
        log ("[ERROR] vision unavailable — run with COVER_MODE=none (no sidecars)")
        return 3 
    except ValueError as exc :
        rlog .error (f"vision error: {exc }",console =False )
        print (f"VISION_ERROR={exc }",file =sys .stderr )
        log (f"[ERROR] {exc }")
        return 3 

    covers_path =os .path .join (manifest ["dir"],"covers.json")
    with open (covers_path ,"w",encoding ="utf-8")as fh :
        json .dump (sorted (covers .values (),key =lambda c :c ["idx"]),fh ,
        indent =2 ,ensure_ascii =False )
    log (f"[-->] covers.json: {covers_path }")

    rlog .step ("writing sidecars via write_sidecars.sh",console =False )
    code ,lines =run_sidecars (path ,covers_path )
    for line in lines :
        log (line )
    result =statuses (lines )

    errors :dict [int ,str ]={}
    if code !=0 :
        flagged =[e for e in entries if result .get (e ["idx"],("",))[0 ]in 
        ("MISMATCH","REEXTRACT","MISSING")]
        if flagged and not args .no_fallback :
            for entry in flagged :
                ok ,detail =fallback_one (entry ,manifest .get ("id","lote"),model )
                if ok :
                    log (f"[ OK] {entry ['idx']:02d} {entry ['name']}: fixed on retry")
                    result [entry ["idx"]]=("OK","fixed")
                else :
                    errors [entry ["idx"]]=detail 
                    log (f"[ERROR] {entry ['idx']:02d} {entry ['name']}: {detail }")
        else :
            for entry in flagged :
                errors [entry ["idx"]]=result [entry ["idx"]][1 ]
        if not flagged :
            for line in lines :
                if line .startswith ("ERROR"):
                    errors [0 ]=line 

    ok_idx =[e ["idx"]for e in entries if result .get (e ["idx"],("",))[0 ]=="OK"]
    scans =sorted ({c .get ("scan_group","")for c in covers .values ()
    if c .get ("scan_group")})

    print ("COVERS DONE")
    print ("OK: "+(", ".join (f"{i :02d}"for i in ok_idx )or "none"))
    print ("ERROR: "+(", ".join (f"{i :02d} | {why }"for i ,why in sorted (errors .items ()))
    or "none"))
    print ("Scan groups seen: "+(", ".join (scans )or "none"))
    print (f"Reads: {reads } (barcode: {1 if (manifest .get ('montages')or {}).get ('barcode')else 0 })")
    if errors :
        rlog .warn (f"read_covers finished with {len (errors )} error(s)",console =False )
    else :
        rlog .ok (f"read_covers finished: {len (ok_idx )} cover(s) OK",console =False )
    return 0 if not errors else 2 


if __name__ =="__main__":
    raise SystemExit (main (sys .argv [1 :]))
