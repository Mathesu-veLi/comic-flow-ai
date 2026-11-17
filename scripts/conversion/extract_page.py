"""
extract_page.py — Extract a single page from a raw comic file.

Usage:
    python3 scripts/extract_page.py <raw_file> <page|last> [--out DIR]
    python3 scripts/extract_page.py <raw_file> --info

Stdout (one line on success):
    /path/to/extracted_page.jpg

On error:
    ERRO: <message>

Rules this exists for:
- Internal archive paths contain spaces — NEVER pipe `7z l`/`unrar lb`
  output through `awk '{print $NF}'`. Names are passed to the extractor as
  list arguments, never split on whitespace.
- Default output dir is /tmp/comic-flow-ai/paginas (recreated on demand).

Page numbering is 1-based over the sorted image list (same order used by
extract_cover.py). `last` (or -1) is the final page.
"""

import argparse 
import os 
import subprocess 
import sys 
import zipfile 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
import config 
from scripts .util .logger import get_logger 

SUPPORTED_IMAGE_EXTS ={".jpg",".jpeg",".png",".gif",".webp",".bmp",".tiff"}
DEFAULT_OUT_DIR ="/tmp/comic-flow-ai/paginas"


def _is_zip_file (path :str )->bool :
    try :
        with open (path ,"rb")as f :
            return f .read (4 )==b"PK\x03\x04"
    except Exception :
        return False 


def _image_files_sorted (names ):
    imgs =[n for n in names if os .path .splitext (n .lower ())[1 ]in SUPPORTED_IMAGE_EXTS ]
    import re 
    return sorted (imgs ,key =lambda n :[int (t )if t .isdigit ()else t .lower ()
    for t in re .split (r"(\d+)",n )])



def _list_names (raw_file :str ):
    ext =os .path .splitext (raw_file )[1 ].lower ()
    if ext ==".pdf":
        count =None 
        for mod in ("pypdf","PyPDF2"):
            try :
                reader =__import__ (mod ).PdfReader (raw_file )
                count =len (reader .pages )
                break 
            except Exception :
                continue 
        if not count :
            raise RuntimeError ("Não foi possível contar as páginas do PDF (pypdf ausente).")
        return [f"page_{i :04d}"for i in range (1 ,count +1 )]
    if _is_zip_file (raw_file ):
        with zipfile .ZipFile (raw_file )as zf :
            return _image_files_sorted (zf .namelist ())
    result =subprocess .run (["unrar","lb",raw_file ],capture_output =True ,text =True )
    names =_image_files_sorted (result .stdout .splitlines ())
    if not names :
        raise RuntimeError (f"Sem imagens no arquivo. {result .stderr .strip ()}")
    return names 


def _extract (raw_file :str ,name :str ,dest_dir :str )->str :
    ext =os .path .splitext (raw_file )[1 ].lower ()
    if ext ==".pdf":
        try :
            from pdf2image import convert_from_path 
        except ImportError :
            raise RuntimeError ("pdf2image ausente — ative o .venv e pip install -r requirements.txt")
        page_no =int (name .split ("_")[1 ])
        pages =convert_from_path (raw_file ,first_page =page_no ,last_page =page_no ,dpi =150 )
        if not pages :
            raise RuntimeError (f"Página {page_no } do PDF não pôde ser renderizada.")
        out =os .path .join (dest_dir ,f"page_{page_no :04d}.jpg")
        pages [0 ].save (out ,"JPEG")
        return out 

    dest_name =f"page_{os .path .basename (name )}"
    dest_path =os .path .join (dest_dir ,dest_name )

    if _is_zip_file (raw_file ):
        with zipfile .ZipFile (raw_file )as zf :
            with zf .open (name )as src ,open (dest_path ,"wb")as dst :
                dst .write (src .read ())
    else :
        subprocess .run (
        ["unrar","e","-o+","-p-",raw_file ,name ,dest_dir ],
        capture_output =True ,
        )
        produced =os .path .join (dest_dir ,os .path .basename (name ))
        if produced !=dest_path :
            if not os .path .exists (produced ):
                raise RuntimeError (f"Falha ao extrair {name } do RAR.")
            os .replace (produced ,dest_path )

    if not os .path .exists (dest_path ):
        raise RuntimeError (f"Falha ao extrair {name }.")
    return dest_path 


def page_count (raw_file :str )->int :
    """Number of image pages in a raw comic file (1-based page addressing)."""
    return len (_list_names (raw_file ))


def extract_page (raw_file :str ,page ,out_dir :str )->str :
    log =get_logger ()
    log .step (f"extract_page: {os .path .basename (raw_file )} page={page }",console =False )
    names =_list_names (raw_file )
    if not names :
        raise RuntimeError ("Sem imagens no arquivo.")
    log .note (f"archive has {len (names )} page(s)")

    if page in ("last",-1 ):
        idx =len (names )
    else :
        idx =int (page )
        if idx <1 or idx >len (names ):
            raise RuntimeError (f"Página {idx } fora do intervalo 1..{len (names )}.")

    name =names [idx -1 ]
    os .makedirs (out_dir ,exist_ok =True )
    log .note (f"extracting index {idx }/{len (names )}: {name }")
    out =_extract (raw_file ,name ,out_dir )
    log .ok (f"page extracted: {out }",console =False )
    return out 


def main ():
    parser =argparse .ArgumentParser (description ="Extract one page from a raw comic file.")
    parser .add_argument ("file",help ="Path to the raw file")
    parser .add_argument ("page",nargs ="?",default ="1",help ="1-based page number or 'last'")
    parser .add_argument ("--out",default =DEFAULT_OUT_DIR ,help =f"Output dir (default {DEFAULT_OUT_DIR })")
    parser .add_argument ("--info",action ="store_true",help ="Print image count and exit")
    args =parser .parse_args ()

    log =get_logger ()
    log .step (f"extract_page CLI: {args .file } page={args .page } "
    f"{'--info'if args .info else ''}".rstrip (),console =False )
    if not os .path .exists (args .file ):
        log .error (f"file not found: {args .file }",console =False )
        print (f"ERRO: File not found: {args .file }")
        sys .exit (1 )

    try :
        if args .info :
            names =_list_names (args .file )
            log .ok (f"info: {len (names )} image(s)",console =False )
            print (f"IMAGENS: {len (names )}")
            for n in names :
                print (n )
            return 
        path =extract_page (args .file ,args .page ,args .out )
        print (path )
    except Exception as e :
        log .error (f"{type (e ).__name__ }: {e }",console =False )
        print (f"ERRO: {e }")
        sys .exit (1 )


if __name__ =="__main__":
    main ()
