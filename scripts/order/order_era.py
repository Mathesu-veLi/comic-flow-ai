"""order_era.py — How far each character track is from the current publishing era (read-only).

The era comes from `current_era` in order/targets.json (e.g. DC All In, since 2024-10). Every character
track should reach it. For a track this module answers:
  - does it already reach the era (a unit dated >= era start)?
  - which library books of that character are dated inside the era and sit in NO unit?
    (split in main continuity vs parallel universes such as the Absolute line, which never enter a
    character track on their own — see `current_era.parallels`).
Disk is the truth for what exists; nothing is written.
"""

import os 

from scripts .routing import order_graph as grafo 


def in_era (date :str ,era_start :str )->bool :
    """A book date counts when >= era start. Year-only dates are ambiguous: they count when the YEAR
    is >= the start year (better to review a false positive than to miss a book)."""
    if not date :
        return False 
    y ,m =grafo .date_key (date ,default_month =0 )
    iy ,im =grafo .date_key (era_start )
    return (y ,m )>=(iy ,im )if m else y >=iy 


def _for_character (entry :dict ,names :set )->bool :
    """ComicInfo Characters OR a folder named after the character (Batman/Bruce Wayne/...)."""
    if names &{grafo .norm (p )for p in entry ["characters"]}:
        return True 
    folders =entry ["rel"].split ("/")[:-1 ]
    return bool (names &{grafo .norm (p )for p in folders })


def _parallel (entry :dict ,fragments :list )->bool :
    keys =set (entry ["series"])|{grafo .norm (p )for p in entry ["rel"].split ("/")[:-1 ]}
    return any (grafo .norm (t )in key for t in fragments for key in keys )


def covered_by_units (data :dict ,index )->set :
    out =set ()
    for unit in data ["units"].values ():
        for item in grafo .all_items (unit ):
            match =index .match (item )
            if match :
                out .add (match ["path"])
    return out 


def analyze (data :dict ,index ,target_id :str ,covered :set |None =None )->dict :
    """Era status of ONE character target (see module docstring)."""
    era =data ["era"]
    situation =grafo .situacao_era (data ,target_id )
    covered =covered if covered is not None else covered_by_units (data ,index )
    names ={grafo .norm (p )for p in data ["targets"][target_id ].get ("characters",[])}
    main ,parallel ,total =[],[],0 
    for entry in index .entries :
        if not in_era (entry .get ("date",""),era ["start"])or not _for_character (entry ,names ):
            continue 
        total +=1 
        if entry ["path"]in covered :
            continue 
        (parallel if _parallel (entry ,era .get ("parallels",[]))else main ).append (entry ["rel"])
    return {"target":target_id ,"name":data ["targets"][target_id ]["name"],**situation ,"books_in_era":total ,
    "without_unit":sorted (main ),"without_unit_parallel":sorted (parallel )}


def group_by_folder (rels :list )->dict :
    by_folder ={}
    for rel in rels :
        by_folder .setdefault (os .path .dirname (rel ),[]).append (os .path .basename (rel ))
    return by_folder 