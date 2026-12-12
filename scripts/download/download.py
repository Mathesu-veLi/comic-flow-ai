"""
download.py — download comics from a link straight into INPUT_DIR (the pipeline processes them next).

Usage:
    python3 scripts/download/download.py <source> [--series "Name"] [--volume YYYY] [--dry-run] [--redo]
                                      [--ids 1-12,15] [--dir /path/in/share] [--verbose]

<source>: saved forum page (.html, "Save page as…" — recommended), the topic URL, or a TeraBox share link.
Each edition becomes `<Series>#NNN (<Year>).cbr|cbz|pdf` (extension from the file's magic bytes);
TeraBox files keep their own name. Already-downloaded and already-in-library issues are skipped
(`--redo` ignores both). Re-running the same source resumes: the disk is the truth, only links,
attempts and failure reasons live in <DATA_DIR>/downloads/<id>.json.

Output: one line per file ([ OK] / [WARN] / [ERROR]); then DOWNLOAD_ID=<id> and
SUMMARY: ok N · skipped N · failed N. Exit 0 ok · 1 usage/fatal · 2 some downloads failed ·
3 needs an answer (a `QUESTION:` line was printed).
"""

import argparse 
import os 
import sys 
import time 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .download import dl_4shared ,dl_common as K ,dl_source as F ,dl_mediafire ,dl_mega ,dl_terabox 
from scripts .cli .progress import log 

HOSTS ={"mediafire":dl_mediafire ,"mega":dl_mega ,"4shared":dl_4shared ,"terabox":dl_terabox }
QUESTION_PAGE =("could not read the forum page (or it has no edit blocks). Save it with "
"'Save page as…' (Method A, docs/download.md) and provide the .html path")


class Question (Exception ):
    pass 


def _cfg ():
    import config 
    return config 


def plan_page (text :str ,args )->tuple :
    """-> (dl_id, state_meta, rows). Raises Question when the series cannot be determined."""
    source =F .parse_page (text ,args .series or "",args .volume or "")
    if not source .items and not source .ignored :
        raise Question (QUESTION_PAGE )
    if not source .series :
        raise Question ("what is the series name (e.g. \"Batman\")? Re-run with --series \"Name\" [--volume YYYY]")
    if args .ids :
        F .apply_ids (source ,args .ids )
    for lab in source .duplicates :
        log (f"[WARN] duplicate label on page: {lab } (only the first will be used)")
    for lab ,url ,why in source .ignored :
        log (f"[WARN] {why } in edit block: {lab } → {K .sanitize (url .split ('/')[2 ]if '//'in url else url )}")
    indir =K .input_dir ()
    index =[]if args .redo else F .library_index (_cfg ().LIBRARY_DIR )
    rows =[]
    for it in source .items :
        row ={"label":it .label ,"host":it .host ,"name":it .name ,"url":it .url ,"size":0 ,
        "action":"download","reason":""}
        if not args .redo :
            if K .find_valid (indir ,it .name ):
                row .update (action ="skip",reason ="already in input")
            elif F .in_library (it ,source .series ,source .volume ,index ):
                row .update (action ="skip",reason ="already in library")
        rows .append (row )
    key ="|".join ([source .series ,source .volume ]+sorted (r ["url"]for r in rows ))
    meta ={"type":"html","series":source .series ,"volume":source .volume ,"anomalies":len (source .duplicates )
    +len (source .ignored )}
    return K .download_id (key ),meta ,rows 


def plan_terabox (url :str ,args )->tuple :
    share =dl_terabox .open_file (url ,args .dir or "")
    indir =K .input_dir ()
    rows =[]
    for r in share .remotes :
        row ={"label":r .name ,"host":"terabox","name":r .stem ,"url":"","size":r .size ,
        "action":"download","reason":"","remote":r }
        have =K .find_valid (indir ,r .stem )if not args .redo else None 
        if have and r .size and os .path .getsize (have )==r .size :
            row .update (action ="skip",reason ="already in input")
        rows .append (row )
    for name ,why in share .skipped :
        rows .append ({"label":name ,"host":"terabox","name":K .sanitize (K .stem_of (name )),"url":"",
        "size":0 ,"action":"skip","reason":why })
    return K .download_id ("terabox:"+share .surl ),{"type":"terabox","surl":share .surl },rows ,share 


def print_table (rows :list )->None :
    log (f"[-->] plan: {len (rows )} item(s)")
    for n ,r in enumerate (rows ,1 ):
        act ="download"if r ["action"]=="download"else f"skip ({r ['reason']})"
        log (f"  {n :>3}  {r ['label'][:28 ]:<28} {r ['host']:<9} {r ['name']}  → {act }")


def _fetch_page (url :str )->str :
    r =K .cf_get (url ,timeout =60 ,allow_redirects =True )
    if r .status_code !=200 :
        raise Question (QUESTION_PAGE )
    return r .text 


def _download_one (row :dict ,share ,indir :str ,verbose :bool )->str :
    part =os .path .join (indir ,row ["name"]+".part")
    host ,url ,label =row ["host"],row ["url"],row ["name"]

    def attempt ():
        if host =="mediafire":
            dl_mediafire .download (url ,part ,label ,verbose =verbose )
        elif host =="4shared":
            dl_4shared .download (url ,part ,label ,verbose =verbose )
        elif host =="mega":
            dl_mega .download (url ,part ,label ,verbose =verbose )
        elif host =="terabox":
            dl_terabox .download (share ,row ["remote"],part ,label ,verbose =verbose )
        else :
            raise K .DownloadError (f"host not supported: {host }",retry =False )
        try :
            return K .finalize (part ,row ["name"],indir )
        except K .DownloadError :
            for p in (part ,part +".aria2"):
                if os .path .exists (p ):
                    os .remove (p )
            raise 

    return K .with_retries (attempt ,label ,verbose )


def _drop_stale (indir :str ,name :str ,keep :str )->None :
    """--redo: remove other-extension leftovers with the same stem."""
    from scripts .download .download_queue import EXTS 
    for ext in EXTS :
        p =os .path .join (indir ,name +ext )
        if os .path .isfile (p )and os .path .abspath (p )!=os .path .abspath (keep ):
            os .remove (p )


def run (rows :list ,dl_id :str ,meta :dict ,share ,args )->int :
    indir =K .input_dir ()
    todo =[r for r in rows if r ["action"]=="download"]
    state =K .load_state (dl_id )
    state .update (meta )
    state ["source"]=args .source 
    items =state .setdefault ("items",{})
    for r in rows :
        e =items .setdefault (r ["name"],{"attempts":0 })
        e .update (host =r ["host"],label =r ["label"])
        if r ["url"]:
            e ["url"]=r ["url"]
        if r .get ("remote"):
            e ["fs_id"]=r ["remote"].fs_id 
    ok =skipped =failed =0 
    missing ={}
    for host in {r ["host"]for r in todo }:
        hint =HOSTS [host ].requires ()
        if hint :
            missing [host ]=hint 
            log (f"[ERROR] {hint }")
    try :
        K .check_space (indir ,sum (r ["size"]for r in todo ))
    except K .DownloadError as exc :
        log (f"[ERROR] {exc .reason }")
        return 1 
    if "4shared"in {r ["host"]for r in todo }:
        log ("[WARN] 4shared is best-effort (not validated)")
    for r in rows :
        if r ["action"]=="skip":
            skipped +=1 
            items [r ["name"]].update (status ="skipped",reason =r ["reason"])
    for i ,r in enumerate (todo ,1 ):
        e =items [r ["name"]]
        if r ["host"]in missing :
            failed +=1 
            e .update (status ="failed",reason =missing [r ["host"]])
            log (f"[ERROR] {r ['name']}: {missing [r ['host']]}")
            continue 
        if args .verbose :
            log (f"[-->] {i }/{len (todo )} {r ['name']} ({r ['host']})")
        e ["attempts"]=e .get ("attempts",0 )+1 
        t0 =time .time ()
        try :
            final =_download_one (r ,share ,indir ,args .verbose )
            if args .redo :
                _drop_stale (indir ,r ["name"],final )
            ok +=1 
            e .update (status ="ok",reason ="",file =os .path .basename (final ))
            log (f"[ OK] {os .path .basename (final )} ({os .path .getsize (final )/1024 /1024 :.1f} MB, {time .time ()-t0 :.0f}s)")
        except K .DownloadError as exc :
            failed +=1 
            why =K .redact (exc .reason ,K_secret ())
            e .update (status ="failed",reason =why )
            log (f"[ERROR] {r ['name']}: {why }")
        K .save_state (dl_id ,state )
        if i <len (todo ):
            K .pause_between_items ()
    K .save_state (dl_id ,state )
    log (f"DOWNLOAD_ID={dl_id }")
    log (f"SUMMARY: ok {ok } · skipped {skipped } · failed {failed }")
    return 2 if failed else 0 


def K_secret ()->str :
    try :
        return dl_terabox .ndus ()
    except Exception :
        return ""


def build_parser ()->argparse .ArgumentParser :
    p =argparse .ArgumentParser (prog ="download.sh",description ="Downloads comics from a link into INPUT_DIR.")
    p .add_argument ("source",help ="saved forum .html, topic URL, or TeraBox folder link")
    p .add_argument ("--series",default ="",help ="series name (when the page title is not usable)")
    p .add_argument ("--volume",default ="",help ="volume start year (YYYY)")
    p .add_argument ("--dry-run",action ="store_true",help ="only show the plan")
    p .add_argument ("--redo",action ="store_true",help ="ignores what already exists in input/ and the library")
    p .add_argument ("--ids",default ="",help ="only these numbered issues, e.g. 1-12,15 (HTML sources)")
    p .add_argument ("--dir",default ="",help ="TeraBox: folder inside the share (overrides detected root)")
    p .add_argument ("--verbose",action ="store_true",help ="shows each step for each file")
    return p 


def main (argv =None )->int :
    args =build_parser ().parse_args (argv )
    try :
        src =os .path .expanduser (args .source )
        share =None 
        if os .path .isfile (src ):
            dl_id ,meta ,rows =plan_page (F .read_source (src ),args )
        elif args .source .lower ().startswith (("http://","https://")):
            if F .host_of (args .source )=="terabox":
                if args .ids :
                    log ("[WARN] --ids only applies to forum pages; ignored on TeraBox")
                dl_id ,meta ,rows ,share =plan_terabox (args .source ,args )
            else :
                dl_id ,meta ,rows =plan_page (_fetch_page (args .source ),args )
        else :
            log (f"[ERROR] source not found: {args .source }")
            return 1 
    except Question as q :
        log (f"QUESTION: {q }")
        return 3 
    except K .DownloadError as exc :
        log (f"[ERROR] {K .redact (exc .reason ,K_secret ())}")
        return 1 
    except Exception as exc :
        log (f"[ERROR] {type (exc ).__name__ }: {K .redact (str (exc )[:200 ],K_secret ())}")
        return 1 
    if not rows :
        log ("[ERROR] no items to download from source")
        return 1 
    print_table (rows )
    if args .dry_run :
        log (f"DOWNLOAD_ID={dl_id }")
        log (f"DRY-RUN: download {sum (r ['action']=='download'for r in rows )} · "
        f"skip {sum (r ['action']=='skip'for r in rows )}")
        return 0 
    return run (rows ,dl_id ,meta ,share ,args )


if __name__ =="__main__":
    sys .exit (main ())
