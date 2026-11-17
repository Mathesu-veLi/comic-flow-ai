"""
batch.py — Deterministic batch helpers. Everything here is work an LLM used to do
turn-by-turn (extract covers, fetch + parse fandom wikitext, build montages, write
sidecars, convert) and is now one script call.

Usage:
    python3 scripts/batch.py prepare <raw>... [--wiki-prefix P] [--wiki-title N=Title]
                                      [--series <Nome>] [--collection <N>=<Prefix_> <nums>]
                                      [--no-montage] [--language pt-BR] [--id ID]
    python3 scripts/batch.py wikitext --prefix P N... [--out DIR] [--title N=Title]
    python3 scripts/batch.py sidecars <manifest.json> <covers.json>
    python3 scripts/batch.py convert <slug>.json... [--jobs 2]
    python3 scripts/batch.py extract [--dry-run]

All state of a batch lives in /tmp/comic-flow-ai/lotes/<id>/ (manifest.json, briefs,
montages, wikitext cheat sheets). Exit codes: 0 ok · 1 error/blocked · 2 partial.
"""

import argparse 
import concurrent .futures as cf 
import json 
import os 
import re 
import shutil 
import subprocess 
import sys 
import time 
import urllib .parse 
import urllib .request 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .util import config_compat 
from scripts .cli .progress import log 

LOTES_DIR ="/tmp/comic-flow-ai/lotes"
FANDOM_API ="https://dc.fandom.com/api.php"
UA ="comic-flow-ai/1.0"
COLORS =["red","blue","green","orange","purple","cyan","magenta","yellow"]
MONTAGE_MAX_W =1200 
MAX_FILES =10 



def _record (lote :str ,fase :str ,seconds :float ,**extra )->None :
    """Append a phase timing to LOGS_DIR/batches.jsonl (best effort)."""
    try :
        from scripts .download .download_queue import record_timing 
        record_timing (lote ,fase ,seconds ,extra )
    except Exception :
        pass 


def _cfg ():
    import config 
    return config 



_FIELD_RE =re .compile (
r"^\|\s*([A-Za-z0-9_]+)\s*=(.*?)(?=^\|\s*[A-Za-z0-9_]+\s*=|^\}\}|\Z)",re .M |re .S 
)
_LINK_RE =re .compile (r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
_SECTION_NON_CHAR =re .compile (r"location|item|vehicle|race|species|object|weapon|organi[sz]ation",re .I )


def _strip_markup (text :str )->str :
    text =re .sub (r"<ref[^>]*?/>|<ref[^>]*?>.*?</ref>","",text ,flags =re .S )
    text =re .sub (r"<!--.*?-->","",text ,flags =re .S )
    for _ in range (4 ):
        new =re .sub (r"\{\{[^{}]*\}\}","",text )
        if new ==text :
            break 
        text =new 
    text =_LINK_RE .sub (lambda m :(m .group (2 )or m .group (1 )).strip (),text )
    text =re .sub (r"<br\s*/?>",", ",text ,flags =re .I )
    text =re .sub (r"<[^>]+>","",text )
    text =re .sub (r"'{2,5}","",text )
    return re .sub (r"[ \t]+"," ",re .sub (r"\n{3,}","\n\n",text )).strip ()


def _base_name (target :str )->str :
    """'Richard Grayson (New Earth)' -> 'Richard Grayson'."""
    return re .sub (r"\s*\([^)]*\)\s*$","",target ).strip ()


def _parse_appearing (raw :str )->dict :
    """Appearing1 -> {section: [(link target base, shown text), ...]}."""
    sections :dict ={}
    current ="Characters"
    for line in raw .splitlines ():
        flat =re .sub (r"</?(?:center|div|small)[^>]*>","",line ).strip ()
        head =re .fullmatch (r"(?:'{2,3}(.+?)'{2,3}|<b>(.+?)</b>)\s*:?",flat )
        if head :
            current =(head .group (1 )or head .group (2 )).strip (" :")
            continue 
        for m in _LINK_RE .finditer (line ):
            target =m .group (1 ).strip ()
            if target .lower ().startswith (("file:","category:","image:")):
                continue 
            shown =(m .group (2 )or "").strip ()
            entry =(_base_name (target ),shown )
            if entry not in sections .setdefault (current ,[]):
                sections [current ].append (entry )
    return {k :v for k ,v in sections .items ()if v }


def parse_issue (wikitext :str )->dict :
    fields ={}
    for key ,value in _FIELD_RE .findall (wikitext or ""):
        fields .setdefault (key ,value )
    return {
    "story_title":_strip_markup (fields .get ("StoryTitle1","")),
    "synopsis":_strip_markup (fields .get ("Synopsis1","")),
    "credits":{
    role :_strip_markup (fields .get (f"{role }1_1",""))
    for role in ("Writer","Penciler","Inker","Colorist","Letterer","Editor")
    },
    "date":{k .lower ():_strip_markup (fields .get (k ,""))for k in ("Year","Month","Day")},
    "event":_strip_markup (fields .get ("Event","")),
    "appearing":_parse_appearing (fields .get ("Appearing1","")),
    "has_template":bool (fields ),
    }


def render_cheatsheet (label :str ,page :str ,parsed :dict |None ,error :str ="")->str :
    out =[f"# {label } — wikitext `{page }`"]
    if parsed is None or not parsed .get ("has_template"):
        out .append (f"WIKITEXT: NOT USABLE ({error or 'no infobox fields found'}) — use websearch for this issue.")
        return "\n".join (out )+"\n"
    syn =parsed ["synopsis"]
    out .append (f"StoryTitle1: {parsed ['story_title']or 'EMPTY'}")
    out .append (f"Synopsis1: {'present (%d chars) — full text at the end'%len (syn )if syn else 'EMPTY'}")
    d =parsed ["date"]
    out .append (f"Cover date: Year={d ['year']or '?'} Month={d ['month']or '?'} Day={d ['day']or '?'}")
    out .append (f"Event: {parsed ['event']or '(none)'}")
    for role ,value in parsed ["credits"].items ():
        out .append (f"{role }: {value or '(empty)'}")
    out .append ("Appearing1 — `link target` (shown as):")
    chars ,other =[],[]
    for section ,entries in parsed ["appearing"].items ():
        line ="; ".join (f"{n } (as {s })"if s and s !=n else n for n ,s in entries )
        (other if _SECTION_NON_CHAR .search (section )else chars ).append (f"  [{section }] {line }")
    out .extend (chars or ["  (none parsed)"])
    if other :
        out .append ("  -- not characters (locations/items/…; usable as tags only) --")
        out .extend (other )
    if syn :
        out +=["","## Synopsis1 (full text, English — translate, do not invent)",syn ]
    return "\n".join (out )+"\n"


def fetch_wikitext (title :str )->tuple [str |None ,str ]:
    """(wikitext, error). API only — direct HTML is 403."""
    params ={
    "action":"query","prop":"revisions","rvprop":"content","rvslots":"main",
    "format":"json","formatversion":"2","redirects":"1","titles":title ,
    }
    url =f"{FANDOM_API }?{urllib .parse .urlencode (params )}"
    last =""
    for attempt in range (3 ):
        try :
            req =urllib .request .Request (url ,headers ={"User-Agent":UA })
            with urllib .request .urlopen (req ,timeout =25 )as resp :
                data =json .load (resp )
            page =data ["query"]["pages"][0 ]
            if page .get ("missing"):
                return None ,"page missing"
            return page ["revisions"][0 ]["slots"]["main"]["content"],""
        except Exception as exc :
            last =f"{type (exc ).__name__ }: {exc }"
            time .sleep (1.5 *(attempt +1 ))
    return None ,last 


def issue_number (filename :str )->str :
    m =re .search (r"#\s*(\d+(?:\.\d+)?)",os .path .basename (filename ))
    return m .group (1 )if m else ""


def _page_number (num :str )->str :
    return str (int (num ))if num .isdigit ()else num 


def wikitext_job (prefix :str ,number :str ,overrides :dict ,out_dir :str ,label :str )->dict :
    page =overrides .get (number )or overrides .get (_page_number (number ))or f"{prefix }{_page_number (number )}"
    text ,err =fetch_wikitext (page )
    parsed =parse_issue (text )if text else None 
    sheet =render_cheatsheet (label ,page ,parsed ,err )
    os .makedirs (out_dir ,exist_ok =True )
    safe =re .sub (r"[^A-Za-z0-9._-]+","_",number or "x")
    path =os .path .join (out_dir ,f"wiki_{safe }.txt")
    with open (path ,"w",encoding ="utf-8")as fh :
        fh .write (sheet )
    ok =bool (parsed and parsed .get ("has_template"))
    return {"page":page ,"path":path ,"ok":ok ,"error":err }


def _parse_overrides (items )->dict :
    out ={}
    for item in items or []:
        k ,_ ,v =item .partition ("=")
        if k and v :
            out [k .strip ()]=v .strip ()
    return out 


def _parse_collection (items )->dict :
    """--collection 'IDX=Prefix_ N1 N2 …' -> {idx: (prefix, [numbers])}."""
    out ={}
    for item in items or []:
        idx ,_ ,rest =item .partition ("=")
        parts =rest .split ()
        if not idx .isdigit ()or len (parts )<2 :
            raise ValueError (f"--collection quer 'IDX=Prefix_ N1 N2 …' (recebido: {item !r })")
        out [int (idx )]=(parts [0 ],parts [1 :])
    return out 


def collection_sheet (prefix :str ,numbers :list ,overrides :dict ,out_dir :str ,label :str )->dict :
    """One combined cheat sheet for a collected edition (TPB/Omnibus).

    Fetches every collected issue and concatenates its per-issue sheet into a
    single file, so @issue-researcher reads one document instead of N.
    """
    os .makedirs (out_dir ,exist_ok =True )
    with cf .ThreadPoolExecutor (max_workers =6 )as pool :
        futs =[pool .submit (wikitext_job ,prefix ,n ,overrides ,out_dir ,f"#{n }")for n in numbers ]
        results =[f .result ()for f in futs ]
    sections ,matched ,errors =[],0 ,[]
    for n ,r in zip (numbers ,results ):
        with open (r ["path"],encoding ="utf-8")as fh :
            sections .append (fh .read ())
        matched +=bool (r ["ok"])
        if r ["error"]:
            errors .append (f"#{n }: {r ['error']}")
    path =os .path .join (out_dir ,f"coleta_{label }.txt")
    head =(f"# Coleta — {prefix } ({matched }/{len (numbers )} issues com template)\n")
    if errors :
        head +="\n".join (f"WARN {e }"for e in errors )+"\n"
    with open (path ,"w",encoding ="utf-8")as fh :
        fh .write (head +"\n\n"+"\n\n".join (sections ))
    return {"page":f"{prefix }[{len (numbers )}]","path":path ,"ok":matched >0 ,
    "error":""if matched else f"{len (numbers )} páginas buscadas, nenhuma com template"}


def cmd_wikitext (args )->int :
    log (f"[-->] wikitext: {len (args .numbers )} issue(s) · prefix={args .prefix }")
    out_dir =args .out or os .path .join (LOTES_DIR ,"wikitext-"+time .strftime ("%H%M%S"))
    overrides =_parse_overrides (args .title )
    with cf .ThreadPoolExecutor (max_workers =6 )as pool :
        futs ={n :pool .submit (wikitext_job ,args .prefix ,n ,overrides ,out_dir ,f"#{n }")for n in args .numbers }
        for n ,fut in futs .items ():
            r =fut .result ()
            log (f"{'OK  'if r ['ok']else 'FAIL'} #{n } {r ['page']} -> {r ['path']} {r ['error']}")
    return 0 



def _slug (path :str )->str :
    from scripts .research .research import slug_for 
    return slug_for (path )


def _already_processed (raw :str )->str :
    """Destination path when the CBZ is already in the library, else ''."""
    from scripts import research ,router 
    jp =research .json_path_for (raw )
    if not os .path .exists (jp ):
        return ""
    try :
        with open (jp ,encoding ="utf-8")as fh :
            result =router .resolve (json .load (fh ))
    except Exception :
        return ""
    return result .get ("destination","")if result .get ("error")=="already_processed"else ""


def _run_montage (images :list ,labels :list ,faixa :str ,out_png :str )->str :
    cmd =[sys .executable ,os .path .join (ROOT ,"scripts","mark_image.py"),"montage",*images ,
    "--labels",",".join (labels ),"--colors",",".join (COLORS [i %len (COLORS )]for i in range (len (images ))),
    "--range",faixa ,"--out",out_png ]
    res =subprocess .run (cmd ,capture_output =True ,text =True ,cwd =ROOT )
    if res .returncode !=0 or not os .path .exists (out_png ):
        raise RuntimeError ((res .stderr or res .stdout ).strip ()[-300 :])
    from PIL import Image 
    img =Image .open (out_png ).convert ("RGB")
    if img .width >MONTAGE_MAX_W :
        img =img .resize ((MONTAGE_MAX_W ,max (1 ,int (img .height *MONTAGE_MAX_W /img .width ))))
    out_jpg =os .path .splitext (out_png )[0 ]+".jpg"
    img .save (out_jpg ,"JPEG",quality =85 )
    os .remove (out_png )
    return out_jpg 


def _write_brief (lote_dir :str ,e :dict ,series_info :dict |None =None )->str :
    """One self-contained packet per file: brief + series_info + wikitext sheet
    inline (+ cover sidecar, inline here if it already exists, else appended by
    cmd_sidecars after @cover-reader runs). @issue-researcher reads THIS file only.
    """
    from scripts import research 
    path =os .path .join (lote_dir ,f"brief_{e ['idx']:02d}.md")
    sc_path =os .path .join (config_compat .cache_covers (),e ["slug"]+".meta.json")
    lines =[
    f"# Brief {e ['idx']:02d} — {e ['name']}",
    f"RAW_FILE: {e ['raw']}",
    f"JSON_PATH: {research .json_path_for (e ['raw'])}",
    f"ISSUE_NUMBER_IN_FILENAME: {e ['number']or '(none)'}",
    f"SCAN_BY_FILENAME: {'yes'if e ['scan_guess']else 'no'}",
    f"COVER_SIDECAR: {sc_path }",
    ]
    if not e ["sidecar"]:
        lines .append ("COVER_SIDECAR_STATE: not yet written — the cover reader "
        "(`read_covers.py`) appends the `## Cover sidecar` section to this packet "
        "before you start")
    lang =e .get ("language")or {}
    if lang :
        payload ={
        "language":lang .get ("language",""),
        "language_confidence":lang .get ("confidence",0.0 ),
        "language_pages":list (lang .get ("pages")or []),
        "language_source":lang .get ("source",""),
        }
        accepted =bool (payload ["language"])and not lang .get ("needs_review")
        if accepted :
            lines +=["","## Detected language (copy verbatim into metadata)"]
            lines +=["```json",json .dumps (payload ,indent =2 ,ensure_ascii =False ),"```",
            "Do not re-detect and do not change these values."]
        elif payload ["language"]:
            lines +=["","## Detected language — LOW CONFIDENCE (diagnostic only)"]
            lines +=["```json",json .dumps (payload ,indent =2 ,ensure_ascii =False ),"```",
            "Do NOT copy this guess into metadata.language. Leave the field "
            "empty and report it; the user decides with --language or "
            "`research.py set-language`."]
        else :
            lines +=["","## Detected language — INCONCLUSIVE"]
            lines +=["```json",json .dumps (payload ,indent =2 ,ensure_ascii =False ),"```",
            "Detection found no usable page. Leave metadata.language empty "
            "and report it; the user decides with --language or "
            "`research.py set-language`."]
    lines +=["","## series_info (stable fields — copy verbatim, do not change)"]
    if series_info :
        lines +=["```json",json .dumps (series_info ,indent =2 ,ensure_ascii =False ),"```"]
    else :
        lines .append ("MISSING — run `./scripts/cli/research_cache.sh list` and report; "
        "series-level research is done by the pipeline (`series_info.sh`).")
    wiki =e .get ("wiki")
    lines +=["","## WIKITEXT_SHEET (inline)"]
    if wiki :
        with open (wiki ["path"],encoding ="utf-8")as fh :
            lines .append (fh .read ())
        if not wiki ["ok"]:
            lines .append (f"WIKITEXT_STATUS: not usable ({wiki ['error']or 'no fields'}) — use websearch")
    else :
        lines .append ("(none — research with websearch)")
    if e ["sidecar"]and os .path .exists (sc_path ):
        with open (sc_path ,encoding ="utf-8")as fh :
            lines +=["","## Cover sidecar","","```json",fh .read ().rstrip (),"```"]
    with open (path ,"w",encoding ="utf-8")as fh :
        fh .write ("\n".join (lines )+"\n")
    return path 


def _set_sidecar_section (brief_path :str ,blob :str )->None :
    """Append or replace the `## Cover sidecar` section of a packet (idempotent),
    and drop the now-stale COVER_SIDECAR_STATE placeholder."""
    try :
        with open (brief_path ,encoding ="utf-8")as fh :
            text =fh .read ()
    except OSError :
        return 
    text ="\n".join (line for line in text .split ("\n")if not line .startswith ("COVER_SIDECAR_STATE:"))
    head =text .split ("\n## Cover sidecar\n")[0 ].rstrip ("\n")
    with open (brief_path ,"w",encoding ="utf-8")as fh :
        fh .write (head +"\n\n## Cover sidecar\n\n```json\n"+blob +"\n```\n")


def cmd_prepare (args )->int :
    t_all =time .time ()
    log (f"[-->] prepare: {len (args .files )} file(s)")
    from scripts import research 
    from scripts .conversion .extract_cover import extract_cover 

    files =[os .path .abspath (f )for f in args .files ]
    if len (files )>MAX_FILES :
        log (f"ERROR: max {MAX_FILES } files per batch (got {len (files )})")
        return 1 
    zres =expand_batch_zips ()
    if zres ["expandidos"]:
        log (f"[t] zips-lote expandidos: {zres ['expandidos']} — se um raw vinha de zip, "
        f"use o arquivo extraído em input/<stem>/")
    lote_id =args .id or time .strftime ("%Y%m%d-%H%M%S")
    lote_dir =os .path .join (LOTES_DIR ,lote_id )
    os .makedirs (lote_dir ,exist_ok =True )
    overrides =_parse_overrides (args .wiki_title )
    coleta =_parse_collection (args .collection )
    series_info =None 
    if args .series :
        series_info =research .cache_get (args .series ,"series_info")
        if series_info is None :
            log (f"AVISO: series_info não encontrado no cache para {args .series !r } — o researcher vai parar")

    entries =[]
    override =""
    if getattr (args ,"language",""):
        from scripts .language .detect_language import LanguageDetectionError ,require_language 
        try :
            override =require_language (args .language )
        except LanguageDetectionError as exc :
            log (f"ERROR: {exc }")
            return 1 
    for i ,raw in enumerate (files ,1 ):
        slug =_slug (raw )
        sidecar =os .path .join (config_compat .cache_covers (),slug +".meta.json")
        e ={"idx":i ,"raw":raw ,"name":os .path .basename (raw ),"slug":slug ,
        "number":issue_number (raw ),"sidecar":os .path .exists (sidecar ),
        "scan_guess":research ._is_scan (os .path .basename (raw )),
        "status":"READY","cover":None ,"reason":"","wiki":None }
        if not os .path .exists (raw ):
            reason =("zip expandido como lote — use o raw extraído em input/<stem>/"
            if raw .lower ().endswith (".zip")else "file not found")
            e .update (status ="ERROR",reason =reason )
        else :
            dest =_already_processed (raw )
            if dest :
                e .update (status ="SKIP",reason =f"already processed: {dest }")
        entries .append (e )

    ready =[e for e in entries if e ["status"]=="READY"]

    t0 =time .time ()
    log (f"[t] {time .strftime ('%T')} covers+wikitext start ({len (ready )} files)")
    with cf .ThreadPoolExecutor (max_workers =4 )as pool :
        cover_f ={e ["idx"]:pool .submit (extract_cover ,e ["raw"])for e in ready }
        wiki_f ={}
        if args .wiki_prefix or overrides or coleta :
            for e in ready :
                if e ["idx"]in coleta :
                    cprefix ,cnums =coleta [e ["idx"]]
                    wiki_f [e ["idx"]]=pool .submit (
                    collection_sheet ,cprefix ,cnums ,overrides ,lote_dir ,f"{e ['idx']:02d}")
                elif e ["number"]:
                    wiki_f [e ["idx"]]=pool .submit (
                    wikitext_job ,args .wiki_prefix or "",e ["number"],overrides ,lote_dir ,f"#{e ['number']}")
        for e in ready :
            try :
                e ["cover"]=cover_f [e ["idx"]].result ()
            except Exception as exc :
                e .update (status ="ERROR",reason =f"cover extraction: {exc }")
        for idx ,fut in wiki_f .items ():
            entries [idx -1 ]["wiki"]=fut .result ()
    t_extract =time .time ()-t0 

    montages ={"top":None ,"bottom":None ,"barcode":None }
    t0 =time .time ()
    need =[e for e in entries if e ["status"]=="READY"and not e ["sidecar"]and e ["cover"]]
    if need and not args .no_montage :
        imgs =[e ["cover"]for e in need ]
        labels =[f"{e ['idx']:02d}"for e in need ]
        try :
            montages ["top"]=_run_montage (imgs ,labels ,"top:0.20",os .path .join (lote_dir ,"montagem_top.png"))
            montages ["bottom"]=_run_montage (imgs ,labels ,"bottom:0.20",os .path .join (lote_dir ,"montagem_bottom.png"))
        except Exception as exc :
            log (f"WARN: cover montages failed: {exc }")
        from scripts .conversion .extract_page import extract_page 
        pages ,plabels =[],[]
        for e in need :
            if e ["scan_guess"]:
                continue 
            try :
                pages .append (extract_page (e ["raw"],"last",os .path .join (lote_dir ,"pages",f"{e ['idx']:02d}")))
                plabels .append (f"{e ['idx']:02d}")
            except Exception as exc :
                log (f"WARN: last page of {e ['name']}: {exc }")
        if pages :
            try :
                montages ["barcode"]=_run_montage (pages ,plabels ,"bottom:0.50",
                os .path .join (lote_dir ,"montagem_barcode.png"))
            except Exception as exc :
                log (f"WARN: barcode montage failed: {exc }")
    t_montage =time .time ()-t0 

    t0 =time .time ()
    low_confidence =[]
    language_error =""
    if ready :
        from scripts import detect_language 
        with cf .ThreadPoolExecutor (max_workers =4 )as pool :
            lang_f ={
            e ["idx"]:pool .submit (detect_language .detect_language ,e ["raw"],
            override =override or None )
            for e in ready 
            }
            for e in ready :
                try :
                    result =lang_f [e ["idx"]].result ()
                except detect_language .LanguageDetectionError as exc :
                    language_error =language_error or str (exc )
                    continue 
                except Exception as exc :
                    result ={"language":"","confidence":0.0 ,"pages":[],
                    "source":"default","needs_review":True }
                    log (f"WARN: language detection failed for {e ['name']}: {exc }")
                e ["language"]=result 
                accepted =bool (result .get ("language"))and not result .get ("needs_review")
                if accepted :
                    try :
                        detect_language .write_probe (e ["slug"],result )
                    except OSError as exc :
                        log (f"WARN: language probe not written for {e ['name']}: {exc }")
                    try :
                        research .apply_probe_to_json (e ["raw"],result )
                    except Exception as exc :
                        log (f"WARN: language not written to the research JSON for {e ['name']}: {exc }")
                if result .get ("needs_review"):
                    low_confidence .append (e )
    t_detect =time .time ()-t0 
    if language_error :
        log (f"ERROR: {language_error }")
        return 1 

    for e in entries :
        if e ["status"]=="READY":
            e ["brief"]=_write_brief (lote_dir ,e ,series_info )
    manifest ={"id":lote_id ,"dir":lote_dir ,"files":entries ,"montages":montages ,
    "timing":{"extract_and_wikitext_s":round (t_extract ,1 ),
    "montages_s":round (t_montage ,1 ),
    "detection_s":round (t_detect ,1 )}}
    mpath =os .path .join (lote_dir ,"manifest.json")
    with open (mpath ,"w",encoding ="utf-8")as fh :
        json .dump (manifest ,fh ,indent =2 ,ensure_ascii =False )

    n ={s :sum (1 for e in entries if e ["status"]==s )for s in ("READY","SKIP","ERROR")}
    log (f"[t] {time .strftime ('%T')} done")
    log (f"MANIFEST={mpath }")
    log (f"READY={n ['READY']} SKIP={n ['SKIP']} ERROR={n ['ERROR']}")
    for e in entries :
        wiki ="-"if not e ["wiki"]else ("ok"if e ["wiki"]["ok"]else "FAIL")
        lang =e .get ("language")or {}
        log (f"{e ['idx']:02d} {e ['status']:<5} #{e ['number']or '?':<5} sidecar={'yes'if e ['sidecar']else 'no '} "
        f"scan_by_name={'yes'if e ['scan_guess']else 'no '} wiki={wiki :<4} "
        f"lang={lang .get ('language')or '-':<5} {e ['name']} {e ['reason']}")
    if need and args .no_montage :
        log ("READ_MONTAGES: none (--no-montage)")
    elif need :
        log (f"READ_MONTAGES: top={montages ['top']} bottom={montages ['bottom']} barcode={montages ['barcode']or '-'}")
        log ("MONTAGE_LABELS: "+", ".join (f"{e ['idx']:02d}=#{e ['number']or '?'}"for e in need ))
    else :
        log ("READ_MONTAGES: none (every cover already has a sidecar)"if ready else "READ_MONTAGES: none")
    for e in low_confidence :
        lang =e ["language"]
        confidence =lang .get ("confidence")
        confidence =float (confidence )if isinstance (confidence ,(int ,float ))else 0.0 
        log (f"LOW_CONFIDENCE {e ['idx']:02d} {e ['name']}: language={lang .get ('language')or '-'} "
        f"confidence={confidence :.2f} source={lang .get ('source')or '-'} — review with "
        "--language or `research.py set-language`")
    if not low_confidence :
        log ("LOW_CONFIDENCE: none")
    log (f"TIMING: extract+wikitext {t_extract :.1f}s · montages {t_montage :.1f}s · "
    f"detection {t_detect :.1f}s · total {time .time ()-t_all :.1f}s")
    _record (lote_id ,"preparar",time .time ()-t_all ,files =len (ready ))
    return 0 if n ["ERROR"]==0 else 2 



def cmd_sidecars (args )->int :
    log (f"[-->] sidecars: manifest={os .path .abspath (args .manifest )}")
    from scripts import research 
    with open (args .manifest ,encoding ="utf-8")as fh :
        manifest =json .load (fh )
    with open (args .covers ,encoding ="utf-8")as fh :
        covers =json .load (fh )
    if isinstance (covers ,dict ):
        covers =covers .get ("covers",[])
    by_idx ={e ["idx"]:e for e in manifest ["files"]}
    os .makedirs (config_compat .cache_covers (),exist_ok =True )
    bad =0 
    for c in covers :
        e =by_idx .get (int (c .get ("idx",0 )))
        if not e :
            log (f"ERROR idx={c .get ('idx')} not in manifest")
            bad +=1 
            continue 
        tag =f"{e ['idx']:02d} {e ['name']}"
        if c .get ("ad_page")or c .get ("is_cover")is False :
            log (f"REEXTRACT {tag }: first image is not the cover (ad/splash) — see cover-reading skill, fallback")
            bad +=1 
            continue 
        badge =str (c .get ("badge")or "").strip ().lstrip ("#")
        num =e ["number"]
        if badge and num :
            try :
                same =float (badge )==float (num )
            except ValueError :
                same =badge ==num 
            if not same :
                log (f"MISMATCH {tag }: badge {badge } != filename #{num } — wrong-issue cover, no sidecar written")
                bad +=1 
                continue 
        barcode =re .sub (r"\D","",str (c .get ("barcode")or ""))
        note =""
        scan_group =str (c .get ("scan_group")or "").strip ()
        if scan_group and barcode :
            barcode ,note =""," (barcode dropped: scan)"
        if barcode :
            err =research ._gtin_error (barcode )
            if err :
                note =" (barcode dropped: invalid GTIN check digit)"if "check digit"in err else f" (barcode dropped: {err [:60 ]})"
                barcode =""
        meta ={"badge":badge ,"title":str (c .get ("title")or "").strip (),
        "series":str (c .get ("series")or "").strip (),
        "publisher":str (c .get ("publisher")or "").strip (),"scan_group":scan_group ,
        "barcode":barcode ,"is_cover":True }
        path =os .path .join (config_compat .cache_covers (),e ["slug"]+".meta.json")
        with open (path ,"w",encoding ="utf-8")as fh :
            json .dump (meta ,fh ,indent =2 ,ensure_ascii =False )
        if e .get ("brief"):
            _set_sidecar_section (e ["brief"],json .dumps (meta ,indent =2 ,ensure_ascii =False ))
        log (f"OK        {tag }: badge={badge or '-'} scan={scan_group or '-'} title={meta ['title']or '-'}{note }")
    missing =[e for e in manifest ["files"]if e ["status"]=="READY"and not e ["sidecar"]
    and e ["idx"]not in {int (c .get ('idx',0 ))for c in covers }]
    for e in missing :
        log (f"MISSING   {e ['idx']:02d} {e ['name']}: not in covers.json")
        bad +=1 
    return 0 if bad ==0 else 2 



RAW_EXTS ={".cbr",".cbz",".rar",".pdf",".zip"}
JUNK_EXTS ={".txt",".nfo",".sfv",".log",".cue"}
JUNK_NAMES ={".ds_store","thumbs.db"}
MAX_ZIP_PASSES =10 


def _classify_zip (path ):
    """Classify a zip's members: (raws, non_raws, error). Junk never vetoes.

    raws      — convertible archives (.cbr/.cbz/.rar/.pdf/.zip)
    non_raws  — anything else (images, unknown files); ANY of these next to
                raws makes the zip "misto" (mixed) and expansion is refused
    """
    import zipfile 
    try :
        with zipfile .ZipFile (path )as zf :
            names =zf .namelist ()
    except Exception as exc :
        return [],[],f"zip ilegível: {exc }"
    raws ,other =[],[]
    for name in names :
        base =os .path .basename (name .rstrip ("/"))
        if not base :
            continue 
        low =base .lower ()
        if "__macosx"in name .replace ("\\","/").lower ()or low .startswith ("._")or low in JUNK_NAMES :
            continue 
        ext =os .path .splitext (low )[1 ]
        if ext in JUNK_EXTS :
            continue 
        if ext in RAW_EXTS :
            raws .append (name )
        else :
            other .append (name )
    return raws ,other ,None 


def _expand_zip (path ,dry_run =False ):
    """Extract one batch zip into <its own dir>/<stem>/ and delete it.

    A nested zip therefore lands beside its parent's extraction folder, not at
    the input/ root. Returns (status, detail). The zip is deleted ONLY after
    every raw extracted non-empty; anything short of that keeps the zip on
    disk and reports ERRO.
    """
    import zipfile 
    raws ,other ,err =_classify_zip (path )
    stem =os .path .splitext (os .path .basename (path ))[0 ]
    dest =os .path .join (os .path .dirname (path ),stem )
    if err :
        return "ERROR",err 
    if not raws :
        if other :
            return "KEPT","zip of images (no raws) — extraction stays in converter"
        return "ERROR","empty or junk only — no recognizable raw"
    if other :
        return "IGNORED",f"mixed: {len (raws )} raw(s) + {len (other )} non-raw(s) — human decision"
    if dry_run :
        return "WOULD_EXPAND",f"{len (raws )} raw(s) -> {stem }/"
    targets ={}
    for member in raws :
        parts =member .replace ("\\","/").split ("/")
        base =parts [-1 ]
        if not base or os .path .isabs (member )or ".."in parts :
            return "ERROR",f"unsafe member (zip-slip): {member }"
        target =os .path .join (dest ,base )
        if target in targets .values ():
            return "ERROR",f"name collision between members: {base }"
        if os .path .exists (target ):
            return "ERROR",f"already exists at destination: {stem }/{base }"
        targets [member ]=target 
    os .makedirs (dest ,exist_ok =True )
    try :
        with zipfile .ZipFile (path )as zf :
            for member ,target in targets .items ():
                with zf .open (member )as src ,open (target ,"wb")as fh :
                    shutil .copyfileobj (src ,fh )
    except Exception as exc :
        for target in targets .values ():
            if os .path .exists (target ):
                os .remove (target )
        return "ERRO",f"extração falhou ({exc }) — zip mantido"
    empty =[os .path .basename (t )for t in targets .values ()if os .path .getsize (t )==0 ]
    if empty :
        for target in targets .values ():
            if os .path .exists (target ):
                os .remove (target )
        return "ERRO",f"extração incompleta: {', '.join (empty )} vazio(s) — zip mantido"
    os .remove (path )
    return "EXPANDIU",f"{len (raws )} raw(s) -> {stem }/"


def expand_batch_zips (root =None ,dry_run =False )->dict :
    """Expand every zip-lote under INPUT_DIR (fixpoint: nested zips loop too).

    A *zip-lote* holds ONLY convertible raws (junk such as __MACOSX/.DS_Store
    is ignored). Zips of images are left alone — process_cbz opens them as one
    raw at conversion. Mixed zips (raws + images) are reported and left for a
    human. Returns {"expandidos", "mantidos", "ignorados", "erros"}.
    """
    base =root if root is not None else _cfg ().INPUT_DIR 
    res ={"expandidos":0 ,"mantidos":0 ,"ignorados":0 ,"erros":0 }
    for _ in range (MAX_ZIP_PASSES ):
        zips =sorted (os .path .join (dp ,f )
        for dp ,_dirs ,names in os .walk (base )for f in names 
        if f .lower ().endswith (".zip"))
        changed =0 
        for z in zips :
            status ,detail =_expand_zip (z ,dry_run )
            tag ={"EXPANDIU":"expandidos","EXPANDIRIA":"expandidos",
            "MANTIDO":"mantidos","IGNORADO":"ignorados","ERRO":"erros"}[status ]
            res [tag ]+=1 
            log (f"{status :<10} {os .path .relpath (z ,base )} — {detail }")
            if status in ("EXPANDIU","EXPANDIRIA"):
                changed +=1 
        if dry_run or not changed :
            break 
    return res 


def cmd_extract (args )->int :
    log ("[-->] extract: expanding batch zips"+(" (dry-run)"if getattr (args ,"dry_run",False )else ""))
    res =expand_batch_zips (dry_run =getattr (args ,"dry_run",False ))
    log ("--- zips-lote ---")
    log (f"expandidos: {res ['expandidos']} · mantidos (só imagens): {res ['mantidos']} · "
    f"ignorados (misto): {res ['ignorados']} · erros: {res ['erros']}")
    return 1 if res ["erros"]else 0 



def _validate (jsons :list )->int :
    res =subprocess .run ([os .path .join (ROOT ,"scripts","cli","validate_json.sh"),*jsons ],
    cwd =ROOT ,capture_output =True ,text =True )
    out =(res .stdout +res .stderr ).strip ()
    log (out [-6000 :]if out else "(validar_json: no output)")
    return res .returncode 


def _resolve_raw (raw_file :str ,root :str |None =None )->str :
    """Path of the raw a JSON's `file` names.

    Research JSONs store only the basename, and raws may sit in a subfolder of
    INPUT_DIR — so `join(INPUT_DIR, raw_file)` is not enough (the subfolder was
    dropped and the convert failed). Falls back to a walk; when nothing matches,
    the direct join is returned so process_cbz reports the missing file.
    """
    base_dir =root if root is not None else _cfg ().INPUT_DIR 
    direto =os .path .join (base_dir ,raw_file )
    if os .path .exists (direto ):
        return direto 
    base =os .path .basename (raw_file )
    for dirpath ,_dirs ,names in os .walk (base_dir ):
        if base in names :
            return os .path .join (dirpath ,base )
    return direto 


def _convert_one (raw :str ,jp :str )->tuple [str ,str ,float ]:
    t =time .time ()
    res =subprocess .run ([sys .executable ,os .path .join (ROOT ,"scripts","process_cbz.py"),raw ,jp ],
    cwd =ROOT ,capture_output =True ,text =True )
    out =(res .stdout .strip ().splitlines ()or [""])[-1 ]
    err =(res .stderr .strip ().splitlines ()or [""])[-1 ]
    if res .returncode ==0 and out .startswith ("OK"):
        return "OK",out ,time .time ()-t 
    if "Já processado"in out or "Já processado"in err :
        return "SKIP",out or err ,time .time ()-t 
    return "FAIL",(out or err or f"exit {res .returncode }")[:200 ],time .time ()-t 


def convert_all (pairs :list ,jobs :int ,convert =_convert_one )->list :
    results =[]
    with cf .ThreadPoolExecutor (max_workers =max (1 ,jobs ))as pool :
        futs =[(raw ,jp ,pool .submit (convert ,raw ,jp ))for raw ,jp in pairs ]
        for raw ,jp ,fut in futs :
            status ,msg ,secs =fut .result ()
            results .append ((os .path .basename (raw ),status ,msg ,secs ))
            log (f"{status :<4} {secs :5.1f}s {os .path .basename (raw )} {msg }")
    return results 


def cmd_convert (args )->int :
    log (f"[-->] convert: {len (args .jsons )} JSON(s) · jobs={args .jobs }")
    from scripts import research 
    jsons =[os .path .abspath (j )for j in args .jsons ]
    t0 =time .time ()
    log (f"[t] {time .strftime ('%T')} validate start")
    rc =_validate (jsons )
    log (f"[t] {time .strftime ('%T')} validate end ({time .time ()-t0 :.1f}s) exit={rc }")
    if rc !=0 :
        log ("BLOCKED: validation failed — nothing converted. Fix the JSONs (or answer every [WARN]) and re-run.")
        return 1 
    pairs =[]
    for jp in jsons :
        raw_file =research .load_research (jp ).get ("file","")
        pairs .append ((_resolve_raw (raw_file ),jp ))
    t1 =time .time ()
    log (f"[t] {time .strftime ('%T')} convert start (jobs={args .jobs })")
    results =convert_all (pairs ,args .jobs )
    n ={s :sum (1 for r in results if r [1 ]==s )for s in ("OK","SKIP","FAIL")}
    log (f"CONVERTED={n ['OK']} SKIPPED={n ['SKIP']} FAILED={n ['FAIL']} "
    f"TIMING: validate {t1 -t0 :.1f}s · convert {time .time ()-t1 :.1f}s")
    lote_id =time .strftime ("%Y%m%d-%H%M%S")
    _record (lote_id ,"validar",t1 -t0 ,files =len (jsons ))
    _record (lote_id ,"converter",time .time ()-t1 ,files =len (pairs ),jobs =args .jobs )
    return 0 if n ["FAIL"]==0 else 2 



def main ()->None :
    p =argparse .ArgumentParser (description ="Deterministic batch helpers.")
    sub =p .add_subparsers (dest ="cmd",required =True )

    a =sub .add_parser ("prepare")
    a .add_argument ("files",nargs ="+")
    a .add_argument ("--wiki-prefix",default ="",help ="fandom page prefix, e.g. Nightwing_Vol_4_")
    a .add_argument ("--wiki-title",action ="append",help ="N=Exact_Title override (annuals/specials)")
    a .add_argument ("--collection",action ="append",default =[],
    help ="IDX=Prefix_ N1 N2 … — one combined sheet for a collected edition (TPB/Omnibus)")
    a .add_argument ("--series",default ="",
    help ="series name: inlines the cached series_info into every brief")
    a .add_argument ("--no-montage",action ="store_true",help ="skip image montages (VISION_MODE=none)")
    a .add_argument ("--language",default ="",
    help ="supported BCP 47 edition-language override; skips Tesseract detection")
    a .add_argument ("--id",default ="")
    a .set_defaults (fn =cmd_prepare )

    w =sub .add_parser ("wikitext")
    w .add_argument ("numbers",nargs ="+")
    w .add_argument ("--prefix",required =True )
    w .add_argument ("--title",action ="append")
    w .add_argument ("--out",default ="")
    w .set_defaults (fn =cmd_wikitext )

    s =sub .add_parser ("sidecars")
    s .add_argument ("manifest")
    s .add_argument ("covers")
    s .set_defaults (fn =cmd_sidecars )

    c =sub .add_parser ("convert")
    c .add_argument ("jsons",nargs ="+")
    c .add_argument ("--jobs",type =int ,default =2 )
    c .set_defaults (fn =cmd_convert )

    d =sub .add_parser ("extract")
    d .add_argument ("--dry-run",action ="store_true",help ="classify only, extract nothing")
    d .set_defaults (fn =cmd_extract )

    args =p .parse_args ()
    log (f"[-->] batch {args .cmd }")
    try :
        code =args .fn (args )
        log (f"[{' OK'if code ==0 else 'WARN'}] batch {args .cmd } finished (exit {code })")
        sys .exit (code )
    except Exception as exc :
        log (f"[ERROR] batch {args .cmd }: {type (exc ).__name__ }: {exc }")
        print (f"ERROR: {type (exc ).__name__ }: {exc }",file =sys .stderr )
        sys .exit (1 )


if __name__ =="__main__":
    main ()
