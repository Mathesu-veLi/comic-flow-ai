"""order_era.py — How far each character track is from the current publishing era (read-only).

The era comes from `era_atual` in order/alvos.json (e.g. DC All In, since 2024-10). Every character
track should reach it. For a track this module answers:
  - does it already reach the era (a unit dated >= era start)?
  - which library books of that character are dated inside the era and sit in NO unit?
    (split in main continuity vs parallel universes such as the Absolute line, which never enter a
    character track on their own — see `era_atual.paralelas`).
Disk is the truth for what exists; nothing is written.
"""

import os 

from scripts .routing import order_graph as grafo 


def in_era (data :str ,inicio :str )->bool :
    """A book date counts when >= era start. Year-only dates are ambiguous: they count when the YEAR
    is >= the start year (better to review a false positive than to miss a book)."""
    if not data :
        return False 
    y ,m =grafo .date_key (data ,mes_padrao =0 )
    iy ,im =grafo .date_key (inicio )
    return (y ,m )>=(iy ,im )if m else y >=iy 


def _for_character (entrada :dict ,nomes :set )->bool :
    """ComicInfo Characters OR a folder named after the character (Batman/Bruce Wayne/...)."""
    if nomes &{grafo .norm (p )for p in entrada ["personagens"]}:
        return True 
    pastas =entrada ["rel"].split ("/")[:-1 ]
    return bool (nomes &{grafo .norm (p )for p in pastas })


def _parallel (entrada :dict ,trechos :list )->bool :
    chaves =set (entrada ["series"])|{grafo .norm (p )for p in entrada ["rel"].split ("/")[:-1 ]}
    return any (grafo .norm (t )in c for t in trechos for c in chaves )


def covered_by_units (dados :dict ,indice )->set :
    out =set ()
    for u in dados ["unidades"].values ():
        for it in grafo .all_items (u ):
            e =indice .match (it )
            if e :
                out .add (e ["path"])
    return out 


def analyze (dados :dict ,indice ,alvo_id :str ,cobertos :set |None =None )->dict :
    """Era status of ONE character target (see module docstring)."""
    era =dados ["era"]
    sit =grafo .situacao_era (dados ,alvo_id )
    cobertos =cobertos if cobertos is not None else covered_by_units (dados ,indice )
    nomes ={grafo .norm (p )for p in dados ["alvos"][alvo_id ].get ("personagens",[])}
    principais ,paralelas ,total =[],[],0 
    for e in indice .entradas :
        if not in_era (e .get ("data",""),era ["inicio"])or not _for_character (e ,nomes ):
            continue 
        total +=1 
        if e ["path"]in cobertos :
            continue 
        (paralelas if _parallel (e ,era .get ("paralelas",[]))else principais ).append (e ["rel"])
    return {"alvo":alvo_id ,"nome":dados ["alvos"][alvo_id ]["nome"],**sit ,"livros_na_era":total ,
    "sem_unidade":sorted (principais ),"sem_unidade_paralelas":sorted (paralelas )}


def group_by_folder (rels :list )->dict :
    por_pasta ={}
    for rel in rels :
        por_pasta .setdefault (os .path .dirname (rel ),[]).append (os .path .basename (rel ))
    return por_pasta 
