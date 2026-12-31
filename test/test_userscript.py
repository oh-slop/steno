"""Runs test_userscript.html in headless Chrome, with a profile of its own.

python3 test/test_userscript.py (CHROME=/path/to/chrome if it isn't found)
"""

import base64
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

chrome = os.environ.get(
    "CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
source = Path(__file__).resolve().with_suffix(".html")
text = source.read_text()
# The page's own LESSONS, zipped as Plover would: one deflated, the rest not.
lessons = re.search(r"const LESSONS = ({.*?\n});", text, re.S).group(1)
lessons = json.loads(re.sub(r'" \+\s*"|,(?=\s*}$)', "", lessons))
file = io.BytesIO()
with zipfile.ZipFile(file, "w") as archive:
    for name, words in lessons.items():
        archive.writestr(name + ".txt", words,
                         zipfile.ZIP_DEFLATED if name == "10-b" else zipfile.ZIP_STORED)
text = text.replace("@ZIP@", base64.b64encode(file.getvalue()).decode())
text = text.replace("../typey-type-hints.user.js",
                    (source.parent.parent / "typey-type-hints.user.js").as_uri())
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
    test = Path(profile, "test.html")
    test.write_text(text)
    page = subprocess.run(
        [chrome, "--headless=new", "--user-data-dir=" + profile, "--no-first-run",
         "--disable-gpu", "--virtual-time-budget=40000", "--dump-dom",
         test.resolve().as_uri()],
        capture_output=True, text=True, timeout=60).stdout
log = html.unescape(re.search(r'<pre id="log">(.*?)</pre>', page, re.S).group(1))
print(log, end="")
sys.exit("FAILED" in log or not log.endswith("done\n"))
