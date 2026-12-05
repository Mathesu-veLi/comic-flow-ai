"""dl_mega.py — Mega via `megadl` (megatools). One temp dir per item: megadl picks the file
name, we validate and rename. `mega.py` (pip) is NOT used: it breaks on Python 3.14+."""

import glob 
import os 
import shutil 
import subprocess 
import tempfile 

from scripts .taxonomy import constants as C 
from scripts .download .dl_common import DownloadError ,downloads_dir 
from scripts .download .dl_source import mega_parts 

HINT ="megadl not found — install: sudo pacman -S megatools"


def requires ():
    return None if shutil .which ("megadl")else HINT 


def download (url :str ,part :str ,label :str ="",verbose :bool =False )->None :
    ident =mega_parts (url )
    if not ident :
        if "/folder/"in url or "#F!"in url :
            raise DownloadError ("Mega folder not supported (use the link to each file)",retry =False )
        raise DownloadError ("invalid Mega link (expected #!ID!KEY or /file/ID#KEY)",retry =False )
    if requires ():
        raise DownloadError (HINT ,retry =False )
    tmp =tempfile .mkdtemp (prefix ="mega-",dir =downloads_dir ())
    try :
        try :
            res =subprocess .run (["megadl","--path",tmp ,url ],capture_output =True ,text =True ,
            timeout =C .DOWNLOAD_TIMEOUT )
        except subprocess .TimeoutExpired as exc :
            raise DownloadError ("megadl exceeded time limit")from exc 
        files =[f for f in glob .glob (os .path .join (tmp ,"*"))if os .path .isfile (f )
        and not os .path .basename (f ).startswith (".megatmp")]
        if res .returncode !=0 or len (files )!=1 :
            tail =(res .stderr or res .stdout or "").strip ().splitlines ()[-1 :]or ["no output"]
            raise DownloadError (f"megadl falhou: {tail [0 ][:160 ]}")
        shutil .move (files [0 ],part )
    finally :
        shutil .rmtree (tmp ,ignore_errors =True )
