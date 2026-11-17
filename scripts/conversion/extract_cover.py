"""
extract_cover.py — Cover extraction for comic-flow-ai.

Usage:
    python3 scripts/extract_cover.py <raw_file>

Stdout (one line on success):
    /path/to/cache/covers/<slug>.jpg

On error:
    ERRO: <message>

This script only extracts and caches the first image as a JPEG.
Classification (cover vs. ad page, scan-group logo detection) is done by
`scripts/read_covers.py` with the configured vision model, only when
`VISION_MODE=native` (see scripts/vision_check.py).

If the cover reader determines the first image is an ad page, it calls:
    python3 scripts/extract_cover.py --rename-ad <ad_name> <raw_file>
to rename the ad inside the archive (zzz_scan_ad_ prefix) and re-extract
the real cover, updating the cache.
"""

import argparse 
import os 
import shutil 
import subprocess 
import sys 
import tempfile 
import zipfile 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
from scripts .util import config_compat 
from scripts .research .research import slug_for 
from scripts .util .logger import get_logger 

SUPPORTED_IMAGE_EXTS ={".jpg",".jpeg",".png",".gif",".webp",".bmp",".tiff"}



def _is_zip_file (path :str )->bool :
    """Check if a file is a ZIP archive by reading magic bytes."""
    try :
        with open (path ,"rb")as f :
            header =f .read (4 )
        return header ==b'PK\x03\x04'
    except Exception :
        return False 



def _image_files_sorted (names :list )->list :
    return sorted (n for n in names if os .path .splitext (n .lower ())[1 ]in SUPPORTED_IMAGE_EXTS )


def _extract_first_from_zip (archive_path :str ,dest_dir :str ):
    with zipfile .ZipFile (archive_path )as zf :
        names =_image_files_sorted (zf .namelist ())
        if not names :
            raise RuntimeError ("No images found in archive.")
        first =names [0 ]
        extracted =os .path .join (dest_dir ,os .path .basename (first ))
        with zf .open (first )as src ,open (extracted ,"wb")as dst :
            dst .write (src .read ())
    return extracted ,names 


def _extract_first_from_rar (archive_path :str ,dest_dir :str ):
    result =subprocess .run (
    ["unrar","lb",archive_path ],
    capture_output =True ,text =True ,
    )
    names =_image_files_sorted (result .stdout .splitlines ())
    if not names :
        raise RuntimeError (f"No images found in RAR archive. {result .stderr .strip ()}")
    first =names [0 ]
    extracted =os .path .join (dest_dir ,os .path .basename (first ))
    subprocess .run (
    ["unrar","e","-o+","-p-",archive_path ,first ,dest_dir ],
    capture_output =True ,
    )
    if not os .path .exists (extracted ):
        raise RuntimeError (f"Failed to extract {first } from RAR archive.")
    return extracted ,names 


def _extract_first_from_pdf (archive_path :str ,dest_dir :str ):
    try :
        from pdf2image import convert_from_path 
    except ImportError :
        raise RuntimeError ("pdf2image not installed. Activate the venv and run: pip install -r requirements.txt")
    pages =convert_from_path (archive_path ,first_page =1 ,last_page =1 ,dpi =300 )
    if not pages :
        raise RuntimeError ("Could not render PDF page 1.")
    out =os .path .join (dest_dir ,"page_0001.jpg")
    pages [0 ].save (out ,"JPEG")
    return out ,["page_0001.jpg"]


def _extract_first_image (raw_file :str ,dest_dir :str ):
    """Returns (image_path, all_names, archive_type)."""
    ext =os .path .splitext (raw_file )[1 ].lower ()
    if ext ==".pdf":
        img ,names =_extract_first_from_pdf (raw_file ,dest_dir )
        return img ,names ,"pdf"
    if _is_zip_file (raw_file ):
        img ,names =_extract_first_from_zip (raw_file ,dest_dir )
        return img ,names ,"zip"
    else :
        img ,names =_extract_first_from_rar (raw_file ,dest_dir )
        return img ,names ,"rar"


def _save_jpeg (src_path :str ,dest_path :str )->None :
    try :
        from PIL import Image 
        img =Image .open (src_path )
        if img .mode !="RGB":
            img =img .convert ("RGB")
        img .save (dest_path ,"JPEG",quality =90 )
    except ImportError :
        shutil .copy2 (src_path ,dest_path )



def _rename_ad_in_zip (archive_path :str ,ad_name :str ,new_name :str )->None :
    tmp =archive_path +".tmp_rename"
    with zipfile .ZipFile (archive_path )as src_zf ,zipfile .ZipFile (tmp ,"w",zipfile .ZIP_DEFLATED )as dst_zf :
        for item in src_zf .infolist ():
            data =src_zf .read (item .filename )
            dst_zf .writestr (new_name if item .filename ==ad_name else item ,data )
    os .replace (tmp ,archive_path )


def _rename_ad_in_rar (archive_path :str ,ad_name :str ,new_name :str )->None :
    """Repack RAR as ZIP with the ad page renamed."""
    result =subprocess .run (
    ["unrar","lb",archive_path ],capture_output =True ,text =True ,
    )
    all_names =_image_files_sorted (result .stdout .splitlines ())
    if not all_names :
        raise RuntimeError (f"No images found in RAR archive. {result .stderr .strip ()}")
    with tempfile .TemporaryDirectory ()as tmp :
        subprocess .run (
        ["unrar","e","-o+","-p-",archive_path ,tmp ],
        capture_output =True ,
        )
        if not os .listdir (tmp ):
            raise RuntimeError ("Failed to extract RAR archive for ad rename.")
        new_archive =archive_path +".tmp_cbz"
        with zipfile .ZipFile (new_archive ,"w",zipfile .ZIP_DEFLATED )as zf :
            for name in sorted (os .listdir (tmp )):
                src =os .path .join (tmp ,name )
                zf .write (src ,new_name if name ==os .path .basename (ad_name )else name )
        os .replace (new_archive ,archive_path )



def extract_cover (raw_file :str )->str :
    """
    Extract the first image from the archive and cache it as a JPEG.
    Returns the absolute cache path.
    Idempotent: returns the cached path if it already exists.
    """
    log =get_logger ()
    slug =slug_for (raw_file )
    cache_path =os .path .join (config_compat .cache_covers (),f"{slug }.jpg")
    log .step (f"extract_cover: {os .path .basename (raw_file )} -> {slug }.jpg",console =False )

    if os .path .exists (cache_path ):
        log .ok (f"cover already cached: {cache_path }",console =False )
        return cache_path 

    os .makedirs (config_compat .cache_covers (),exist_ok =True )
    log .note (f"extracting first page from {os .path .basename (raw_file )}")

    with tempfile .TemporaryDirectory ()as tmp :
        image_path ,_all_names ,_archive_type =_extract_first_image (raw_file ,tmp )
        log .note (f"archive type={_archive_type }, first image={os .path .basename (image_path )}")
        _save_jpeg (image_path ,cache_path )

    log .ok (f"cover saved: {cache_path }",console =False )
    return cache_path 


def rename_ad_and_reextract (raw_file :str ,ad_name :str )->str :
    """
    Called by the agent when see_image classifies the first image as an ad.
    Renames the ad inside the archive with zzz_scan_ad_ prefix, then
    re-extracts the second image as the real cover, updates the cache.
    Returns the new cache path.
    """
    log =get_logger ()
    slug =slug_for (raw_file )
    cache_path =os .path .join (config_compat .cache_covers (),f"{slug }.jpg")
    new_ad_name ="zzz_scan_ad_"+os .path .basename (ad_name )
    log .step (f"rename ad '{os .path .basename (ad_name )}' -> '{new_ad_name }' "
    f"in {os .path .basename (raw_file )}",console =False )

    if _is_zip_file (raw_file ):
        log .note ("repacking ZIP/CBZ with renamed ad page")
        _rename_ad_in_zip (raw_file ,ad_name ,new_ad_name )
    else :
        log .note ("repacking RAR/CBR as ZIP with renamed ad page")
        _rename_ad_in_rar (raw_file ,ad_name ,new_ad_name )

    if _is_zip_file (raw_file ):
        with zipfile .ZipFile (raw_file )as zf :
            names =[n for n in _image_files_sorted (zf .namelist ())
            if not os .path .basename (n ).startswith ("zzz_")]
            if not names :
                raise RuntimeError ("No cover image found after ad rename.")
            with tempfile .TemporaryDirectory ()as tmp :
                img_path =os .path .join (tmp ,"cover"+os .path .splitext (names [0 ])[1 ])
                with zf .open (names [0 ])as src ,open (img_path ,"wb")as dst :
                    dst .write (src .read ())
                _save_jpeg (img_path ,cache_path )
    else :
        result =subprocess .run (["unrar","lb",raw_file ],capture_output =True ,text =True )
        names =[n for n in _image_files_sorted (result .stdout .splitlines ())
        if not os .path .basename (n ).startswith ("zzz_")]
        if not names :
            raise RuntimeError ("No cover image found after ad rename.")
        with tempfile .TemporaryDirectory ()as tmp :
            subprocess .run (["unrar","e","-o+","-p-",raw_file ,names [0 ],tmp ],capture_output =True )
            img_path =os .path .join (tmp ,os .path .basename (names [0 ]))
            if not os .path .exists (img_path ):
                raise RuntimeError (f"Failed to extract cover {names [0 ]} from RAR archive.")
            _save_jpeg (img_path ,cache_path )

    log .ok (f"cover re-extracted: {cache_path }",console =False )
    return cache_path 



def main ():
    parser =argparse .ArgumentParser (
    description ="Extract cover image from a raw comic archive."
    )
    parser .add_argument ("file",help ="Path to the raw file")
    parser .add_argument (
    "--rename-ad",
    metavar ="AD_NAME",
    help ="Internal filename of the ad page to rename; re-extracts real cover after",
    )
    args =parser .parse_args ()

    log =get_logger ()
    log .step (f"extract_cover CLI: {args .file } "
    f"{'(--rename-ad '+args .rename_ad +')'if args .rename_ad else ''}".rstrip (),
    console =False )
    if not os .path .exists (args .file ):
        log .error (f"file not found: {args .file }",console =False )
        print (f"ERRO: File not found: {args .file }")
        sys .exit (1 )

    try :
        if args .rename_ad :
            cover_path =rename_ad_and_reextract (args .file ,args .rename_ad )
        else :
            cover_path =extract_cover (args .file )
        print (cover_path )
    except Exception as e :
        log .error (f"{type (e ).__name__ }: {e }",console =False )
        print (f"ERRO: {e }")
        sys .exit (1 )


if __name__ =="__main__":
    main ()
