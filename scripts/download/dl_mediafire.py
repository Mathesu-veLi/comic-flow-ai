"""dl_mediafire.py — MediaFire: page via curl_cffi (Chrome fingerprint) -> CDN link -> stream to .part.

Plain wget/curl get the HTML page instead of the file. Method validated by the user
(see docs/download.md). Accepts /file/ID/..., /download/ID/... and ?ID URLs as the page has them.
"""

import html 
import re 

from scripts .taxonomy import constants as C 
from scripts .cli .progress import log 
from scripts .download .dl_common import DownloadError ,cf_get ,stream_to_part 

CDN_RE =re .compile (r'href="(https?://download[^"]+)"')


def requires ():
    return None 


def cdn_link (url :str ,get =None ,verbose :bool =False )->str :
    get =get or cf_get 
    r =get (url ,timeout =C .DOWNLOAD_PAGE_TIMEOUT ,allow_redirects =True )
    if verbose :
        log (f"  [1] página: HTTP {r .status_code }, {len (r .text )} bytes")
    if r .status_code !=200 :
        raise DownloadError (f"HTTP {r .status_code } na página do MediaFire")
    found =CDN_RE .findall (r .text )
    if not found :
        raise DownloadError ("link do CDN não encontrado na página (arquivo removido?)")
    return html .unescape (found [0 ])


def download (url :str ,part :str ,label :str ="",get =None ,verbose :bool =False )->None :
    get =get or cf_get 
    direct =cdn_link (url ,get ,verbose )
    if verbose :
        log ("  [2] link do CDN obtido")
    size =stream_to_part (direct ,part ,get =get ,label =label ,verbose =verbose )
    if verbose :
        log (f"  [3] {size /1024 /1024 :.1f} MB recebidos")
