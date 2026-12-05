"""
download_queue.py — Resumable queue for input/. The phase of every file is DERIVED from what exists on
disk, so the queue can never drift from reality and needs no manual sync. Only what cannot
be derived is stored: failures (<DATA_DIR>/queue_errors.json) and phase timings
(<LOGS_DIR>/batches.jsonl).

Legacy spellings are still read: <DATA_DIR>/fila_erros.json and <LOGS_DIR>/lotes.jsonl are used
until the English file exists. New records always go to the English file, and phase names
written to or read from a timing are mapped to the English spelling.

Usage:
    python3 scripts/download_queue.py status [--download-only <id>]
    python3 scripts/download_queue.py next [--n 10] [--retry] [--download-only <id>]
    python3 scripts/download_queue.py error "<file>" "<reason>"
    python3 scripts/download_queue.py clear-errors
    python3 scripts/download_queue.py time <batch_id> <phase> <seconds>
    python3 scripts/download_queue.py history

Derived phases (most advanced wins):
    converted         the CBZ already exists in the library (raw only awaits clean_input.sh)
    researched        the research artifact exists, is filled and passes validation
    research_partial  the research artifact exists but is pristine/invalid
    cover_read        the cover sidecar exists
    new               nothing yet
"""

import json 
import os 
import re 
import statistics 
import sys 
import time 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .util import config_compat 
from scripts .language import schema 
from scripts .util .logger import get_logger 

EXTS =(".cbz",".cbr",".zip",".rar",".pdf")
RANK ={"new":0 ,"cover_read":1 ,"research_partial":2 ,"researched":3 ,"converted":4 }
MAX_TRIES =2 
ERRORS_FILE ="queue_errors.json"
LEGACY_ERRORS_FILE ="fila_erros.json"
TIMING_FILE ="batches.jsonl"
LEGACY_TIMING_FILE ="lotes.jsonl"


def _cfg ():
    import config 
    return config 


def errors_path ()->str :
    return os .path .join (_cfg ().DATA_DIR ,ERRORS_FILE )


def legacy_errors_path ()->str :
    return os .path .join (_cfg ().DATA_DIR ,LEGACY_ERRORS_FILE )


def timing_path ()->str :
    d =_cfg ().LOGS_DIR 
    os .makedirs (d ,exist_ok =True )
    return os .path .join (d ,TIMING_FILE )


def legacy_timing_path ()->str :
    return os .path .join (_cfg ().LOGS_DIR ,LEGACY_TIMING_FILE )


ERROR_FIELD_ALIASES ={
"motivo":"reason",
"tentativas":"attempts",
"quando":"when",
}


def normalize_error (record ):
    """English spelling of one stored failure record (legacy keys accepted)."""
    if not isinstance (record ,dict ):
        return record 
    out =dict (record )
    for old ,new in ERROR_FIELD_ALIASES .items ():
        if old in out and new not in out :
            out [new ]=out .pop (old )
    return out 


def load_errors ()->dict :
    """Failure state; the English file wins and the legacy one is read until it exists.

    A legacy record (`motivo`/`tentativas`/`quando`) is normalized in memory to
    `reason`/`attempts`/`when`; the file is never rewritten by a read.
    """
    for path in (errors_path (),legacy_errors_path ()):
        try :
            with open (path ,encoding ="utf-8")as fh :
                data =json .load (fh )
        except Exception :
            continue 
        if not isinstance (data ,dict ):
            continue 
        return {name :normalize_error (record )for name ,record in data .items ()}
    return {}


def save_errors (data :dict )->None :
    os .makedirs (os .path .dirname (errors_path ()),exist_ok =True )
    with open (errors_path (),"w",encoding ="utf-8")as fh :
        json .dump (data ,fh ,indent =2 ,ensure_ascii =False )


def normalize_phase (phase :str )->str :
    """English spelling of a queue phase, so old names keep matching in batches.jsonl."""
    return schema .normalize_queue_status (phase )


def input_files ()->list :
    out =[]
    for dirpath ,dirnames ,filenames in os .walk (_cfg ().INPUT_DIR ):
        dirnames .sort ()
        for f in sorted (filenames ):
            if f .lower ().endswith (EXTS ):
                out .append (os .path .join (dirpath ,f ))
    return out 


def download_stems (dl_id :str )->set :
    """Stems of every file that belongs to a download.sh download (<DATA_DIR>/downloads/<id>.json)."""
    if not re .fullmatch (r"[0-9a-f]{6,16}",dl_id or ""):
        raise ValueError (f"invalid download id: {dl_id !r }")
    path =os .path .join (_cfg ().DATA_DIR ,"downloads",f"{dl_id }.json")
    try :
        with open (path ,encoding ="utf-8")as fh :
            state =json .load (fh )
    except (OSError ,ValueError ):
        raise ValueError (f"unknown download: {dl_id }")from None 
    return set (state .get ("itens",{}))


def group_of (path :str )->str :
    stem =os .path .splitext (os .path .basename (path ))[0 ]
    stem =re .split (r"\s+#",stem )[0 ]
    stem =re .sub (r"\s*\([^)]*\)\s*$","",stem ).strip ()
    return stem or os .path .basename (os .path .dirname (path ))


def number_of (path :str )->float :
    m =re .search (r"#\s*(\d+(?:\.\d+)?)",os .path .basename (path ))
    return float (m .group (1 ))if m else 1e9 


def phase_of (raw :str )->str :
    from scripts import research 
    from scripts .conversion .batch import _already_processed 
    if _already_processed (raw ):
        return "converted"
    jp =research .json_path_for (raw )
    if os .path .exists (jp ):
        try :
            data =research .load_research (jp )
            if not research ._is_pristine_template (data )and not research ._validate (data ):
                return "researched"
        except Exception :
            pass 
        return "research_partial"
    if os .path .exists (os .path .join (config_compat .cache_covers (),research .slug_for (raw )+".meta.json")):
        return "cover_read"
    return "new"


def snapshot (only_stems :set |None =None )->list :
    errs =load_errors ()
    items =[]
    for raw in input_files ():
        if only_stems is not None and os .path .splitext (os .path .basename (raw ))[0 ]not in only_stems :
            continue 
        name =os .path .basename (raw )
        items .append ({"raw":raw ,"name":name ,"group":group_of (raw ),"phase":phase_of (raw ),
        "error":errs .get (name )})
    if only_stems is None :
        live ={i ["name"]for i in items if i ["phase"]!="converted"}
        pruned ={k :v for k ,v in errs .items ()if k in live }
        if pruned !=errs :
            save_errors (pruned )
    return items 


def cmd_status (only_stems :set |None =None )->int :
    items =snapshot (only_stems )
    by_phase ={p :[i for i in items if i ["phase"]==p ]for p in RANK }
    print (f"INPUT: {len (items )} file(s)")
    for p in sorted (RANK ,key =RANK .get ):
        print (f"  {p :<17} {len (by_phase [p ])}")
    blocked =[i for i in items if i ["error"]and i ["error"].get ("attempts",0 )>=MAX_TRIES ]
    print (f"  blocked (≥{MAX_TRIES } failures) {len (blocked )}")
    groups ={}
    for i in items :
        if i ["phase"]!="converted":
            groups .setdefault (i ["group"],[]).append (i )
    print (f"GROUPS pending: {len (groups )}")
    for g ,its in sorted (groups .items (),key =lambda kv :(-max (RANK [i ["phase"]]for i in kv [1 ]),kv [0 ])):
        best =max (its ,key =lambda i :RANK [i ["phase"]])["phase"]
        print (f"  {g }: {len (its )} file(s) (most advanced: {best })")
    if by_phase ["converted"]:
        print (f"WARN: {len (by_phase ['converted'])} already converted but still in input/ — run ./scripts/cli/clean_input.sh")
    for i in blocked :
        print (f"BLOCKED: {i ['name']} — {i ['error'].get ('reason','')} ({i ['error'].get ('attempts',0 )}×)")
    return 0


def cmd_next (n :int ,retry :bool ,only_stems :set |None =None )->int :
    items =[i for i in snapshot (only_stems )if i ["phase"]!="converted"]
    if not retry :
        items =[
        i for i in items 
        if not (i ["error"]and i ["error"].get ("attempts",0 )>=MAX_TRIES )
        ]
    if not items :
        print ("QUEUE EMPTY")
        return 0 
    groups ={}
    for i in items :
        groups .setdefault (i ["group"],[]).append (i )
    gname ,files =sorted (groups .items (),
    key =lambda kv :(-max (RANK [i ["phase"]]for i in kv [1 ]),-len (kv [1 ]),kv [0 ]))[0 ]
    files .sort (key =lambda i :(number_of (i ["raw"]),i ["name"]))
    batch =files [:max (1 ,min (n ,10 ))]
    print (f"GROUP: {gname } ({len (files )} pending; batch of {len (batch )})")
    for k ,i in enumerate (batch ,1 ):
        print (f"{k :02d} [{i ['phase']}] {i ['raw']}")
    adv =[i for i in batch if i ["phase"]in ("researched","research_partial")]
    if adv :
        print (f"NOTE: {len (adv )} file(s) already have research artifact — prepare_batch reuses covers/sidecars; "
        "the researcher only completes/validates.")
    print ("FILES: "+" ".join (f'"{i ["raw"]}"'for i in batch ))
    return 0 


def cmd_error (name :str ,reason :str )->int :
    errs =load_errors ()
    name =os .path .basename (name )
    cur =errs .get (name ,{"attempts":0 })
    errs [name ]={"reason":reason [:300 ],"attempts":cur .get ("attempts",0 )+1 ,
    "when":time .strftime ("%Y-%m-%d %H:%M:%S")}
    save_errors (errs )
    t =errs [name ]["attempts"]
    print (f"ERROR logged: {name } ({t }×){' — blocked until --retry'if t >=MAX_TRIES else ''}")
    return 0


def record_timing (batch_id :str ,phase :str ,seconds :float ,extra :dict |None =None )->None :
    rec ={"ts":time .strftime ("%Y-%m-%dT%H:%M:%S"),"batch_id":batch_id ,"phase":normalize_phase (phase ),
    "s":round (float (seconds ),1 )}
    rec .update (extra or {})
    try :
        with open (timing_path (),"a",encoding ="utf-8")as fh :
            fh .write (json .dumps (rec ,ensure_ascii =False )+"\n")
    except OSError :
        pass 


def timing_records ()->list :
    """Timing lines from batches.jsonl, falling back to lotes.jsonl while the English file is absent."""
    path =timing_path ()if os .path .exists (timing_path ())else legacy_timing_path ()
    try :
        with open (path ,encoding ="utf-8")as fh :
            recs =[json .loads (ln )for ln in fh if ln .strip ()]
    except OSError :
        return []
    return [{**r ,"fase":normalize_phase (r .get ("fase",""))}if isinstance (r ,dict )else r for r in recs ]


def cmd_history ()->int :
    recs =timing_records ()
    if not recs :
        print ("No history yet (batches.jsonl empty).")
        return 0 
    by ={}
    for r in recs :
        by .setdefault (r ["phase"],[]).append (r ["s"])
    lotes ={r ["batch_id"]for r in recs }
    print (f"HISTORY: {len (lotes )} batch(es), {len (recs )} measurements")
    print (f"{'fase':<14}{'n':>4}{'mediana':>10}{'última':>9}{'máx':>8}")
    for fase ,vals in sorted (by .items ()):
        print (f"{fase :<14}{len (vals ):>4}{statistics .median (vals ):>9.0f}s{vals [-1 ]:>8.0f}s{max (vals ):>7.0f}s")
    return 0 


def main ()->None :
    log =get_logger ()
    a =sys .argv [1 :]
    if not a :
        print (__doc__ )
        sys .exit (1 )
    cmd ,rest =a [0 ],a [1 :]
    log .step (f"download_queue {cmd } {' '.join (rest )}".rstrip (),console =False )
    only =None 
    if "--download-only"in rest :
        k =rest .index ("--download-only")
        try :
            only =download_stems (rest [k +1 ]if k +1 <len (rest )else "")
        except ValueError as exc :
            print (f"ERROR: {exc }")
            sys .exit (2 )
        print (f"FILTER: only download {rest [k +1 ]} ({len (only )} item(s) in source)")
    if cmd =="status":
        log .step ("building queue snapshot",console =False )
        rc =cmd_status (only )
    elif cmd =="next":
        n =int (rest [rest .index ("--n")+1 ])if "--n"in rest else 10 
        log .step (f"selecting next batch (n={n }, retry={'--retry'in rest })",console =False )
        rc =cmd_next (n ,"--retry"in rest ,only )
    elif cmd =="error"and len (rest )>=2 :
        log .step (f"recording error for {rest [0 ]}",console =False )
        rc =cmd_error (rest [0 ]," ".join (rest [1 :]))
    elif cmd =="clear-errors":
        log .step ("clearing queue errors",console =False )
        save_errors ({})
        log .ok ("queue errors cleared",console =False )
        print ("errors cleared")
        rc =0 
    elif cmd =="time"and len (rest )==3 :
        log .step (f"recording timing: {rest [0 ]} {rest [1 ]} {rest [2 ]}s",console =False )
        record_timing (rest [0 ],rest [1 ],float (rest [2 ]))
        rc =0 
    elif cmd =="history":
        log .step ("reading timing history",console =False )
        rc =cmd_history ()
    else :
        print (__doc__ )
        rc =1 
    log .ok (f"download_queue {cmd } finished (exit {rc })",console =False )
    sys .exit (rc )


if __name__ =="__main__":
    main ()
