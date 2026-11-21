"""dl_4shared.py — 4shared, BEST EFFORT. NOT VALIDATED: the user never got a working 4shared link
(old forum links are mostly dead). Same idea as MediaFire: fetch the page with curl_cffi, find a
direct download URL in it, stream it. If the page layout differs, it fails with a clear reason."""

import html 
import re 

from scripts .taxonomy import constants as C 
from scripts .download .dl_common import DownloadError ,cf_get ,stream_to_part 

LINK_RE =re .compile (r"https?://(?:[\w-]+\.)?4shared\.com/(?:download|get)/[^\"'\s<>]+")


def requires ():
    return None 


def download (url :str ,part :str ,label :str ="",get =None ,verbose :bool =False )->None :
    get =get or cf_get 
    r =get (url ,timeout =C .DOWNLOAD_PAGE_TIMEOUT ,allow_redirects =True )
    if r .status_code !=200 :
        raise DownloadError (f"HTTP {r .status_code } na página do 4shared")
    links =[html .unescape (u )for u in LINK_RE .findall (r .text )]
    if not links :
        raise DownloadError ("download link not found (4shared not validated; dead link?)",retry =False )
    stream_to_part (links [0 ],part ,get =get ,label =label ,verbose =verbose )
