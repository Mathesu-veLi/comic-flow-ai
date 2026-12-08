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
    data =grafo .load (args .order_dir )
    errors ,warnings =grafo .validate (data )
    if errors :
        rlog .error (f"reading order validation failed: {len (errors )} error(s)",console =False )
    for a in warnings :
        print (f"[WARN] {a }",file =sys .stderr )
    if errors :
        for e in errors :
            print (f"[ERROR] {e }",file =sys .stderr )
        print (f"{len (errors )} error(s) — fix them in order/ before querying.",file =sys .stderr)
        return None 
    return data 


def _resolver (indice ):
    return lambda unit :disco .resolve_unit (unit ,indice )


def _requested_targets (data :dict ,nomes :list )->list |None :
    if not nomes :
        return list (data ["targets"])
    ids =[]
    for nome in nomes :
        aid =grafo .resolve_target (data ,nome )
        if aid is None :
            print (f"ERROR: target '{nome }' does not exist. Run 'reading_order.py targets'.",file =sys .stderr )
            return None 
        ids .append (aid )
    return ids 


def _opts (args )->dict :
    return {"optional":getattr (args ,"with_optional",False ),"since":getattr (args ,"since",None ),
    "until":getattr (args ,"until",None )}


def _query (data ,aid ,res ,complete =True ,**kw ):
    return grafo .build_query (data ,aid ,res ,complete =complete ,**kw )


def _pairs (data :dict ,ids :list ,res )->list :
    """[(complete, solo)] per target — the shape every view/sync consumes."""
    return [(_query (data ,aid ,res ,True ,optional =True ),_query (data ,aid ,res ,False ))for aid in ids ]


def cmd_validate (args )->int :
    data =grafo .load (args .order_dir )
    errors ,warnings =grafo .validate (data )
    for a in warnings :
        print (f"[WARN] {a }")
    for e in errors :
        print (f"[ERROR] {e }")
    print (f"{len (data ['targets'])} targets · {len (data ['units'])} units · "
    f"{len (errors )} error(s) · {len (warnings )} warning(s)")
    return 1 if errors else 0 


def cmd_targets (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    for aid ,target in data ["targets"].items ():
        r =_query (data ,aid ,res ,False )["summary"]
        rc =_query (data ,aid ,res ,True )["summary"]
        mark ="complete"if target .get ("complete")else "incomplete"
        sit =grafo .situacao_era (data ,aid )if target ["type"]=="character"else None 
        if sit is not None :
            mark +=" · "+("in era"if sit ["reaches"]else f"stopped at {sit ['last_date']or '?'}")
        print (f"{aid :<28} {target ['type']:<10} {target ['name']}  [{mark }]  "
        f"({r ['total']} units: HAVE {r ['tem']} · PARTIAL {r ['parcial']} · MISSING {r ['falta']}"
        f"; +{rc ['externas']} from other tracks)")
    return 0 


def _one_target (args ):
    data =_load_validated (args )
    if data is None :
        return None ,None 
    aid =grafo .resolve_target (data ,args .target )
    if aid is None :
        print (f"ERROR: target '{args .target }' does not exist. Run 'reading_order.py targets'.",file =sys .stderr )
        return None ,None 
    return data ,aid 


def _request_query (args ):
    data ,aid =_one_target (args )
    if data is None :
        return None 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    try :
        return _query (data ,aid ,res ,complete =not args .solo ,**_opts (args ))
    except ValueError as exc :
        print (f"ERROR: {exc }",file =sys .stderr )
        return None 


def cmd_start (args )->int :
    q =_request_query (args )
    if q is None :
        return 1 
    print (saidas .render_text (q ,reasons =args .reasons ))
    return 0 


def cmd_download (args )->int :
    q =_request_query (args )
    if q is None :
        return 1 
    print (saidas .render_download (q ))
    return 0 


def cmd_until (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    if args .unit not in data ["units"]:
        print (f"ERROR: unit '{args .unit }' does not exist.",file =sys .stderr )
        return 1 
    tracks =grafo .unit_tracks (data ,args .unit )
    if not tracks :
        print (f"ERROR: unit '{args .unit }' is not in any track.",file =sys .stderr )
        return 1 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    base =grafo .expand_unit (data ,args .unit ,optional =args .with_optional )
    q =grafo .build_query (data ,tracks [0 ],res ,lines_base =base )
    print (saidas .render_text (q ,reasons =args .reasons ))
    return 0 


def _output_dir (args )->str :
    if args .output :
        return os .path .abspath (args .output )
    import config 
    return os .path .join (config .DATA_DIR ,"order")


def cmd_generate (args )->int :
    data =_load_validated (args )
    ids =_requested_targets (data ,args .targets )if data else None 
    if ids is None :
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order generate -> {_output_dir (args )}",console =False )
    res =_resolver (disco .index (bib .library_root (args .lib )))
    dest =_output_dir (args )
    all_targets =list (data ["targets"])
    pairs =_pairs (data ,all_targets ,res )
    written =saidas .generate_all (pairs ,dest )
    rlog .ok (f"generated {len (written )} file(s)",console =False )
    for nome in written :
        if nome =="index.html"or os .path .splitext (nome )[0 ]in ids :
            print (f"OK {os .path .join (dest ,nome )}")
    return 0 


def cmd_sync_komga (args )->int :
    data =_load_validated (args )
    ids =_requested_targets (data ,args .targets )if data else None 
    if ids is None :
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order sync-komga apply={args .apply }",console =False )
    res =_resolver (disco .index (bib .library_root (args .lib )))
    pairs =_pairs (data ,ids ,res )
    try :
        client ,lib_id ,lib_name =komga .config_client ()
        book_map =komga .map_books (client ,lib_id ,lib_name )
        for line in komga .sync (client ,pairs ,book_map ,apply =args .apply ):
            print (line )
    except komga .KomgaErro as exc :
        rlog .error (str (exc ),console =False )
        print (f"ERROR: {exc }",file =sys .stderr )
        return 2 
    rlog .ok ("reading_order sync-komga finished",console =False )
    if not args .apply :
        print ("Dry-run: nothing was written. Use --apply to create/update the lists.")
    return 0 


def _neighbors (data :dict ,entry :dict ,limit :int =3 )->list :
    """Units that already track the same series, nearest number first, with the tracks they sit in."""
    try :
        target_num =float (entry ["number_key"].split (":")[1 ])if entry ["number_key"]else None 
    except ValueError :
        target_num =None 
    points =[]
    for uid ,u in data ["units"].items ():
        for it in grafo .all_items (u ):
            if it ["type"]=="issue"and grafo .norm (it ["series"])in entry ["series"]:
                dist =abs (float (it ["number"])-target_num )if target_num is not None else 0 
                points .append ((dist ,uid ))
    seen ,out =set (),[]
    for _ ,uid in sorted (points ):
        if uid not in seen :
            seen .add (uid )
            out .append ({"unit":uid ,"tracks":grafo .unit_tracks (data ,uid )})
    return out [:limit ]


def suggest (data :dict ,entry :dict )->dict :
    """Deterministic suggestions: targets by character / big-event StoryArc, units already covering the file."""
    covers =[]
    idx =disco .Indice ([entry ])
    for uid ,u in data ["units"].items ():
        if any (idx .match (it )for it in grafo .all_items (u )):
            covers .append (uid )
    chars ={grafo .norm (p )for p in entry ["characters"]}
    arcs ={grafo .norm (a )for a in entry ["storyarc"]}
    suggestions =[]
    for aid ,target in data ["targets"].items ():
        if target ["type"]=="character":
            hit =[p for p in target ["characters"]if grafo .norm (p )in chars ]
            if hit :
                suggestions .append ({"target":aid ,"reason":f"character {', '.join (hit )}"})
        elif grafo .norm (target ["name"])in arcs or arcs &{grafo .norm (a )for a in target .get ("aliases",[])}:
            suggestions .append ({"target":aid ,"reason":"StoryArc do evento"})
    return {"file":entry ["rel"],"already_in_units":covers ,"suggestions":suggestions ,
    "neighbors":_neighbors (data ,entry )}


def cmd_new (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    root =bib .library_root (args .lib )
    results =[]
    for cbz_path in args .cbz :
        abs_path =os .path .abspath (cbz_path )
        if not os .path .isfile (abs_path ):
            print (f"ERROR: file not found: {cbz_path }",file =sys .stderr )
            return 1 
        rel =os .path .relpath (abs_path ,root )
        entry =disco ._input (abs_path ,rel ,os .path .dirname (rel ))
        results .append (suggest (data ,entry ))
    if args .json :
        print (json .dumps (results ,indent =2 ,ensure_ascii =False ))
        return 0 
    for result in results :
        print (f"NEW: {result ['file']}")
        print (f"  already in units: {', '.join (result ['already_in_units'])or '—'}")
        print ("  suggested tracks: "+(", ".join (f"{s ['target']} ({s ['reason']})"for s in result ["suggestions"])or "—"))
        print ("  neighbors (same series): "+(", ".join (
        f"{v ['unit']} [{'/'.join (v ['tracks'])or 'no track'}]"for v in result ["neighbors"])or "—"))
    return 0 


CAMPOS_EDICAO ={"id","add_prerequisite","set_source","set_date","set_refs","set_reason"}
CAMPOS_INSERT ={"track","unit","after","before","start"}
CAMPOS_MOVE ={"track","unit","after","before","start"}


def _apply_proposal (data :dict ,proposal :dict ,group :str )->tuple :
    """Apply a proposal to a COPY. Returns (new_data, report dict). Errors go to new_data['errors']."""
    new_data =copy .deepcopy (data )
    report ={"units":[],"targets":[],"ignored":[],"edited":[],"tracks":set ()}
    for target in proposal .get ("targets",[]):
        if target .get ("id")in new_data ["targets"]:
            report ["ignored"].append (f"target {target .get ('id')} (already exists)")
        else :
            new_data ["targets"][target .get ("id","")]=target 
            new_data ["tracks"].setdefault (target .get ("id",""),[])
            report ["targets"].append (target .get ("id"))
    for unit in proposal .get ("units",[]):
        unit ={**unit ,"status":"proposed"}
        uid =unit .get ("id","")
        existing =new_data ["units"].get (uid )
        if existing is not None :
            identical ={k :v for k ,v in existing .items ()if not k .startswith ("_")}==unit 
            if identical :
                report ["ignored"].append (f"unit {uid } (identical, ignored)")
            else :
                new_data ["errors"].append (f"unit '{uid }': id already exists — choose another id")
            continue 
        unit ["_file"]=group 
        new_data ["units"][uid ]=unit 
        report ["units"].append (uid )

    for insert_item in proposal .get ("insert",[]):
        extra =set (insert_item )-CAMPOS_INSERT 
        if extra :
            new_data ["errors"].append (f"insert: fields not allowed {sorted (extra )}")
            continue 
        tid ,uid =insert_item .get ("track",""),insert_item .get ("unit","")
        if tid not in new_data ["targets"]:
            new_data ["errors"].append (f"insert: track '{tid }' does not exist (propose the target in \"targets\")")
            continue 
        if uid not in new_data ["units"]:
            new_data ["errors"].append (f"insert: unit '{uid }' does not exist")
            continue 
        if uid in new_data ["tracks"].get (tid ,[]):
            report ["ignored"].append (f"insert {uid } in {tid } (already in track)")
            continue 
        try :
            new_data ["tracks"][tid ]=grafo .insert_into_track (
            new_data ["tracks"].get (tid ,[]),uid ,insert_item .get ("after"),insert_item .get ("before"),bool (insert_item .get ("start")))
            report ["tracks"].add (tid )
        except ValueError as exc :
            new_data ["errors"].append (f"insert '{uid }' in '{tid }': {exc }")
    without_track =[u for u in report ["units"]if not grafo .unit_tracks (new_data ,u )]
    for uid in without_track :
        new_data ["errors"].append (f"new unit '{uid }' needs an \"insert\" item (track + after/before/start)")

    for edition in proposal .get ("editions",[]):
        uid =edition .get ("id","")
        unit_edit =new_data ["units"].get (uid )
        if unit_edit is None :
            new_data ["errors"].append (f"edition: unit '{uid }' does not exist")
            continue 
        extra =set (edition )-CAMPOS_EDICAO 
        if extra :
            new_data ["errors"].append (f"edition '{uid }': fields not allowed {sorted (extra )}")
            continue 
        if "set_source"in edition :
            source =edition ["set_source"]
            ok =(isinstance (source ,str )and source .strip ())or (
            isinstance (source ,list )and bool (source )
            and all (isinstance (f ,str )and f .strip ()for f in source ))
            if not ok :
                new_data ["errors"].append (f"edition '{uid }': set_source must be string or list of non-empty strings")
            elif source !=unit_edit .get ("source"):
                unit_edit ["source"]=source 
                if uid not in report ["edited"]:
                    report ["edited"].append (uid )
        if "set_date"in edition :
            date =edition ["set_date"]
            if not isinstance (date ,str )or not grafo .DATA_RE .match (date ):
                new_data ["errors"].append (f"edition '{uid }': set_date must be YYYY or YYYY-MM")
            elif date !=unit_edit .get ("date"):
                unit_edit ["date"]=date 
                if uid not in report ["edited"]:
                    report ["edited"].append (uid )
        if "set_refs"in edition :
            refs =edition ["set_refs"]
            if not isinstance (refs ,list )or not refs or not all (isinstance (r ,dict )and r for r in refs ):
                new_data ["errors"].append (f"edition '{uid }': set_refs must be non-empty list of objects")
            elif refs !=unit_edit .get ("refs"):
                unit_edit ["refs"]=refs 
                if uid not in report ["edited"]:
                    report ["edited"].append (uid )
        if "set_reason"in edition :
            reason =edition ["set_reason"]
            if not isinstance (reason ,str ):
                new_data ["errors"].append (f"edition '{uid }': set_reason must be string")
            elif reason !=unit_edit .get ("reason"):
                unit_edit ["reason"]=reason 
                if uid not in report ["edited"]:
                    report ["edited"].append (uid )
        for pre in edition .get ("add_prerequisite",[]):
            if pre not in unit_edit .setdefault ("prerequisites",[]):
                unit_edit ["prerequisites"].append (pre )
                if uid not in report ["edited"]:
                    report ["edited"].append (uid )

    for move_item in proposal .get ("move",[]):
        extra =set (move_item )-CAMPOS_MOVE 
        if extra :
            new_data ["errors"].append (f"move: fields not allowed {sorted (extra )}")
            continue 
        tid ,uid =move_item .get ("track",""),move_item .get ("unit","")
        seq =new_data ["tracks"].get (tid )
        if seq is None :
            new_data ["errors"].append (f"move: track '{tid }' does not exist")
            continue 
        if uid not in seq :
            new_data ["errors"].append (f"move: unit '{uid }' not in track '{tid }'")
            continue 
        if not (move_item .get ("after")or move_item .get ("before")or move_item .get ("start")):
            new_data ["errors"].append (f"move '{uid }': needs after, before or start")
            continue 
        remaining =[u for u in seq if u !=uid ]
        try :
            new_seq =grafo .insert_into_track (remaining ,uid ,move_item .get ("after"),move_item .get ("before"),
            bool (move_item .get ("start")))
        except ValueError as exc :
            new_data ["errors"].append (f"move '{uid }' in '{tid }': {exc }")
            continue 
        if new_seq !=seq :
            new_data ["tracks"][tid ]=new_seq 
            report ["tracks"].add (tid )
    return new_data ,report 


def cmd_apply (args )->int :
    data =grafo .load (args .order_dir )
    if data ["errors"]:
        for e in data ["errors"]:
            print (f"[ERROR] {e }",file =sys .stderr )
        return 1 
    proposal =resolve_proposal (args .proposal )
    try :
        with open (proposal ,encoding ="utf-8")as fh :
            prop =json .load (fh )
    except (OSError ,ValueError )as exc :
        print (f"ERROR: proposal unreadable ({exc })",file =sys .stderr )
        return 1 
    group =prop .get ("group","")
    if not GRUPO_RE .match (group ):
        print ("ERROR: proposal needs \"group\" (slug of file in order/unidades/)",file =sys .stderr )
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order apply proposal={proposal } dry_run={args .dry_run }",console =False )
    new_data ,report =_apply_proposal (data ,prop ,group )
    errors ,warnings =grafo .validate (new_data )
    for a in warnings :
        print (f"[WARN] {a }",file =sys .stderr )
    if errors :
        for e in errors :
            print (f"[ERROR] {e }",file =sys .stderr )
        print ("Nothing was written.",file =sys .stderr )
        return 1 
    print (f"{len (report ['units'])} new unit(s), {len (report ['edited'])} edit(s), "
    f"{len (report ['targets'])} new target(s), {len (report ['tracks'])} track(s) changed"
    +(f"; ignored: {'; '.join (report ['ignored'])}"if report ["ignored"]else ""))
    changed =report ["units"]or report ["targets"]or report ["edited"]or report ["tracks"]
    if args .dry_run or not changed :
        print ("Dry-run: nothing written."if args .dry_run else "Nothing to write.")
        return 0 
    groups ={new_data ["units"][u ]["_file"]for u in report ["units"]+report ["edited"]}
    grafo .write_all (new_data ,args .order_dir ,groups ,report ["tracks"],bool (report ["targets"]))
    rlog .ok (f"proposal applied: {len (report ['units'])} unit(s), {len (report ['edited'])} edit(s)",
    console =False )
    print ("OK written (status: proposed). Approve with: reading_order.py approve <id> ...")
    return 0 


def cmd_approve (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    ids =[u for u ,v in data ["units"].items ()if v ["status"]=="proposed"]if args .all else args .ids 
    missing =[i for i in ids if i not in data ["units"]]
    if missing :
        print (f"ERROR: unit(s) not found: {', '.join (missing )}",file =sys .stderr )
        return 1 
    weak =[i for i in ids if grafo .WEAK_SOURCE in json .dumps (data ["units"][i ].get ("source",""),ensure_ascii =False )]
    if weak and not args .force :
        print (f"ERROR: no verifiable source (only '{grafo .WEAK_SOURCE }'): {', '.join (weak )}. "
        "Request research from plan_order.sh or use --force.",file =sys .stderr )
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order approve {len (ids )} unit(s)",console =False )
    groups =set ()
    for uid in ids :
        data ["units"][uid ]["status"]="approved"
        groups .add (data ["units"][uid ]["_file"])
    grafo .write_all (data ,args .order_dir ,groups )
    rlog .ok (f"approved {len (ids )} unit(s)",console =False )
    print (f"OK {len (ids )} unit(s) approved")
    return 0 


def cmd_complete (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    aid =grafo .resolve_target (data ,args .target )
    if aid is None :
        print (f"ERROR: target '{args .target }' does not exist.",file =sys .stderr )
        return 1 
    rlog =get_logger ()
    rlog .step (f"reading_order complete {aid } unmark={args .unmark }",console =False )
    if args .unmark :
        data ["targets"][aid ].pop ("complete",None )
    else :
        data ["targets"][aid ]["complete"]=True 
    grafo .write_all (data ,args .order_dir ,targets =True )
    rlog .ok (f"target {aid } marked {'incomplete'if args .unmark else 'complete'}",
    console =False )
    print (f"OK track '{aid }' marked as {'incomplete'if args .unmark else 'complete'}")
    return 0 


def cmd_gaps (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    res =_resolver (disco .index (bib .library_root (args .lib )))
    n =0 
    for aid ,target in data ["targets"].items ():
        q =_query (data ,aid ,res ,True ,optional =True )
        if not target .get ("complete"):
            n +=1 
            print (f"[INCOMPLETE] {aid }: {len (data ['tracks'][aid ])} unit(s), never marked as tracked to origin")
        no_source =[ln ["id"]for ln in q ["linhas"]if ln ["role"]=="track"and ln ["status"]=="proposed"]
        if no_source :
            n +=1 
            print (f"[PROPOSALS] {aid }: {len (no_source )} unit(s) not yet approved")
    for uid ,u in data ["units"].items ():
        if grafo .WEAK_SOURCE in json .dumps (u .get ("source",""),ensure_ascii =False ):
            n +=1 
            print (f"[WEAK-SOURCE] {uid }: only '{grafo .WEAK_SOURCE }'")
    if data .get ("era"):
        indice =disco .index (bib .library_root (args .lib ))
        covered =era_mod .covered_by_units (data ,indice )
        for aid ,target in data ["targets"].items ():
            if target ["type"]!="character":
                continue 
            a =era_mod .analyze (data ,indice ,aid ,covered )
            if a ["reaches"]and not a ["without_unit"]:
                continue 
            n +=1 
            reason =("track does not reach it yet: ends at «"+f"{a ['last_title']}» ({a ['last_date']or 'no date'})"
            if not a ["reaches"]else "track reaches the era")
            print (f"[ERA] {aid }: {data ['era']['name']} starts in {data ['era']['start']} — {reason }; "
            f"{len (a ['without_unit'])} book(s) of the era in the library outside any unit")
    print (f"{n } pending item(s)")
    return 0 


def cmd_coverage (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    aid =grafo .resolve_target (data ,args .target )
    if aid is None or data ["targets"][aid ]["type"]!="character":
        print ("ERROR: specify a character-type target.",file =sys .stderr )
        return 1 
    indice =disco .index (bib .library_root (args .lib ))
    covered =set ()
    for u in data ["units"].values ():
        for it in grafo .all_items (u ):
            e =indice .match (it )
            if e :
                covered .add (e ["path"])
    names ={grafo .norm (p )for p in data ["targets"][aid ]["characters"]}
    by_folder ={}
    for entry in indice .entries :
        if entry ["path"]in covered or not names &{grafo .norm (p )for p in entry ["characters"]}:
            continue 
        by_folder .setdefault (os .path .dirname (entry ["rel"]),[]).append (os .path .basename (entry ["rel"]))
    total =sum (len (v )for v in by_folder .values ())
    for folder in sorted (by_folder ):
        print (f"{folder }  ({len (by_folder [folder ])})")
        for nome in sorted (by_folder [folder ])[:5 ]:
            print (f"   {nome }")
        if len (by_folder [folder ])>5 :
            print (f"   … (+{len (by_folder [folder ])-5 })")
    print (f"{total } book(s) with {', '.join (data ['targets'][aid ]['characters'])} outside any unit")
    return 0 


def cmd_era (args )->int :
    data =_load_validated (args )
    if data is None :
        return 1 
    if not data .get ("era"):
        print ("ERROR: targets.json does not have 'current_era'.",file =sys .stderr )
        return 1 
    ids =_requested_targets (data ,args .targets )
    if ids is None :
        return 1 
    ids =[a for a in ids if data ["targets"][a ]["type"]=="character"]
    if not ids :
        print ("ERROR: specify character-type target(s) (events have no era).",file =sys .stderr )
        return 1 
    indice =disco .index (bib .library_root (args .lib ))
    covered =era_mod .covered_by_units (data ,indice )
    res =[era_mod .analyze (data ,indice ,a ,covered )for a in ids ]
    era =data ["era"]
    if args .json :
        print (json .dumps ({"era":{k :era [k ]for k in ("id","name","start")},"targets":res },indent =2 ,ensure_ascii =False ))
        return 0 
    print (f"Current era: {era ['name']} (since {era ['start']})")
    for a in res :
        estado ="REACHES the era"if a ["reaches"]else "DOES NOT reach the era"
        print (f"\n{a ['target']}  {a ['name']}: {estado } — last unit «{a ['last_title']or '—'}» ({a ['last_date']or 'no date'})")
        print (f"   {a ['books_in_era']} book(s) of the era in the library · {len (a ['without_unit'])} outside any unit"
        f" · {len (a ['without_unit_parallel'])} of parallel universe (outside main track)")
        for folder ,names in sorted (era_mod .group_by_folder (a ["without_unit"]).items ()):
            print (f"   {folder }  ({len (names )})")
            for nome in sorted (names )[:3 ]:
                print (f"      {nome }")
            if len (names )>3 :
                print (f"      … (+{len (names )-3 })")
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
    s .add_argument ("--force",action ="store_true",help ="approve even with weak source only 'general knowledge'")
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
        print ("ERROR: specify ids or --all",file =sys .stderr )
        sys .exit (1 )
    rc =args .fn (args )
    rlog .ok (f"reading_order {args .cmd } exit={rc }",console =False )
    sys .exit (rc )


if __name__ =="__main__":
    main ()