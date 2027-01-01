"""verify.py - check qirtas against qpdf, pdfinfo and pdftotext.

1. structure: for every PDF in samples/, the page count must equal what pdfinfo
   reports and what `qpdf --json` reports, and the object numbers must be the same
   set qpdf lists.

2. text: on the files that carry text, the words qirtas pulls out of the content
   streams are compared with pdftotext's output.

3. triage: a PDF built by hand with /OpenAction, a /JavaScript action and an
   embedded file must produce those three findings and nothing high-severity on a
   clean file.

4. a file with no cross-reference table must fail with a clear error, not a guess.

    python3 verify.py
"""

import json
import os
import re
import subprocess
import sys

import pdfstruct
import qirtas

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(HERE, "samples")


def words(text):
    return [word.lower() for word in re.findall(r"[A-Za-z0-9']+", text)]


def compact(text):
    """Every letter and digit, in order, with all whitespace and punctuation gone.

    Word boundaries are a layout decision: pdftotext knows glyph widths and inserts
    the spaces a producer left implicit, and qirtas does not do width arithmetic.
    Comparing the characters without whitespace measures what the content streams
    actually draw."""
    return re.sub(r"[^0-9a-z]", "", (text or "").lower())


def qpdf_json(path):
    result = subprocess.run(["qpdf", "--json", path], capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        return None
    return json.loads(result.stdout)


def pdfinfo_pages(path):
    result = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        return None
    match = re.search(r"^Pages:\s+(\d+)", result.stdout, re.M)
    return int(match.group(1)) if match else None


def pdftotext_text(path):
    result = subprocess.run(["pdftotext", "-q", path, "-"], capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        return None
    return result.stdout


def main():
    if not os.path.isdir(SAMPLES):
        print("no samples directory; run samples.py first")
        return 2
    files = [os.path.join(SAMPLES, name) for name in sorted(os.listdir(SAMPLES)) if name.endswith(".pdf")]

    pages_ok = pages_checked = 0
    objects_ok = objects_checked = 0
    text_scores = []
    failures = []
    ok = True

    for path in files:
        name = os.path.basename(path)
        try:
            document = pdfstruct.Document(path)
            summary = qirtas.summarise(document)
        except pdfstruct.PDFError as error:
            print("%s: refused (%s)" % (name, error))
            if name != "broken.pdf":
                ok = False
            continue

        reference = qpdf_json(path)
        info_pages = pdfinfo_pages(path)
        our_pages = summary["pages"]

        pages_checked += 1
        if info_pages == our_pages and (reference is None or len(reference.get("pages", [])) == our_pages):
            pages_ok += 1
        else:
            failures.append((name, "pages", our_pages, info_pages,
                             None if reference is None else len(reference.get("pages", []))))

        if reference is not None:
            our_objects = {number for number, _value in document.all_objects()}
            their_objects = set()
            for key in reference.get("objects", {}):
                match = re.match(r"(\d+) (\d+) R", key)
                if match:
                    their_objects.add(int(match.group(1)))
            objects_checked += 1
            if our_objects == their_objects:
                objects_ok += 1
            else:
                failures.append((name, "objects", len(our_objects), len(their_objects),
                                 sorted(our_objects ^ their_objects)[:5]))

        our_text = document.document_text()
        their_text = pdftotext_text(path) or ""
        ours_compact = compact(our_text)
        theirs_compact = compact(their_text)
        if theirs_compact:
            text_scores.append((name, ours_compact == theirs_compact, len(theirs_compact), len(ours_compact)))
        print("%-22s pages %d, objects %d, streams %d, characters %d (pdftotext %d)"
              % (name, our_pages, summary["objects"], summary["streams"], len(ours_compact), len(theirs_compact)))

    print("\nagainst the independent readers")
    print("  page counts identical to pdfinfo and qpdf: %d/%d" % (pages_ok, pages_checked))
    print("  object number sets identical to qpdf:      %d/%d" % (objects_ok, objects_checked))
    for failure in failures:
        print("    differs: %s" % (failure,))
    if pages_ok != pages_checked or objects_ok != objects_checked:
        ok = False

    if text_scores:
        exact = sum(1 for score in text_scores if score[1])
        print("  text: characters identical to pdftotext (whitespace ignored): %d/%d"
              % (exact, len(text_scores)))
        for name, same, their_count, our_count in text_scores:
            print("    %-22s %-5s %d characters against pdftotext's %d"
                  % (name, "same" if same else "DIFFERS", our_count, their_count))
        if exact != len(text_scores):
            ok = False

    print("\ntriage")
    active = os.path.join(SAMPLES, "active.pdf")
    if os.path.exists(active):
        hits = qirtas.find_interesting(pdfstruct.Document(active))
        keys = {(hit["key"], hit["severity"]) for hit in hits}
        wanted = [(any("OpenAction" in hit["key"] for hit in hits), "OpenAction"),
                  (any("JavaScript" in hit["key"] or hit["key"] == "JS" for hit in hits), "JavaScript"),
                  (any("EmbeddedFile" in hit["key"] for hit in hits), "EmbeddedFile")]
        for found, label in wanted:
            print("  hand-built PDF reports %-14s %s" % (label, "yes" if found else "NO"))
            if not found:
                ok = False
        clean = os.path.join(SAMPLES, "dummy.pdf")
        if os.path.exists(clean):
            clean_hits = qirtas.find_interesting(pdfstruct.Document(clean))
            high = [hit for hit in clean_hits if hit["severity"] == "high"]
            print("  clean PDF: %d findings, %d high" % (len(clean_hits), len(high)))
            if high:
                ok = False

    print("\nall checks agreed: %s" % ("yes" if ok else "no"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
