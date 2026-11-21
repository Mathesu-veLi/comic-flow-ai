"""
vision_check.py — does the configured vision model accept images?

The pipeline calls this ONCE per session and passes the result to every step as
``VISION_MODE=<native|none>`` (``COVER_MODE=none`` skips cover reading).

Usage:
    python3 scripts/vision_check.py                 # check (cached 12h)
    python3 scripts/vision_check.py --refresh       # ignore cache
    python3 scripts/vision_check.py --model nvidia/nemotron-3.5-super-vl:free
    python3 scripts/vision_check.py probe-make      # unknown model: build a test image
    python3 scripts/vision_check.py probe-verify XK3QP  # compare what the model read

Stdout (key=value, one per line):
    VISION_MODE=native|none|unknown
    VISION_MODEL=<provider/model>
    VISION_SOURCE=cache|settings|probe|none

Exit codes: 0 native · 2 none · 3 unknown (run the probe) · 1 error

Detection order (cheapest first):
  1. `LLM_VISION_MODEL` unset / `none` → vision disabled (none)
  2. cached result for that model (12 h)
  3. unknown → the caller runs probe-make, asks the model with
     `scripts.llm.client.vision` and calls probe-verify with the code it read
"""

import json 
import os 
import random 
import sys 
import time 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .util .logger import get_logger 

CACHE_TTL =12 *3600 
PROBE_DIR ="/tmp/comic-flow-ai/vision_probe"
ALPHABET ="ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DISABLED =("","none","off","false","0")


def _read_json (path :str )->dict :
    try :
        with open (path ,encoding ="utf-8")as f :
            return json .load (f )
    except Exception :
        return {}


def resolve_model (cli_model :str |None )->str |None :
    """The vision model configured in `.env` (`LLM_VISION_MODEL`), or the override."""
    if cli_model :
        return cli_model .strip ()
    try :
        from scripts .llm import settings as settings_mod 
        return (settings_mod .settings ().vision_model or "").strip ()
    except Exception :
        return os .environ .get ("LLM_VISION_MODEL","").strip ()


def _cache_path ()->str :
    try :
        import config 
        base =os .path .join (config .DATA_DIR ,"cache")
        os .makedirs (base ,exist_ok =True )
        return os .path .join (base ,"vision.json")
    except Exception :
        return "/tmp/comic-flow-ai-vision.json"


def _cache_load ()->dict :
    return _read_json (_cache_path ())


def _cache_store (model :str ,vision :str ,source :str )->None :
    data =_cache_load ()
    data [model ]={"vision":vision ,"source":source ,"ts":int (time .time ())}
    try :
        with open (_cache_path (),"w",encoding ="utf-8")as f :
            json .dump (data ,f ,indent =2 )
    except OSError :
        pass 


def _cache_get (model :str )->str |None :
    entry =_cache_load ().get (model )
    if entry and time .time ()-entry .get ("ts",0 )<CACHE_TTL :
        return entry .get ("vision")
    return None 


def check (model :str ,refresh :bool )->tuple [str ,str ]:
    log =get_logger ()
    if model .strip ().lower ()in DISABLED :
        log .ok ("vision disabled by settings (LLM_VISION_MODEL empty/none)",console =False )
        return "none","settings"
    if not refresh :
        cached =_cache_get (model )
        if cached :
            log .ok (f"vision cached for {model }: {cached }",console =False )
            return cached ,"cache"
    log .step (f"vision not cached for {model }: probe required",console =False )
    return "unknown","none"


def probe_make ()->str :
    from PIL import Image ,ImageDraw ,ImageFont 

    os .makedirs (PROBE_DIR ,exist_ok =True )
    code ="".join (random .choice (ALPHABET )for _ in range (5 ))
    img =Image .new ("RGB",(640 ,240 ),(250 ,235 ,120 ))
    draw =ImageDraw .Draw (img )
    draw .rectangle ([4 ,4 ,635 ,235 ],outline =(200 ,30 ,30 ),width =8 )
    try :
        font =ImageFont .load_default (size =120 )
    except TypeError :
        font =ImageFont .load_default ()
    draw .text ((40 ,50 ),code ,fill =(20 ,20 ,20 ),font =font )
    path =os .path .join (PROBE_DIR ,f"probe_{code }.png")
    img .save (path )
    with open (os .path .join (PROBE_DIR ,"expected.txt"),"w")as f :
        f .write (code )
    return path 


def probe_verify (answer :str ,model :str )->bool :
    try :
        with open (os .path .join (PROBE_DIR ,"expected.txt"))as f :
            expected =f .read ().strip ()
    except OSError :
        print ("ERRO: run probe-make first",file =sys .stderr )
        sys .exit (1 )
    ok =answer .strip ().upper ().replace (" ","")==expected 
    _cache_store (model ,"native"if ok else "none","probe")
    return ok 


def main ()->None :
    args =sys .argv [1 :]
    refresh ="--refresh"in args 
    cli_model =None 
    if "--model"in args :
        cli_model =args [args .index ("--model")+1 ]
    pos =[a for i ,a in enumerate (args )
    if not a .startswith ("--")and (i ==0 or args [i -1 ]!="--model")]
    cmd =pos [0 ]if pos else "check"

    log =get_logger ()
    log .step (f"vision_check command={cmd } refresh={refresh }",console =False )
    if cmd =="probe-make":
        path =probe_make ()
        log .ok (f"probe image created: {path }",console =False )
        print (path )
        return 

    model =resolve_model (cli_model )
    log .note (f"resolved vision model: {model !r }")
    if model is None :
        print ("ERRO: cannot resolve the vision model (LLM_VISION_MODEL in .env)",
        file =sys .stderr )
        sys .exit (1 )

    if cmd =="probe-verify":
        if len (pos )<2 :
            print ("Usage: vision_check.py probe-verify <code you read>",file =sys .stderr )
            sys .exit (1 )
        ok =probe_verify (pos [1 ],model )
        log .ok (f"probe verify: {'native'if ok else 'none'}",console =False )
        print (f"VISION_MODE={'native'if ok else 'none'}")
        print (f"VISION_MODEL={model }")
        print ("VISION_SOURCE=probe")
        sys .exit (0 if ok else 2 )

    vision ,source =check (model ,refresh )
    log .ok (f"VISION_MODE={vision } source={source } model={model }",console =False )
    print (f"VISION_MODE={vision }")
    print (f"VISION_MODEL={model }")
    print (f"VISION_SOURCE={source }")
    sys .exit ({"native":0 ,"none":2 }.get (vision ,3 ))


if __name__ =="__main__":
    main ()
