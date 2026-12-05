"""
reading_order.py — Reading orders for characters and BIG events (tracks in order/, disk is the truth for "what I own").

Usage:
    python3 scripts/reading_order.py validate
    python3 scripts/reading_order.py targets
    python3 scripts/reading_order.py start "Green Lantern" [--solo] [--since UNIT] [--until UNIT] [--with-optional] [--reasons]
    python3 scripts/reading_order.py download  "Crisis on Infinite Earths" [mesmas opções]
    python3 scripts/reading_order.py until UNIT [--reasons]    # everything that must be read up to this unit
    python3 scripts/reading_order.py generate [TARGET ...]     # md + cbl + index.html (visual) in <DATA_DIR>/order
    python3 scripts/reading_order.py sync-komga [TARGET ...] [--apply]
    python3 scripts/reading_order.py new CBZ [CBZ ...] [--json]
    python3 scripts/reading_order.py apply proposal.json [--dry-run]   # legacy proposta.json / PROPOSTA.json also read
    python3 scripts/reading_order.py approve ID [ID ...] | --all [--force]
    python3 scripts/reading_order.py complete TARGET [--unmark]
    python3 scripts/reading_order.py gaps                     # what is still unreliable/incomplete
    python3 scripts/reading_order.py coverage TARGET          # character's books in the library outside any unit
    python3 scripts/reading_order.py era [TARGET ...] [--json] # character tracks vs current era (All In): where it stopped, what is missing

Common: --order-dir DIR (default <repo>/order), --lib DIR (default config.LIBRARY_DIR).
Exit: 0 ok; 1 validation/usage errors; 2 Komga errors.
"""

import argparse 
import copy 
import json 
import os 
import re 
import sys 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
sys .path .insert (0 ,ROOT )

from scripts .util import library as bib 
from scripts .order import order_disk as disco 
from scripts .order import order_era as era_mod 
from scripts .routing import order_graph as grafo 
from scripts .order import order_komga as komga 
from scripts .order import order_outputs as saidas 
from scripts .util .logger import get_logger 

GRUPO_RE =re .compile (r"^[a-z0-9][a-z0-9-]*$")
PROPOSAL_NAMES =("proposal.json","proposta.json","PROPOSTA.json")


def resolve_proposal (path :str )->str :
    """The given path when it exists, else the first known proposal name in its directory."""
    if os .path .exists (path ):
        return path 
    directory =os .path .dirname (os .path .abspath (path ))
    for name in PROPOSAL_NAMES :
        candidate =os .path .join (directory ,name )
        if os .path .exists (candidate ):
            return candidate 
    return path 


def _load_validated (args )->dict |None :
    rlog =get_logger ()
    rlog .step (f"loading reading order from {args .order_dir or '<default>'}",console =False )
    dados =grafo .load (args .order_dir )
    erros ,avisos =grafo .validate (dados )
    if erros :
        rlog .error (f"reading order validation failed: {len (erros )} error(s)",console =False )
    for a in avisos :
        print (f"[WARN] {a }",file =sys .stderr )
    if erros :
        for e in erros :
            print (f"[ERROR] {e }",file =sys .stderr )
        print (f"{len (erros )} error(s) — fix them in order/ before querying.",file =sys .stderr)
        return None 
    return dados 


def _resolver (indice ):
    return lambda unit :disco .resolve_unit (unit ,indice )


def _requested_targets (dados :dict ,nomes :list )->list |None :
    if not nomes :
        return list (dados ["alvos"])
    ids =[]
    for nome in nomes :
        aid =grafo .resolve_target (dados ,nome )
        if aid is None :
            print (f"ERROR: target '{nome }' does not exist. Run 'reading_order.py targets'.",file =sys .stderr )
            return None 
        ids .append (aid )
    return ids 


def _opts (args )->dict :
    return {"opcional":getattr (args ,"com_opcionais",False ),"desde":getattr (args ,"desde",None ),
    "ate":getattr (args ,"ate",None )}


def _query (dados ,aid ,res ,completa =True ,**kw ):
    return grafo .build_query (dados ,aid ,res ,completa =completa ,**kw )


def _pares (dados :dict ,ids :list ,res )->list :
    """[(completa, solo)] per target — the shape every view/sync consumes."""
    return [(_query (dados ,aid ,res ,True ,opcional =True ),_query (dados ,aid ,res ,False ))for aid in ids ]


def cmd_validate (args )->int :
    dados =grafo .load (args .order_dir )
    erros ,avisos =grafo .validate (dados )
    for a in avisos :
        print (f"[WARN] {a }")
    for e in erros :
        print (f"[ERROR] {e }")
    print (f"{len (dados ['alvos'])} targets · {len (dados ['unidades'])} units · "
    f"{len (erros )} error(s) · {len (avisos )} warning(s)")
    return 1 if erros else 0 


def cmd_targets (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    for aid ,alvo in dados ["alvos"].items ():
        r =_query (dados ,aid ,res ,False )["resumo"]
        rc =_query (dados ,aid ,res ,True )["resumo"]
        marca ="complete"if alvo .get ("completa")else "incomplete"
        sit =grafo .situacao_era (dados ,aid )if alvo ["tipo"]=="personagem"else None 
        if sit is not None :
            marca +=" · "+("in era"if sit ["alcanca"]else f"stopped at {sit ['ultima_data']or '?'}")
        print (f"{aid :<28} {alvo ['tipo']:<10} {alvo ['nome']}  [{marca }]  "
        f"({r ['total']} unidades: TEM {r ['tem']} · PARCIAL {r ['parcial']} · FALTA {r ['falta']}"
        f"; +{rc ['externas']} de outras trilhas)")
    return 0 


def _one_target (args ):
    dados =_load_validated (args )
    if dados is None :
        return None ,None 
    aid =grafo .resolve_target (dados ,args .target )
    if aid is None :
        print (f"ERROR: target '{args .target }' does not exist. Run 'reading_order.py targets'.",file =sys .stderr )
        return None ,None 
    return dados ,aid 


def _request_query (args ):
    dados ,aid =_one_target (args )
    if dados is None :
        return None 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    try :
        return _query (dados ,aid ,res ,completa =not args .solo ,**_opts (args ))
    except ValueError as exc :
        print (f"ERROR: {exc }",file =sys .stderr )
        return None 


def cmd_start (args )->int :
    c =_request_query (args )
    if c is None :
        return 1 
    print (saidas .render_text (c ,motivos =args .reasons ))
    return 0 


def cmd_download (args )->int :
    c =_request_query (args )
    if c is None :
        return 1 
    print (saidas .render_download (c ))
    return 0 


def cmd_until (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    if args .unit not in dados ["unidades"]:
        print (f"ERROR: unit '{args .unit }' does not exist.",file =sys .stderr )
        return 1 
    trilhas =grafo .unit_tracks (dados ,args .unit )
    if not trilhas :
        print (f"ERROR: unit '{args .unit }' is not in any track.",file =sys .stderr )
        return 1 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    base =grafo .expand_unit (dados ,args .unit ,opcional =args .with_optional )
    c =grafo .build_query (dados ,trilhas [0 ],res ,linhas_base =base )
    print (saidas .render_text (c ,motivos =args .reasons ))
    return 0 


def _saida_dir (args )->str :
    if args .output :
        return os .path .abspath (args .output )
    import config 
    return os .path .join (config .DATA_DIR ,"order")


def cmd_generate (args )->int :
    dados =_load_validated (args )
    ids =_requested_targets (dados ,args .targets )if dados else None 
    if ids is None :
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order generate -> {_saida_dir (args )}",console =False )
    res =_resolver (disco .index (bib .library_root (args .lib )))
    destino =_saida_dir (args )
    todos =list (dados ["alvos"])
    pares =_pares (dados ,todos ,res )
    escritos =saidas .generate_all (pares ,destino )
    rlog .ok (f"generated {len (escritos )} file(s)",console =False )
    for nome in escritos :
        if nome =="index.html"or os .path .splitext (nome )[0 ]in ids :
            print (f"OK {os .path .join (destino ,nome )}")
    return 0 


def cmd_sync_komga (args )->int :
    dados =_load_validated (args )
    ids =_requested_targets (dados ,args .targets )if dados else None 
    if ids is None :
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order sync-komga apply={args .apply }",console =False )
    res =_resolver (disco .index (bib .library_root (args .lib )))
    pares =_pares (dados ,ids ,res )
    try :
        cliente ,lib_id ,nome_lib =komga .config_client ()
        mapa =komga .map_books (cliente ,lib_id ,nome_lib )
        for linha in komga .sync (cliente ,pares ,mapa ,aplicar =args .apply ):
            print (linha )
    except komga .KomgaErro as exc :
        rlog .error (str (exc ),console =False )
        print (f"ERROR: {exc }",file =sys .stderr )
        return 2 
    rlog .ok ("reading_order sync-komga finished",console =False )
    if not args .apply :
        print ("Dry-run: nothing was written. Use --apply to create/update the lists.")
    return 0 


def _neighbors (dados :dict ,entrada :dict ,limite :int =3 )->list :
    """Units that already track the same series, nearest number first, with the tracks they sit in."""
    try :
        alvo_num =float (entrada ["numero_key"].split (":")[1 ])if entrada ["numero_key"]else None 
    except ValueError :
        alvo_num =None 
    pontos =[]
    for uid ,u in dados ["unidades"].items ():
        for it in grafo .all_items (u ):
            if it ["tipo"]=="issue"and grafo .norm (it ["serie"])in entrada ["series"]:
                dist =abs (float (it ["numero"])-alvo_num )if alvo_num is not None else 0 
                pontos .append ((dist ,uid ))
    vistos ,out =set (),[]
    for _ ,uid in sorted (pontos ):
        if uid not in vistos :
            vistos .add (uid )
            out .append ({"unidade":uid ,"trilhas":grafo .unit_tracks (dados ,uid )})
    return out [:limite ]


def suggest (dados :dict ,entrada :dict )->dict :
    """Deterministic suggestions: targets by character / big-event StoryArc, units already covering the file."""
    cobre =[]
    idx =disco .Indice ([entrada ])
    for uid ,u in dados ["unidades"].items ():
        if any (idx .match (it )for it in grafo .all_items (u )):
            cobre .append (uid )
    chars ={grafo .norm (p )for p in entrada ["personagens"]}
    arcs ={grafo .norm (a )for a in entrada ["storyarc"]}
    sugestoes =[]
    for aid ,alvo in dados ["alvos"].items ():
        if alvo ["tipo"]=="personagem":
            hit =[p for p in alvo ["personagens"]if grafo .norm (p )in chars ]
            if hit :
                sugestoes .append ({"alvo":aid ,"motivo":f"personagem {', '.join (hit )}"})
        elif grafo .norm (alvo ["nome"])in arcs or arcs &{grafo .norm (a )for a in alvo .get ("aliases",[])}:
            sugestoes .append ({"alvo":aid ,"motivo":"StoryArc do evento"})
    return {"arquivo":entrada ["rel"],"ja_em_unidades":cobre ,"sugestoes":sugestoes ,
    "vizinhos":_neighbors (dados ,entrada )}


def cmd_new (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    raiz =bib .library_root (args .lib )
    resultados =[]
    for caminho in args .cbz :
        ap =os .path .abspath (caminho )
        if not os .path .isfile (ap ):
            print (f"ERROR: file not found: {caminho }",file =sys .stderr )
            return 1 
        rel =os .path .relpath (ap ,raiz )
        entrada =disco ._input (ap ,rel ,os .path .dirname (rel ))
        resultados .append (suggest (dados ,entrada ))
    if args .json :
        print (json .dumps (resultados ,indent =2 ,ensure_ascii =False ))
        return 0 
    for r in resultados :
        print (f"NEW: {r ['arquivo']}")
        print (f"  already in units: {', '.join (r ['ja_em_unidades'])or '—'}")
        print ("  suggested tracks: "+(", ".join (f"{s ['alvo']} ({s ['motivo']})"for s in r ["sugestoes"])or "—"))
        print ("  neighbors (same series): "+(", ".join (
        f"{v ['unidade']} [{'/'.join (v ['trilhas'])or 'no track'}]"for v in r ["vizinhos"])or "—"))
    return 0 


CAMPOS_EDICAO ={"id","add_precisa","set_fonte","set_data","set_refs","set_motivo"}
CAMPOS_INSERIR ={"trilha","unidade","depois_de","antes_de","inicio"}
CAMPOS_MOVER ={"trilha","unidade","depois_de","antes_de","inicio"}


def _apply_proposal (dados :dict ,prop :dict ,grupo :str )->tuple :
    """Apply a proposal to a COPY. Returns (novo, relatorio dict). Errors go to novo['erros']."""
    novo =copy .deepcopy (dados )
    rel ={"unidades":[],"alvos":[],"ignorados":[],"editados":[],"trilhas":set ()}
    for alvo in prop .get ("alvos",[]):
        if alvo .get ("id")in novo ["alvos"]:
            rel ["ignorados"].append (f"alvo {alvo .get ('id')} (já existe)")
        else :
            novo ["alvos"][alvo .get ("id","")]=alvo 
            novo ["trilhas"].setdefault (alvo .get ("id",""),[])
            rel ["alvos"].append (alvo .get ("id"))
    for unit in prop .get ("unidades",[]):
        unit ={**unit ,"status":"proposto"}
        uid =unit .get ("id","")
        existente =novo ["unidades"].get (uid )
        if existente is not None :
            igual ={k :v for k ,v in existente .items ()if not k .startswith ("_")}==unit 
            if igual :
                rel ["ignorados"].append (f"unit {uid } (identical, ignored)")
            else :
                novo ["erros"].append (f"unit '{uid }': id already exists — choose another id")
            continue 
        unit ["_arquivo"]=grupo 
        novo ["unidades"][uid ]=unit 
        rel ["unidades"].append (uid )

    for ins in prop .get ("inserir",[]):
        extra =set (ins )-CAMPOS_INSERIR 
        if extra :
            novo ["erros"].append (f"insert: fields not allowed {sorted (extra )}")
            continue 
        tid ,uid =ins .get ("trilha",""),ins .get ("unidade","")
        if tid not in novo ["alvos"]:
            novo ["erros"].append (f"insert: track '{tid }' does not exist (propose the target in \"targets\")")
            continue 
        if uid not in novo ["unidades"]:
            novo ["erros"].append (f"insert: unit '{uid }' does not exist")
            continue 
        if uid in novo ["trilhas"].get (tid ,[]):
            rel ["ignorados"].append (f"insert {uid } in {tid } (already in track)")
            continue 
        try :
            novo ["trilhas"][tid ]=grafo .insert_into_track (
            novo ["trilhas"].get (tid ,[]),uid ,ins .get ("depois_de"),ins .get ("antes_de"),bool (ins .get ("inicio")))
            rel ["trilhas"].add (tid )
        except ValueError as exc :
            novo ["erros"].append (f"insert '{uid }' in '{tid }': {exc }")
    sem_trilha =[u for u in rel ["unidades"]if not grafo .unit_tracks (novo ,u )]
    for uid in sem_trilha :
        novo ["erros"].append (f"new unit '{uid }' needs an \"insert\" item (track + after/before/start)")

    for ed in prop .get ("edicoes",[]):
        uid =ed .get ("id","")
        unit_ed =novo ["unidades"].get (uid )
        if unit_ed is None :
            novo ["erros"].append (f"edition: unit '{uid }' does not exist")
            continue 
        extra =set (ed )-CAMPOS_EDICAO 
        if extra :
            novo ["erros"].append (f"edition '{uid }': fields not allowed {sorted (extra )}")
            continue 
        if "set_fonte"in ed :
            fonte =ed ["set_fonte"]
            ok =(isinstance (fonte ,str )and fonte .strip ())or (
            isinstance (fonte ,list )and bool (fonte )
            and all (isinstance (f ,str )and f .strip ()for f in fonte ))
            if not ok :
                novo ["erros"].append (f"edition '{uid }': set_fonte must be string or list of non-empty strings")
            elif fonte !=unit_ed .get ("fonte"):
                unit_ed ["fonte"]=fonte 
                if uid not in rel ["editados"]:
                    rel ["editados"].append (uid )
        if "set_data"in ed :
            data =ed ["set_data"]
            if not isinstance (data ,str )or not grafo .DATA_RE .match (data ):
                novo ["erros"].append (f"edition '{uid }': set_data must be YYYY or YYYY-MM")
            elif data !=unit_ed .get ("data"):
                unit_ed ["data"]=data 
                if uid not in rel ["editados"]:
                    rel ["editados"].append (uid )
        if "set_refs"in ed :
            refs =ed ["set_refs"]
            if not isinstance (refs ,list )or not refs or not all (isinstance (r ,dict )and r for r in refs ):
                novo ["erros"].append (f"edition '{uid }': set_refs must be non-empty list of objects")
            elif refs !=unit_ed .get ("refs"):
                unit_ed ["refs"]=refs 
                if uid not in rel ["editados"]:
                    rel ["editados"].append (uid )
        if "set_motivo"in ed :
            motivo =ed ["set_motivo"]
            if not isinstance (motivo ,str ):
                novo ["erros"].append (f"edition '{uid }': set_motivo must be string")
            elif motivo !=unit_ed .get ("motivo"):
                unit_ed ["motivo"]=motivo 
                if uid not in rel ["editados"]:
                    rel ["editados"].append (uid )
        for pre in ed .get ("add_precisa",[]):
            if pre not in unit_ed .setdefault ("precisa",[]):
                unit_ed ["precisa"].append (pre )
                if uid not in rel ["editados"]:
                    rel ["editados"].append (uid )

    for mv in prop .get ("mover",[]):
        extra =set (mv )-CAMPOS_MOVER 
        if extra :
            novo ["erros"].append (f"move: fields not allowed {sorted (extra )}")
            continue 
        tid ,uid =mv .get ("trilha",""),mv .get ("unidade","")
        seq =novo ["trilhas"].get (tid )
        if seq is None :
            novo ["erros"].append (f"move: track '{tid }' does not exist")
            continue 
        if uid not in seq :
            novo ["erros"].append (f"move: unit '{uid }' not in track '{tid }'")
            continue 
        if not (mv .get ("depois_de")or mv .get ("antes_de")or mv .get ("inicio")):
            novo ["erros"].append (f"move '{uid }': needs after, before or start")
            continue 
        resto =[u for u in seq if u !=uid ]
        try :
            nova =grafo .insert_into_track (resto ,uid ,mv .get ("depois_de"),mv .get ("antes_de"),
            bool (mv .get ("inicio")))
        except ValueError as exc :
            novo ["erros"].append (f"mover '{uid }' em '{tid }': {exc }")
            continue 
        if nova !=seq :
            novo ["trilhas"][tid ]=nova 
            rel ["trilhas"].add (tid )
    return novo ,rel 


def cmd_apply (args )->int :
    dados =grafo .load (args .order_dir )
    if dados ["erros"]:
        for e in dados ["erros"]:
            print (f"[ERROR] {e }",file =sys .stderr )
        return 1 
    proposal =resolve_proposal (args .proposal )
    try :
        with open (proposal ,encoding ="utf-8")as fh :
            prop =json .load (fh )
    except (OSError ,ValueError )as exc :
        print (f"ERROR: proposal unreadable ({exc })",file =sys .stderr )
        return 1 
    grupo =prop .get ("destino","")
    if not GRUPO_RE .match (grupo ):
        print ("ERROR: proposal needs \"destino\" (slug of file in order/unidades/)",file =sys .stderr )
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order apply proposal={proposal } dry_run={args .dry_run }",console =False )
    novo ,rel =_apply_proposal (dados ,prop ,grupo )
    erros ,avisos =grafo .validate (novo )
    for a in avisos :
        print (f"[WARN] {a }",file =sys .stderr )
    if erros :
        for e in erros :
            print (f"[ERROR] {e }",file =sys .stderr )
        print ("Nothing was written.",file =sys .stderr )
        return 1 
    print (f"{len (rel ['unidades'])} new unit(s), {len (rel ['editados'])} edit(s), "
    f"{len (rel ['alvos'])} new target(s), {len (rel ['trilhas'])} track(s) changed"
    +(f"; ignored: {'; '.join (rel ['ignorados'])}"if rel ["ignorados"]else ""))
    mudou =rel ["unidades"]or rel ["alvos"]or rel ["editados"]or rel ["trilhas"]
    if args .dry_run or not mudou :
        print ("Dry-run: nothing written."if args .dry_run else "Nothing to write.")
        return 0 
    grupos ={novo ["unidades"][u ]["_arquivo"]for u in rel ["unidades"]+rel ["editados"]}
    grafo .write_all (novo ,args .order_dir ,grupos ,rel ["trilhas"],bool (rel ["alvos"]))
    rlog .ok (f"proposal applied: {len (rel ['unidades'])} unit(s), {len (rel ['editados'])} edit(s)",
    console =False )
    print ("OK written (status: proposed). Approve with: reading_order.py approve <id> ...")
    return 0 


def cmd_approve (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    ids =[u for u ,v in dados ["unidades"].items ()if v ["status"]=="proposto"]if args .all else args .ids 
    faltando =[i for i in ids if i not in dados ["unidades"]]
    if faltando :
        print (f"ERROR: unit(s) not found: {', '.join (faltando )}",file =sys .stderr )
        return 1 
    fracas =[i for i in ids if grafo .FONTE_FRACA in json .dumps (dados ["unidades"][i ].get ("fonte",""),ensure_ascii =False )]
    if fracas and not args .force :
        print (f"ERROR: no verifiable source (only '{grafo .FONTE_FRACA }'): {', '.join (fracas )}. "
        "Request research from plan_order.sh or use --force.",file =sys .stderr )
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order approve {len (ids )} unit(s)",console =False )
    grupos =set ()
    for uid in ids :
        dados ["unidades"][uid ]["status"]="aprovado"
        grupos .add (dados ["unidades"][uid ]["_arquivo"])
    grafo .write_all (dados ,args .order_dir ,grupos )
    rlog .ok (f"approved {len (ids )} unit(s)",console =False )
    print (f"OK {len (ids )} unit(s) approved")
    return 0 


def cmd_complete (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    aid =grafo .resolve_target (dados ,args .target )
    if aid is None :
        print (f"ERROR: target '{args .target }' does not exist.",file =sys .stderr )
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order complete {aid } unmark={args .unmark }",console =False )
    if args .unmark :
        dados ["alvos"][aid ].pop ("completa",None )
    else :
        dados ["alvos"][aid ]["completa"]=True 
    grafo .write_all (dados ,args .order_dir ,alvos =True )
    rlog .ok (f"target {aid } marked {'incomplete'if args .unmark else 'complete'}",
    console =False )
    print (f"OK track '{aid }' marked as {'incomplete'if args .unmark else 'complete'}")
    return 0 


def cmd_gaps (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    n =0 
    for aid ,alvo in dados ["alvos"].items ():
        c =_query (dados ,aid ,res ,True ,opcional =True )
        if not alvo .get ("completa"):
            n +=1 
            print (f"[INCOMPLETE] {aid }: {len (dados ['trilhas'][aid ])} unit(s), never marked as tracked to origin")
        sem_fonte =[ln ["id"]for ln in c ["linhas"]if ln ["papel"]=="trilha"and ln ["status"]=="proposto"]
        if sem_fonte :
            n +=1 
            print (f"[PROPOSALS] {aid }: {len (sem_fonte )} unit(s) not yet approved")
    for uid ,u in dados ["unidades"].items ():
        if grafo .FONTE_FRACA in json .dumps (u .get ("fonte",""),ensure_ascii =False ):
            n +=1 
            print (f"[WEAK-SOURCE] {uid }: only '{grafo .FONTE_FRACA }'")
    if dados .get ("era"):
        indice =disco .index (bib .library_root (args .lib ))
        cobertos =era_mod .covered_by_units (dados ,indice )
        for aid ,alvo in dados ["alvos"].items ():
            if alvo ["tipo"]!="personagem":
                continue 
            a =era_mod .analyze (dados ,indice ,aid ,cobertos )
            if a ["alcanca"]and not a ["sem_unidade"]:
                continue 
            n +=1 
            reason =("track does not reach it yet: ends at «"+f"{a ['ultima_titulo']}» ({a ['ultima_data']or 'no date'})"
            if not a ["alcanca"]else "track reaches the era")
            print (f"[ERA] {aid }: {dados ['era']['nome']} starts in {dados ['era']['inicio']} — {reason }; "
            f"{len (a ['sem_unidade'])} book(s) of the era in the library outside any unit")
    print (f"{n } pending item(s)")
    return 0 


def cmd_coverage (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    aid =grafo .resolve_target (dados ,args .target )
    if aid is None or dados ["alvos"][aid ]["tipo"]!="personagem":
        print ("ERROR: specify a character-type target.",file =sys .stderr )
        return 1 
    indice =disco .index (bib .library_root (args .lib ))
    cobertos =set ()
    for u in dados ["unidades"].values ():
        for it in grafo .all_items (u ):
            e =indice .match (it )
            if e :
                cobertos .add (e ["path"])
    nomes ={grafo .norm (p )for p in dados ["alvos"][aid ]["personagens"]}
    por_pasta ={}
    for e in indice .entradas :
        if e ["path"]in cobertos or not nomes &{grafo .norm (p )for p in e ["personagens"]}:
            continue 
        por_pasta .setdefault (os .path .dirname (e ["rel"]),[]).append (os .path .basename (e ["rel"]))
    total =sum (len (v )for v in por_pasta .values ())
    for pasta in sorted (por_pasta ):
        print (f"{pasta }  ({len (por_pasta [pasta ])})")
        for nome in sorted (por_pasta [pasta ])[:5 ]:
            print (f"   {nome }")
        if len (por_pasta [pasta ])>5 :
            print (f"   … (+{len (por_pasta [pasta ])-5 })")
    print (f"{total } book(s) with {', '.join (dados ['alvos'][aid ]['personagens'])} outside any unit")
    return 0 


def cmd_era (args )->int :
    dados =_load_validated (args )
    if dados is None :
        return 1 
    if not dados .get ("era"):
        print ("ERROR: targets.json does not have 'era_atual'.",file =sys .stderr )
        return 1 
    ids =_requested_targets (dados ,args .targets )
    if ids is None :
        return 1 
    ids =[a for a in ids if dados ["alvos"][a ]["tipo"]=="personagem"]
    if not ids :
        print ("ERROR: specify character-type target(s) (events have no era).",file =sys .stderr )
        return 1 
    indice =disco .index (bib .library_root (args .lib ))
    cobertos =era_mod .covered_by_units (dados ,indice )
    res =[era_mod .analyze (dados ,indice ,a ,cobertos )for a in ids ]
    era =dados ["era"]
    if args .json :
        print (json .dumps ({"era":{k :era [k ]for k in ("id","nome","inicio")},"alvos":res },indent =2 ,ensure_ascii =False ))
        return 0 
    print (f"Current era: {era ['nome']} (since {era ['inicio']})")
    for a in res :
        estado ="REACHES the era"if a ["alcanca"]else "DOES NOT reach the era"
        print (f"\n{a ['alvo']}  {a ['nome']}: {estado } — last unit «{a ['ultima_titulo']or '—'}» ({a ['ultima_data']or 'no date'})")
        print (f"   {a ['livros_na_era']} book(s) of the era in the library · {len (a ['sem_unidade'])} outside any unit"
        f" · {len (a ['sem_unidade_paralelas'])} of parallel universe (outside main track)")
        for pasta ,nomes in sorted (era_mod .group_by_folder (a ["sem_unidade"]).items ()):
            print (f"   {pasta }  ({len (nomes )})")
            for nome in sorted (nomes )[:3 ]:
                print (f"      {nome }")
            if len (nomes )>3 :
                print (f"      … (+{len (nomes )-3 })")
    return 0 


def _query_flags (s )->None :
    s .add_argument ("--solo",action ="store_true",help ="track only, without expanding prerequisites from other tracks")
    s .add_argument ("--since",default =None ,help ="unit id: start from it (the rest you already know)")
    s .add_argument ("--until",default =None ,help ="unit id of the track: end at it")
    s .add_argument ("--with-optional",action ="store_true",help ="includes prerequisites marked as optional")
    s .add_argument ("--reasons",action ="store_true",help ="shows free-text reason (contains spoilers)")


def build_parser ()->argparse .ArgumentParser :
    p =argparse .ArgumentParser (description ="Reading orders (characters and major events).")
    p .add_argument ("--order-dir",default =None )
    p .add_argument ("--lib",default =None )
    sub =p .add_subparsers (dest ="cmd",required =True )
    sub .add_parser ("validate").set_defaults (fn =cmd_validate )
    sub .add_parser ("targets").set_defaults (fn =cmd_targets )
    for nome ,fn in (("start",cmd_start ),("download",cmd_download )):
        s =sub .add_parser (nome )
        s .add_argument ("target")
        _query_flags (s )
        s .set_defaults (fn =fn )
    s =sub .add_parser ("until")
    s .add_argument ("unit")
    s .add_argument ("--with-optional",action ="store_true")
    s .add_argument ("--reasons",action ="store_true")
    s .set_defaults (fn =cmd_until )
    s =sub .add_parser ("generate")
    s .add_argument ("targets",nargs ="*")
    s .add_argument ("--output",default =None )
    s .set_defaults (fn =cmd_generate )
    s =sub .add_parser ("sync-komga")
    s .add_argument ("targets",nargs ="*")
    s .add_argument ("--apply",action ="store_true")
    s .set_defaults (fn =cmd_sync_komga )
    s =sub .add_parser ("new")
    s .add_argument ("cbz",nargs ="+")
    s .add_argument ("--json",action ="store_true")
    s .set_defaults (fn =cmd_new )
    s =sub .add_parser ("apply")
    s .add_argument ("proposal",help ="proposal JSON (proposta.json / PROPOSTA.json are read when it is absent)")
    s .add_argument ("--dry-run",action ="store_true")
    s .set_defaults (fn =cmd_apply )
    s =sub .add_parser ("approve")
    s .add_argument ("ids",nargs ="*")
    s .add_argument ("--all",action ="store_true")
    s .add_argument ("--force",action ="store_true",help ="aprova mesmo com fonte só 'conhecimento geral'")
    s .set_defaults (fn =cmd_approve )
    s =sub .add_parser ("complete")
    s .add_argument ("target")
    s .add_argument ("--unmark",action ="store_true")
    s .set_defaults (fn =cmd_complete )
    sub .add_parser ("gaps").set_defaults (fn =cmd_gaps )
    s =sub .add_parser ("coverage")
    s .add_argument ("target")
    s .set_defaults (fn =cmd_coverage )
    s =sub .add_parser ("era")
    s .add_argument ("targets",nargs ="*")
    s .add_argument ("--json",action ="store_true")
    s .set_defaults (fn =cmd_era )
    return p 


def main ()->None :
    args =build_parser ().parse_args ()
    rlog =get_logger ()
    rlog .step (f"reading_order command={args .cmd }",console =False )
    if args .cmd =="approve"and not (args .ids or args .all ):
        rlog .error ("approve requires ids or --all",console =False )
        print ("ERRO: informe ids ou --all",file =sys .stderr )
        sys .exit (1 )
    rc =args .fn (args )
    rlog .ok (f"reading_order {args .cmd } exit={rc }",console =False )
    sys .exit (rc )


if __name__ =="__main__":
    main ()
