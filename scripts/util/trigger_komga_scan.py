"""
trigger_komga_scan.py — Trigger a Komga library rescan.

Usage:
    python3 scripts/trigger_komga_scan.py
"""

import sys 
import urllib .request 
import urllib .error 
import os 

sys .path .insert (0 ,os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
import config 
from scripts .util .logger import get_logger 


def trigger_scan ()->bool :
    """
    POST to Komga's scan endpoint.
    Returns True on success, False on failure.
    """
    log =get_logger ()
    url =f"{config .KOMGA_BASE_URL }/api/v1/libraries/{config .KOMGA_LIBRARY_ID }/scan"
    log .step (f"trigger_komga_scan POST {url }",console =False )
    req =urllib .request .Request (url ,method ="POST")
    req .add_header ("X-API-Key",config .KOMGA_API_KEY )
    req .add_header ("Content-Length","0")

    try :
        with urllib .request .urlopen (req ,timeout =15 )as resp :
            status =resp .status 
            if status in (200 ,202 ,204 ):
                log .ok (f"Komga scan triggered (HTTP {status })",console =False )
                print (f"OK: Komga scan triggered (HTTP {status })")
                return True 
            log .warn (f"Komga returned HTTP {status }",console =False )
            print (f"AVISO: Komga retornou HTTP {status }",file =sys .stderr )
            return False 
    except urllib .error .HTTPError as e :
        log .error (f"Komga HTTP {e .code }: {e .reason }",console =False )
        print (f"ERRO: Komga HTTP {e .code }: {e .reason }",file =sys .stderr )
        return False 
    except urllib .error .URLError as e :
        log .error (f"cannot connect to Komga: {e .reason }",console =False )
        print (f"ERRO: Não foi possível conectar ao Komga: {e .reason }",file =sys .stderr )
        return False 
    except Exception as e :
        log .error (str (e ),console =False )
        print (f"ERRO: {e }",file =sys .stderr )
        return False 


def main ():
    log =get_logger ()
    log .step ("trigger_komga_scan start",console =False )
    ok =trigger_scan ()
    log .ok (f"trigger_komga_scan finished ok={ok }",console =False )
    sys .exit (0 if ok else 1 )


if __name__ =="__main__":
    main ()
