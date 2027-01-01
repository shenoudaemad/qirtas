"""samples.py - the PDF corpus used by verify.py.

Five public PDFs from the pdf.js and W3C test sets, one copy of the W3C file
rewritten by qpdf with object streams and compressed streams so the xref-stream
path is exercised by a real producer, one file built by hand that does the things
an analyst looks for, and one deliberately broken file so the error path is tested
too.
"""

import os
import shutil
import subprocess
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

    # a copy with object streams and compressed streams, so the xref-stream path is
    # exercised by a real producer. This needs qpdf; without it the corpus is one
    # file smaller and verify.py says so.
    rewritten = os.path.join(destination, "dummy-objstm.pdf")
    source = os.path.join(destination, "dummy.pdf")
    if os.path.exists(source) and not os.path.exists(rewritten):
        if shutil.which("qpdf"):
            subprocess.run(["qpdf", "--object-streams=generate", "--stream-data=compress",
                            source, rewritten], check=False, timeout=120)
            print("rewrote dummy.pdf with qpdf into dummy-objstm.pdf")
        else:
            print("qpdf not found: dummy-objstm.pdf will not be part of the corpus")
    build_active(os.path.join(destination, "active.pdf"))
    return destination


def build_active(target):
    """A small PDF that does the things an analyst looks for: an /OpenAction that
    runs a /JavaScript action, a page-level /AA, and an embedded file. Written by
    hand so the expected answer is known before the scan runs."""
    if os.path.exists(target):
        return target
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /OpenAction 5 0 R /Names << /EmbeddedFiles 8 0 R >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R "
        b"/Resources << /Font << /F1 6 0 R >> >> /AA << /O 5 0 R >> >>",
        None,
        b"<< /S /JavaScript /JS (app.alert('hello'); var x = 1;) >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Filespec /F (payload.bin) /EF << /F 9 0 R >> >>",
        b"<< /Names [(payload.bin) 7 0 R] >>",
        None,
    ]
    content = b"BT /F1 12 Tf 20 100 Td (Hello from qirtas) Tj ET"
    payload = b"MZ\x90\x00this is not a real executable, it is a payload placeholder"
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(out))
        if index == 4:
            out += b"4 0 obj\n<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream\nendobj\n"
        elif index == 9:
            out += (b"9 0 obj\n<< /Type /EmbeddedFile /Length %d >>\nstream\n" % len(payload)
                    + payload + b"\nendstream\nendobj\n")
        else:
            out += b"%d 0 obj\n" % index + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += (b"trailer\n<< /Size %d /Root 1 0 R /Info << /Title (qirtas test document) "
            b"/Producer (qirtas samples) >> >>\n" % (len(objects) + 1))
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    with open(target, "wb") as handle:
        handle.write(bytes(out))
    print("built active.pdf (%d bytes)" % len(out))
    return target


if __name__ == "__main__":
    import sys
    print(fetch(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")))
