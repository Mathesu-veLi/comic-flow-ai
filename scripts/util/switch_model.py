"""switch_model.py — set the LLM model in `.env` (LLM_MODEL / LLM_VISION_MODEL).

Usage:
    switch_model.sh [--permitir-pago] <provider/model> [text|vision|all]

`text` updates LLM_MODEL, `vision` updates LLM_VISION_MODEL, `all` (default)
updates both. Free ids (`*-free` / `*:free`) only, unless `--permitir-pago`.
After changing the vision model it re-checks vision (12 h cache bypassed).
"""

import os 
import subprocess 
import sys 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
if ROOT not in sys .path :
    sys .path .insert (0 ,ROOT )

from scripts .llm import settings as settings_mod 
from scripts .util .logger import get_logger 

TARGETS =("text","vision","all")


def is_free (model :str )->bool :
    return model .endswith (("-free",":free","/free"))


def updates_for (model :str ,target :str )->dict :
    if target =="text":
        return {"LLM_MODEL":model }
    if target =="vision":
        return {"LLM_VISION_MODEL":model }
    return {"LLM_MODEL":model ,"LLM_VISION_MODEL":model }


def main ()->None :
    log =get_logger ()
    args =sys .argv [1 :]
    allow_paid ="--permitir-pago"in args 
    args =[a for a in args if a !="--permitir-pago"]
    if not args or "/"not in args [0 ]:
        print ("Usage: switch_model.sh [--permitir-pago] <provider/model> "
        "[text|vision|all]",file =sys .stderr )
        sys .exit (1 )
    model =args [0 ]
    target =args [1 ]if len (args )>1 else "all"
    if target not in TARGETS :
        print (f"ERRO: unknown target '{target }'; valid: {', '.join (TARGETS )}",
        file =sys .stderr )
        sys .exit (1 )
    if not is_free (model )and not allow_paid :
        print (f"ERRO: '{model }' does not look free (*-free / *:free). "
        "Use --permitir-pago to force.",file =sys .stderr )
        sys .exit (1 )

    log .step (f"switch_model model={model } target={target }",console =False )
    updates =updates_for (model ,target )
    settings_mod .update_env (updates ,settings_mod .ENV_PATH )
    log .ok (f".env updated: {', '.join (f'{k }={v }'for k ,v in updates .items ())}",
    console =False )
    for key ,value in updates .items ():
        print (f"{key }={value }")

    if "LLM_VISION_MODEL"in updates :
        log .step ("re-checking vision capability (--refresh)",console =False )
        res =subprocess .run (
        [sys .executable ,os .path .join (ROOT ,"scripts","vision_check.py"),
        "--refresh"],
        capture_output =True ,text =True ,cwd =ROOT ,
        )
        print (res .stdout .strip ()or res .stderr .strip ())
        if res .returncode ==2 :
            print ("AVISO: the vision model is disabled or does not accept images — "
            "cover reading will be skipped (COVER_MODE=none).")
        elif res .returncode ==3 :
            print ("AVISO: vision not cached for this model yet — the pipeline will "
            "run the probe next session.")
        log .ok (f"vision_check finished (exit {res .returncode })",console =False )


if __name__ =="__main__":
    main ()
