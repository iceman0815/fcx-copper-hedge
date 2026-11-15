"""Scan the report PDF for formatting artefacts (nan/None/inf, '$-') and print selected pages."""
import re
import sys

import pypdf

r = pypdf.PdfReader(sys.argv[1])
print("pages", len(r.pages))
pat = re.compile(r".{0,40}(?:\bnan\b|\bNone\b|\binf\b|\$-).{0,30}")
for i, p in enumerate(r.pages):
    t = p.extract_text()
    bad = pat.findall(t)
    if bad:
        print("page", i + 1, bad[:6])
for n in sys.argv[2:]:
    print(f"==== page {n}")
    print(r.pages[int(n) - 1].extract_text()[:3000])
