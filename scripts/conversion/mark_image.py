"""
mark_image.py — Mark images so the `read` tool cannot return the wrong file.

Why: the vision `read` tool has returned a DIFFERENT image than the requested
one in past sessions. A marked copy carries a colored border + large label, so
after reading you can verify which file you actually saw (border color and
label must match what you asked for).

Usage:
    python3 scripts/mark_image.py mark <image> --label A1 [--color red]
        [--out DIR] [--crop bottom:0.12]

    python3 scripts/mark_image.py montage <img1> <img2> ...
        --labels A1,B2 [--colores red,blue]
        [--crop bottom:0.12] [--crop 1:top:0.2]
        [--out FILE]

Stdout (one line on success):
    /absolute/path/to/marked.png

Recorte/faixa — the two crop specs do OPPOSITE things:

  --crop <lado>:<fração>   REMOVES that band   (--crop top:0.20 throws
                              the top 20% away, keeping the bottom 80%).
                              fração must be in (0, 0.5).
  --range   <lado>:<fração>   KEEPS that band      (--range top:0.20 keeps
                              the top 20% and drops the rest).
                              fração must be in (0, 1).

  lado = top|bottom|left|right. Prefix with `<índice>:` to apply only to that
  image inside a montage (0-based): `--range 3:top:0.2`.

  To read the top band of every cover in one montage:
    python3 scripts/mark_image.py montage c1.jpg c2.jpg ... \
        --labels C1,C2,... --range top:0.20 --out /tmp/out.jpg

Colors: red, blue, yellow, magenta, cyan, orange, green, purple, white, black.
"""

import argparse 
import os 
import sys 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
from scripts .util .logger import get_logger 

DEFAULT_OUT_DIR ="/tmp/comic-flow-ai/marcas"

COLORS ={
"red":(220 ,30 ,30 ),
"blue":(30 ,80 ,220 ),
"yellow":(240 ,200 ,20 ),
"magenta":(220 ,40 ,180 ),
"cyan":(30 ,190 ,210 ),
"orange":(245 ,130 ,20 ),
"green":(40 ,170 ,60 ),
"purple":(140 ,50 ,190 ),
"white":(250 ,250 ,250 ),
"black":(10 ,10 ,10 ),
}


def _load_image (path ):
    try :
        from PIL import Image 
    except ImportError :
        raise RuntimeError ("Pillow missing — activate the .venv and pip install -r requirements.txt")
    if not os .path .exists (path ):
        raise RuntimeError (f"Image not found: {path }")
    img =Image .open (path )
    if img .mode !="RGB":
        img =img .convert ("RGB")
    return img 


def _font (size ):
    from PIL import ImageFont 
    candidates =[
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    for path in candidates :
        if os .path .exists (path ):
            try :
                return ImageFont .truetype (path ,size )
            except Exception :
                continue 
    return ImageFont .load_default ()


def _crop (img ,spec ):
    """spec: '<lado>:<fração>' or '<indice>:<lado>:<fração>'"""
    parts =spec .split (":")
    if len (parts )==2 :
        side ,pct =parts 
    elif len (parts )==3 :
        _idx ,side ,pct =parts 
        side ,pct =side ,pct 
    else :
        raise RuntimeError (f"--crop invalid: {spec } (expected side:fraction)")
    side =side .lower ()
    frac =float (pct )
    if side not in ("top","bottom","left","right"):
        raise RuntimeError (f"--crop invalid side: {side }")
    if not (0.0 <frac <0.5 ):
        raise RuntimeError (f"--crop fraction out of (0,0.5): {frac }")
    w ,h =img .size 
    box ={
    "top":(0 ,int (h *frac ),w ,h ),
    "bottom":(0 ,0 ,w ,int (h *(1 -frac ))),
    "left":(int (w *frac ),0 ,w ,h ),
    "right":(0 ,0 ,int (w *(1 -frac )),h ),
    }[side ]
    return img .crop (box )


def _apply_crops (img ,specs ,index ):
    """specs: list of raw --crop values (mixed global / indexed)."""
    for spec in specs :
        parts =spec .split (":")
        if len (parts )==3 :
            if int (parts [0 ])!=index :
                continue 
            spec =f"{parts [1 ]}:{parts [2 ]}"
        img =_crop (img ,spec )
    return img 


def _range (img ,spec ,index ):
    """--range <lado>:<fração> = KEEP that band of the image (the inverse of
    --crop, which REMOVES the band). `--range top:0.20` keeps the top 20%.

    Indexed form `<índice>:<lado>:<fração>` applies to one montage entry.
    """
    parts =spec .split (":")
    if len (parts )==3 :
        if int (parts [0 ])!=index :
            return img 
        spec =f"{parts [1 ]}:{parts [2 ]}"
    side ,pct =spec .split (":",1 )
    side =side .lower ()
    frac =float (pct )
    if side not in ("top","bottom","left","right"):
        raise RuntimeError (f"--range invalid side: {side }")
    if not (0.0 <frac <1.0 ):
        raise RuntimeError (f"--range fraction out of (0,1): {frac }")
    w ,h =img .size 
    box ={
    "top":(0 ,0 ,w ,int (h *frac )),
    "bottom":(0 ,int (h *(1 -frac )),w ,h ),
    "left":(0 ,0 ,int (w *frac ),h ),
    "right":(int (w *(1 -frac )),0 ,w ,h ),
    }[side ]
    return img .crop (box )


def _apply_ranges (img ,specs ,index ):
    for spec in specs or []:
        img =_range (img ,spec ,index )
    return img 


def _unique_pad (img ,seed ):
    """Append 1-3 px on the right so two marked files never share dimensions.

    The `read` tool's stale-image bug survives filename rotation; changing the
    pixel dimensions is what actually defeats its cache.
    """
    from PIL import Image 
    pad =(sum (ord (c )for c in seed )%3 )+1 
    w ,h =img .size 
    out =Image .new ("RGB",(w +pad ,h ),(255 ,255 ,255 ))
    out .paste (img ,(0 ,0 ))
    return out 


def _warn_heights (loaded ,labels ):
    hs =[im .height for im in loaded ]
    med =sorted (hs )[len (hs )//2 ]
    off =[(i ,labels [i ],hs [i ])for i in range (len (hs ))if abs (hs [i ]-med )>max (20 ,med *0.25 )]
    if off :
        print (
        f"WARN: heights out of pattern (median={med }px): "
        +", ".join (f"{lab }={h }px"for _ ,lab ,h in off ),
        file =sys .stderr ,
        )


def _mark (img ,label ,color_name ):
    from PIL import ImageDraw 
    if color_name not in COLORS :
        raise RuntimeError (f"Cor inválida: {color_name }. Opções: {sorted (COLORS )}")
    color =COLORS [color_name ]
    w ,h =img .size 
    border =max (10 ,h //45 )
    out =img .copy ()
    draw =ImageDraw .Draw (out )
    for i in range (border ):
        draw .rectangle ([i ,i ,w -1 -i ,h -1 -i ],outline =color )

    font_size =max (28 ,h //10 )
    font =_font (font_size )
    text =f" {label } "
    tb =draw .textbbox ((0 ,0 ),text ,font =font )
    tw ,th =tb [2 ]-tb [0 ],tb [3 ]-tb [1 ]
    pad =max (8 ,border //2 )
    x0 ,y0 =border +pad ,border +pad 
    draw .rectangle ([x0 -pad ,y0 -pad ,x0 +tw +pad ,y0 +th +pad ],fill =color )
    fg =(0 ,0 ,0 )if color_name in ("yellow","white")else (255 ,255 ,255 )
    draw .text ((x0 ,y0 ),text ,font =font ,fill =fg )
    return out 


def _resize_to_width (img ,target_w ):
    if img .width ==target_w :
        return img 
    ratio =target_w /img .width 
    new_size =(target_w ,max (1 ,int (img .height *ratio )))
    return img .resize (new_size )


def cmd_mark (args ):
    log =get_logger ()
    log .step (f"mark_image mark: {os .path .basename (args .image )} label={args .label } "
    f"color={args .color }",console =False )
    img =_load_image (args .image )
    img =_apply_ranges (img ,args .range ,0 )
    if args .crop :
        img =_apply_crops (img ,args .crop ,0 )
    marked =_mark (img ,args .label ,args .color )
    marked =_unique_pad (marked ,args .label )
    out_dir =args .out 
    os .makedirs (out_dir ,exist_ok =True )
    out_path =os .path .join (out_dir ,f"{args .label }.png")
    marked .save (out_path ,"PNG")
    log .ok (f"marked image saved: {out_path }",console =False )
    print (out_path )


def cmd_montage (args ):
    log =get_logger ()
    images =args .image 
    log .step (f"mark_image montage: {len (images )} image(s)",console =False )
    labels =[l .strip ()for l in args .labels .split (",")if l .strip ()]
    cores =[c .strip ()for c in args .colors .split (",")if c .strip ()]
    if len (labels )!=len (images ):
        raise RuntimeError (f"--labels ({len (labels )}) does not match the images ({len (images )}).")
    if not cores :
        cores =list (COLORS )[:len (images )]
    if len (cores )<len (images ):
        cores =(cores *len (images ))[:len (images )]

    loaded =[]
    for i ,path in enumerate (images ):
        img =_load_image (path )
        img =_apply_ranges (img ,args .range ,i )
        img =_apply_crops (img ,args .crop or [],i )
        loaded .append (img )

    target_w =min (max (im .width for im in loaded ),1600 )
    marked =[_resize_to_width (im ,target_w )for im in loaded ]
    _warn_heights (marked ,labels )
    marked =[_mark (im ,lab ,cor )for im ,lab ,cor in zip (marked ,labels ,cores )]

    gap =8 
    total_h =sum (im .height for im in marked )+gap *(len (marked )-1 )
    from PIL import Image 
    canvas =Image .new ("RGB",(target_w ,total_h ),(255 ,255 ,255 ))
    y =0 
    for im in marked :
        canvas .paste (im ,(0 ,y ))
        y +=im .height +gap 
    canvas =_unique_pad (canvas ,"|".join (labels ))

    out_path =args .out 
    if not out_path :
        out_dir =DEFAULT_OUT_DIR 
        os .makedirs (out_dir ,exist_ok =True )
        out_path =os .path .join (out_dir ,"montagem.png")
    else :
        os .makedirs (os .path .dirname (os .path .abspath (out_path )),exist_ok =True )
    canvas .save (out_path ,"PNG")
    log .ok (f"montage saved: {out_path } ({target_w }x{total_h })",console =False )
    print (out_path )


def main ():
    parser =argparse .ArgumentParser (description ="Mark images for reliable `read` inspection.")
    sub =parser .add_subparsers (dest ="cmd",required =True )

    p1 =sub .add_parser ("mark",help ="Single image: colored border + label")
    p1 .add_argument ("image",help ="Path to the source image")
    p1 .add_argument ("--label",required =True ,help ="Label drawn on the image (e.g. A1, L-BM1)")
    p1 .add_argument ("--color",default ="red",help =f"Border color {sorted (COLORS )}")
    p1 .add_argument ("--out",default =DEFAULT_OUT_DIR ,help =f"Output dir (default {DEFAULT_OUT_DIR })")
    p1 .add_argument ("--crop",action ="append",help ="Crop spec lado:fraÇÃO REMOVE that band (repeatable)")
    p1 .add_argument ("--range",action ="append",help ="Crop spec lado:fração KEEP that band (repeatable)")
    p1 .set_defaults (func =cmd_mark )

    p2 =sub .add_parser ("montage",help ="Stack several images into ONE image (fewer reads)")
    p2 .add_argument ("image",nargs ="+",help ="Source images")
    p2 .add_argument ("--labels",required =True ,help ="Comma-separated labels, one per image")
    p2 .add_argument ("--colors",default ="",help ="Comma-separated colors, one per image")
    p2 .add_argument ("--out",default ="",help ="Output file (default /tmp/comic-flow-ai/marcas/montagem.png)")
    p2 .add_argument ("--crop",action ="append",help ="Crop spec [índice:]lado:fração REMOVE that band (repeatable)")
    p2 .add_argument ("--range",action ="append",help ="Crop spec [índice:]lado:fração KEEP that band (repeatable)")
    p2 .set_defaults (func =cmd_montage )

    args =parser .parse_args ()
    log =get_logger ()
    log .step (f"mark_image CLI cmd={args .cmd }",console =False )
    try :
        args .func (args )
    except Exception as e :
        log .error (f"{type (e ).__name__ }: {e }",console =False )
        print (f"ERROR: {e }")
        sys .exit (1 )


if __name__ =="__main__":
    main ()
