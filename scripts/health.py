"""Exit 0 as soon as the API and the page answer; 1 after the given number of tries, 2 s apart."""

import os
import sys
import time
import urllib.request

API = os.environ.get("COCKPIT_API_URL", "http://127.0.0.1:8787/api/sessions")
WEB = os.environ.get("COCKPIT_WEB_URL", "http://127.0.0.1:3000/")

tries = int(sys.argv[1]) if len(sys.argv) > 1 else 1
for attempt in range(tries):
    try:
        urllib.request.urlopen(API, timeout=5)  # noqa: S310
        urllib.request.urlopen(WEB, timeout=10)  # noqa: S310
        sys.exit(0)
    except OSError:
        if attempt + 1 < tries:
            time.sleep(2)
sys.exit(1)
