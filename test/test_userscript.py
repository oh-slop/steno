"""Runs test_userscript.html in headless Chrome, with a profile of its own.

python3 test/test_userscript.py (CHROME=/path/to/chrome if it isn't found)
"""

import html
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

chrome = os.environ.get(
    "CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
    page = subprocess.run(
        [chrome, "--headless=new", "--user-data-dir=" + profile, "--no-first-run",
         "--disable-gpu", "--virtual-time-budget=20000", "--dump-dom",
         Path(__file__).with_suffix(".html").resolve().as_uri()],
        capture_output=True, text=True, timeout=60).stdout
log = html.unescape(re.search(r'<pre id="log">(.*?)</pre>', page, re.S).group(1))
print(log, end="")
sys.exit("FAILED" in log or not log.endswith("done\n"))
