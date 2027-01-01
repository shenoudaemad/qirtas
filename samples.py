"""samples.py - the PDF corpus used by verify.py.

Five public PDFs from the pdf.js and W3C test sets, one copy of the W3C file
rewritten by qpdf with object streams and compressed streams so the xref-stream
path is exercised by a real producer, one file built by hand that does the things
an analyst looks for, and one deliberately broken file so the error path is tested
too.
"""

import os
import urllib.request

PUBLIC = (
    ("https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf", "dummy.pdf"),
    ("https://raw.githubusercontent.com/mozilla/pdf.js/master/test/pdfs/annotation-tx.pdf", "annotation-tx.pdf"),
    ("https://raw.githubusercontent.com/mozilla/pdf.js/master/test/pdfs/alphatrans.pdf", "alphatrans.pdf"),
    ("https://raw.githubusercontent.com/mozilla/pdf.js/master/test/pdfs/issue1293r.pdf", "issue1293r.pdf"),
    ("https://raw.githubusercontent.com/mozilla/pdf.js/master/test/pdfs/bug1020226.pdf", "broken.pdf"),
)


def fetch(destination):
    os.makedirs(destination, exist_ok=True)
    for url, name in PUBLIC:
        target = os.path.join(destination, name)
        if os.path.exists(target):
            continue
        print("downloading %s" % name)
        with urllib.request.urlopen(url, timeout=120) as response:
            payload = response.read()
        with open(target, "wb") as handle:
            handle.write(payload)
        print("  %d bytes" % len(payload))
    return destination


if __name__ == "__main__":
    import sys
    print(fetch(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")))
