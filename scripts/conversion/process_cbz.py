"""
process_cbz.py — CBZ conversion pipeline for comic-flow-ai.

Usage:
    python3 scripts/process_cbz.py <raw_file> <slug>.json
"""

import json 
import os 
import re 
import shutil 
import subprocess 
import sys 
import tempfile 
import zipfile 
from xml .etree import ElementTree as ET 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
import scripts .routing .router as router 
import scripts .research .research as research 
from scripts .taxonomy import series_registry 
from scripts .util .logger import get_logger 
from scripts .taxonomy .constants import Status 

SUPPORTED_IMAGE_EXTS ={".jpg",".jpeg",".png",".gif",".webp",".bmp",".tiff"}



def _is_zip_file (path :str )->bool :
    """Check if a file is a ZIP archive by reading magic bytes."""
    try :
        with open (path ,"rb")as f :
            header =f .read (4 )
        return header ==b'PK\x03\x04'
    except Exception :
        return False 



def _image_files (names ):
    return [n for n in names if os .path .splitext (n .lower ())[1 ]in SUPPORTED_IMAGE_EXTS ]


def _natural_key (name :str )->list :
    """'ch2/Page_9.jpg' < 'ch2/Page_10.jpg' (page order, not string order)."""
    return [int (t )if t .isdigit ()else t .lower ()for t in re .split (r"(\d+)",name )]


def _flatten_members (dest_dir ,members ):
    """Give every extracted page a unique flat name.

    Nested archives may repeat a basename (ch1/001.jpg, ch2/001.jpg): assign
    every member a unique flat name up front, so one page never overwrites
    another and the reading order stays the one the archive declares.
    """
    plano ,usados =[],set ()
    for m in members :
        stem ,ext =os .path .splitext (os .path .basename (m ))
        flat =f"{stem }{ext }"
        n =2 
        while flat in usados :
            flat =f"{stem }__{n }{ext }"
            n +=1 
        usados .add (flat )
        plano .append ((os .path .join (dest_dir ,m ),os .path .join (dest_dir ,flat )))

    paths =[]
    for orig ,flat in plano :
        if os .path .normpath (orig )!=os .path .normpath (flat ):
            shutil .move (orig ,flat )
        paths .append (flat )
    return paths 


def _extract_zip (archive ,dest_dir ,log ):
    log .step (f"Extracting ZIP/CBZ: {os .path .basename (archive )}")
    with zipfile .ZipFile (archive )as zf :
        members =sorted (_image_files (zf .namelist ()),key =_natural_key )
        log .info (f"Found {len (members )} image(s)")
        zf .extractall (dest_dir ,members =members )
    return _flatten_members (dest_dir ,members )


def _extract_rar (archive ,dest_dir ,log ):
    log .step (f"Extracting RAR/CBR: {os .path .basename (archive )}")
    result =subprocess .run (["unrar","lb",archive ],capture_output =True ,text =True )
    members =[m .replace ("\\","/")for m in result .stdout .splitlines ()]
    members =sorted (_image_files (members ),key =_natural_key )
    if not members :
        raise RuntimeError (
        f"No images found in RAR archive: {result .stderr .strip ()or result .stdout .strip ()}"
        )
    log .info (f"Found {len (members )} image(s)")
    subprocess .run (["unrar","x","-o+","-p-",archive ,dest_dir ],capture_output =True )
    extraidos =[m for m in members if os .path .exists (os .path .join (dest_dir ,m ))]
    if not extraidos :
        raise RuntimeError ("RAR extraction produced no image files (archive may be corrupt).")
    return _flatten_members (dest_dir ,extraidos )


def _extract_pdf (archive ,dest_dir ,log ):
    log .step (f"Rendering PDF pages: {os .path .basename (archive )}")
    try :
        from pdf2image import convert_from_path 
    except ImportError :
        raise RuntimeError ("pdf2image not installed.")
    pages =convert_from_path (archive ,dpi =300 )
    log .info (f"Found {len (pages )} page(s)")
    paths =[]
    for i ,page in enumerate (pages ,1 ):
        out =os .path .join (dest_dir ,f"page_{i :04d}.jpg")
        page .save (out ,"JPEG",quality =95 )
        paths .append (out )
    return paths 


def extract_images (raw_file ,dest_dir ,log ):
    ext =os .path .splitext (raw_file )[1 ].lower ()
    if ext ==".pdf":
        return _extract_pdf (raw_file ,dest_dir ,log )
    if _is_zip_file (raw_file ):
        return _extract_zip (raw_file ,dest_dir ,log )
    else :
        return _extract_rar (raw_file ,dest_dir ,log )



def fix_exif_orientation (image_path ):
    try :
        from PIL import Image ,ExifTags 
        img =Image .open (image_path )
        exif =img .getexif ()
        orientation_tag =next (
        (tag for tag ,name in ExifTags .TAGS .items ()if name =="Orientation"),None 
        )
        if orientation_tag and orientation_tag in exif :
            orientation =exif [orientation_tag ]
            rotations ={3 :180 ,6 :270 ,8 :90 }
            if orientation in rotations :
                img =img .rotate (rotations [orientation ],expand =True )
            elif orientation ==2 :
                img =img .transpose (Image .FLIP_LEFT_RIGHT )
            elif orientation ==4 :
                img =img .transpose (Image .FLIP_TOP_BOTTOM )
            elif orientation ==5 :
                img =img .rotate (270 ,expand =True ).transpose (Image .FLIP_LEFT_RIGHT )
            elif orientation ==7 :
                img =img .rotate (90 ,expand =True ).transpose (Image .FLIP_LEFT_RIGHT )
            clean =Image .new (img .mode ,img .size )
            clean .paste (img )
            clean .save (image_path ,quality =95 )
    except Exception :
        pass 



def sequential_rename (image_paths ,work_dir ,log ):
    log .step (f"Renaming {len (image_paths )} image(s) sequentially")
    tmp_paths =[]
    for i ,src in enumerate (image_paths ):
        tmp =os .path .join (work_dir ,f"__tmp_{i :04d}.jpg")
        shutil .move (src ,tmp )
        tmp_paths .append (tmp )

    final_paths =[]
    for i ,tmp in enumerate (tmp_paths ,1 ):
        final =os .path .join (work_dir ,f"{i :04d}.jpg")
        try :
            from PIL import Image 
            img =Image .open (tmp )
            if img .mode !="RGB":
                img =img .convert ("RGB")
            img .save (final ,"JPEG",quality =95 )
            os .remove (tmp )
        except Exception :
            shutil .move (tmp ,final )
        final_paths .append (final )
        if i %20 ==0 :
            log .info (f"  Renamed {i }/{len (tmp_paths )}...")

    return final_paths 



FIELD_MAP =[
("title","Title"),("series","Series"),("number","Number"),
("volume","Volume"),("year","Year"),("month","Month"),
("publisher","Publisher"),("format","Format"),
("series_group","SeriesGroup"),("alternate_series","AlternateSeries"),
("alternate_number","AlternateNumber"),("story_arc","StoryArc"),
("story_arc_number","StoryArcNumber"),("summary","Summary"),
("writer","Writer"),("penciller","Penciller"),("inker","Inker"),
("colorist","Colorist"),("letterer","Letterer"),
("characters","Characters"),("tags","Tags"),
("mainchar","MainCharacterOrTeam"),("gtin","GTIN"),
]


def generate_comicinfo (meta ,page_count ):
    root =ET .Element ("ComicInfo")
    root .set ("xmlns:xsi","http://www.w3.org/2001/XMLSchema-instance")
    root .set ("xmlns:xsd","http://www.w3.org/2001/XMLSchema")
    for json_key ,xml_tag in FIELD_MAP :
        value =str (meta .get (json_key ,"")).strip ()
        if value :
            ET .SubElement (root ,xml_tag ).text =value 


    language =str (meta .get ("language")or "").strip ()
    if language :
        ET .SubElement (root ,"LanguageISO").text =language .lower ()
    ET .SubElement (root ,"PageCount").text =str (page_count )
    ET .indent (root ,space ="  ")
    return b'<?xml version="1.0" encoding="utf-8"?>\n'+ET .tostring (root ,encoding ="unicode").encode ("utf-8")



def package_cbz (comicinfo_bytes ,image_paths ,output_path ,log ):
    log .step (f"Packaging CBZ with {len (image_paths )} pages")
    os .makedirs (os .path .dirname (output_path ),exist_ok =True )
    with zipfile .ZipFile (output_path ,"w",zipfile .ZIP_DEFLATED )as zf :
        zf .writestr ("ComicInfo.xml",comicinfo_bytes )
        for img_path in image_paths :
            zf .write (img_path ,os .path .basename (img_path ))
    log .ok (f"CBZ written: {os .path .basename (output_path )}")



def validate_cbz (cbz_path ,log ):
    log .step ("Validating CBZ integrity")
    with zipfile .ZipFile (cbz_path )as zf :
        bad =zf .testzip ()
        if bad :
            raise RuntimeError (f"Corrupt file inside CBZ: {bad }")
        names =zf .namelist ()
        if "ComicInfo.xml"not in names :
            raise RuntimeError ("ComicInfo.xml missing from CBZ.")
        if names [0 ]!="ComicInfo.xml":
            raise RuntimeError ("ComicInfo.xml must be the first entry in the CBZ.")
    log .ok ("CBZ is valid")



def _rename_to_canonical (raw_file :str ,meta :dict ,log )->str :
    """Renomeia o arquivo bruto para <Série> (<Ano>) #<N>.<ext> quando ainda não está nesse padrão.

    O router decide a pasta com base em `parse_name(filename)`, que só reconhece
    número de edição no formato `#N`. Renomear aqui garante que um item com
    `series` preenchido seja encaminhado para `_crossovers/<série> (ano-)/`
    em vez de cair em `_oneshots`.
    """
    import os 

    name =os .path .basename (raw_file )
    stem ,ext =os .path .splitext (name )
    ext =ext .lower ()
    if ext not in (".cbz",".cbr",".rar",".zip",".pdf"):
        return raw_file 

    series =str (meta .get ("series","")).strip ()
    volume =str (meta .get ("volume","")).strip ()
    number =str (meta .get ("number","")).strip ()
    if not series or not number :
        return raw_file 

    if volume :
        expected =f"{series } ({volume }) #{number }{ext }"
    else :
        expected =f"{series } #{number }{ext }"

    if name ==expected :
        return raw_file 

    dst =os .path .join (os .path .dirname (raw_file ),expected )
    if os .path .exists (dst ):
        log .warn (f"Não foi possível renomear {name }: '{expected }' já existe no mesmo diretório")
        return raw_file 

    try :
        os .rename (raw_file ,dst )
        log .ok (f"Renomeado: {name } -> {expected }")
        return dst 
    except OSError as exc :
        log .warn (f"Não foi possível renomear {name }: {exc }")
        return raw_file 


def ensure_series_json (series_folder ,meta ,log ):
    """Create series.json in `series_folder` if missing. Returns True if created.

    The series is registered in the local registry first (the CBZ has already
    landed in its folder), and `name` is the record's canonical display name
    (contract section 4). Registration never writes to the library.
    """
    path =os .path .join (series_folder ,"series.json")
    try :
        record =series_registry .register (meta ,series_folder )
    except Exception as exc :
        log .warn (f"series registry not updated: {exc }")
        record =None 
    name =series_registry .display_name (record )or meta .get ("series","")
    if os .path .exists (path ):
        return False 
    year =int (meta ["volume"])if meta .get ("volume","").isdigit ()else None 
    status =meta .get ("status",Status .CONTINUING .value )
    if status not in (Status .CONTINUING .value ,Status .ENDED .value ):
        status =Status .CONTINUING .value 
    publication_run =str (year )if year else None 
    if publication_run and status ==Status .ENDED .value :
        year_end =str (meta .get ("year_end","")or "").strip ()
        if year_end .isdigit ()and int (year_end )!=year :
            publication_run =f"{year }-{int (year_end )}"
    data ={
    "metadata":{
    "type":"comicSeries",
    "publisher":meta .get ("publisher","DC Comics"),
    "imprint":None ,
    "name":name ,
    "comicid":None ,
    "year":year ,
    "volume":year ,
    "booktype":meta .get ("format","Print"),
    "status":status ,
    "description_text":meta .get ("summary",""),
    "description_formatted":meta .get ("summary",""),
    "total_issues":None ,
    "publication_run":publication_run ,
    "ComicImage":"",
    "collects":None ,
    },
    "character":meta .get ("character"),
    "nucleus":meta .get ("nucleus"),
    }
    with open (path ,"w")as f :
        json .dump (data ,f ,ensure_ascii =False ,indent =2 )
    log .ok (f"series.json created: {path }")
    return True 



def process (raw_file ,json_path ):
    log =get_logger ("process_cbz")
    log .step (f"=== Processing: {os .path .basename (raw_file )} ===")

    log .step ("Step 1 — Validating research JSON")
    pesquisa =research .load_research (json_path )
    errors =research ._validate (pesquisa )
    if errors :
        raise RuntimeError ("invalid JSON:\n"+"\n".join (errors ))
    log .ok ("JSON valid")

    meta =pesquisa ["metadata"]



    raw_file =_rename_to_canonical (raw_file ,meta ,log )
    meta ["filename"]=os .path .splitext (os .path .basename (raw_file ))[0 ]

    log .step ("Step 2 — Checking for prior processing")
    result =router .resolve (pesquisa )
    if result .get ("error")=="already_processed":
        raise RuntimeError (f"Já processado: {result ['destination']}")
    if "error"in result :
        raise RuntimeError (result .get ("message",str (result )))

    destination =result ["destination"]
    series_folder =result ["series_folder"]
    meta =series_registry .canonicalize_metadata (meta )
    log .ok (f"Destination: {destination }")

    with tempfile .TemporaryDirectory ()as tmp :
        extract_dir =os .path .join (tmp ,"extracted")
        os .makedirs (extract_dir )

        image_paths =extract_images (raw_file ,extract_dir ,log )
        if not image_paths :
            raise RuntimeError ("No images extracted from archive.")

        log .step (f"Step 4 — Fixing EXIF orientation on {len (image_paths )} image(s)")
        for img in image_paths :
            fix_exif_orientation (img )
        log .ok ("EXIF done")

        image_paths =sequential_rename (image_paths ,extract_dir ,log )

        log .step ("Step 6 — Generating ComicInfo.xml")
        comicinfo_bytes =generate_comicinfo (meta ,len (image_paths ))
        log .ok (f"ComicInfo.xml generated ({len (image_paths )} pages)")

        cbz_tmp =os .path .join (tmp ,"output.cbz")
        package_cbz (comicinfo_bytes ,image_paths ,cbz_tmp ,log )

        validate_cbz (cbz_tmp ,log )

        log .step ("Step 9 — Moving to library")
        os .makedirs (os .path .dirname (destination ),exist_ok =True )
        shutil .move (cbz_tmp ,destination )
        log .ok (f"Moved to: {destination }")

    is_special =os .path .basename (os .path .normpath (series_folder ))in {"_oneshots","_crossovers"}
    if not meta .get ("one_shot")and not meta .get ("crossover")and not is_special :
        log .step ("Step 10 — Ensuring series.json")
        if not ensure_series_json (series_folder ,meta ,log ):
            log .ok ("series.json already present")

    log .ok (f"=== Done: {os .path .basename (destination )} ===")
    log .close ()
    return destination 


def main ():
    if len (sys .argv )<3 :
        print ("Usage: python3 scripts/process_cbz.py <raw_file> <slug>.json",file =sys .stderr )
        sys .exit (1 )
    try :
        dest =process (sys .argv [1 ],sys .argv [2 ])
        print (f"OK: {dest }")
    except RuntimeError as e :
        print (f"ERROR: {e }",file =sys .stderr )
        sys .exit (1 )


if __name__ =="__main__":
    main ()
