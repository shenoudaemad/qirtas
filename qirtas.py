#!/usr/bin/env python3
"""qirtas - look inside a PDF: its structure, its objects, and the parts that run code.

    qirtas info    file.pdf     # version, pages, objects, xref kind, encryption
    qirtas objects file.pdf     # every object with its type and stream size
    qirtas scripts file.pdf     # JavaScript, OpenAction, Launch, embedded files
    qirtas text    file.pdf     # the strings the content streams draw
    qirtas scan    ./pdfs       # a table over a directory

Read-only, offline, standard library only.
"""

import argparse
import json
import os
import sys

import pdfstruct

INTERESTING = {
    "JavaScript": "high",
    "JS": "high",
    "OpenAction": "high",
    "AA": "high",
    "Launch": "high",
    "RichMedia": "high",
    "EmbeddedFile": "medium",
    "EmbeddedFiles": "medium",
    "SubmitForm": "medium",
    "GoToR": "medium",
    "ImportData": "medium",
    "URI": "low",
    "AcroForm": "low",
    "XFA": "high",
}


def decode_text(value):
    """A PDF text string is UTF-16BE when it starts with a byte-order mark, and
    PDFDocEncoding (close enough to latin-1 for the fields we print) otherwise."""
    if not isinstance(value, bytes):
        return str(value)
    if value.startswith(b"\xfe\xff"):
        return value[2:].decode("utf-16-be", "replace")
    if value.startswith(b"\xff\xfe"):
        return value[2:].decode("utf-16-le", "replace")
    return value.decode("latin-1", "replace")


def summarise(document):
    pages = document.pages()
    objects = 0
    streams = 0
    filters = {}
    for _number, value in document.all_objects():
        objects += 1
        if isinstance(value, pdfstruct.Stream):
            streams += 1
            declared = value.dictionary.get("Filter")
            if isinstance(declared, list):
                for item in declared:
                    filters[str(item)] = filters.get(str(item), 0) + 1
            elif declared:
                filters[str(declared)] = filters.get(str(declared), 0) + 1
    return {"pages": len(pages), "objects": objects, "streams": streams, "filters": filters}


def command_info(document, args):
    summary = summarise(document)
    trailer = document.trailers[0] if document.trailers else {}
    data = {
        "path": document.path,
        "version": document.header,
        "pages": summary["pages"],
        "objects": summary["objects"],
        "streams": summary["streams"],
        "filters": summary["filters"],
        "xref_entries": len(document.offsets),
        "compressed_objects": len(document.compressed),
        "incremental_updates": max(0, len(document.trailers) - 1),
        "encrypted": "Encrypt" in trailer,
        "linearized": any(isinstance(value, dict) and value.get("Linearized")
                          for _number, value in document.all_objects()),
        "info": None,
        "warnings": document.warnings,
    }
    info = document.resolve(trailer.get("Info"))
    if isinstance(info, dict):
        data["info"] = {key: decode_text(value) for key, value in info.items()}
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    print("qirtas %s" % document.path)
    print("  version      %s" % data["version"])
    print("  pages        %d" % data["pages"])
    print("  objects      %d (%d streams, %d inside object streams)"
          % (data["objects"], data["streams"], data["compressed_objects"]))
    print("  xref         %d entries, %d incremental update(s)" % (data["xref_entries"], data["incremental_updates"]))
    print("  filters      %s" % (", ".join("%s %d" % item for item in sorted(data["filters"].items())) or "none"))
    print("  encrypted    %s" % ("yes" if data["encrypted"] else "no"))
    print("  linearized   %s" % ("yes" if data["linearized"] else "no"))
    if data["info"]:
        for key in ("Title", "Author", "Producer", "Creator", "CreationDate"):
            if key in data["info"]:
                print("  %-12s %s" % (key.lower(), str(data["info"][key])[:80]))
    for warning in document.warnings[:5]:
        print("  warning      %s" % warning)
    return 0


def command_objects(document, args):
    rows = []
    for number, value in document.all_objects():
        row = {"object": number, "kind": type(value).__name__}
        if isinstance(value, dict):
            row["type"] = str(value.get("Type", "")) or None
            row["subtype"] = str(value.get("Subtype", "")) or None
        elif isinstance(value, pdfstruct.Stream):
            row["type"] = str(value.dictionary.get("Type", "")) or None
            row["subtype"] = str(value.dictionary.get("Subtype", "")) or None
            row["stream_bytes"] = len(value.raw)
            row["filter"] = str(value.dictionary.get("Filter", "")) or None
        else:
            row["type"] = None
            row["subtype"] = None
        rows.append(row)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    for row in rows:
        print("%-6d %-10s %-14s %-12s %s"
              % (row["object"], row["kind"], row["type"] or "-", row["subtype"] or "-",
                 ("%d bytes %s" % (row["stream_bytes"], row["filter"] or "")) if "stream_bytes" in row else ""))
    print("\n%d objects" % len(rows))
    return 0


def scan_names(value, depth=0):
    """Every name that appears inside a value, however deep. /JavaScript usually
    shows up as the value of /S rather than as a key."""
    found = set()
    if depth > 6:
        return found
    if isinstance(value, pdfstruct.Name):
        found.add(str(value))
    elif isinstance(value, dict):
        for item in value.values():
            found |= scan_names(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            found |= scan_names(item, depth + 1)
    return found


def find_interesting(document):
    hits = []
    for number, value in document.all_objects():
        dictionary = value.dictionary if isinstance(value, pdfstruct.Stream) else value
        if not isinstance(dictionary, dict):
            continue
        names = scan_names(dictionary)
        for name in sorted(names & set(INTERESTING)):
            if name not in dictionary:
                hits.append({"object": number, "key": "/" + name, "severity": INTERESTING[name],
                             "detail": "appears inside the object"})
        for key in dictionary:
            if key in INTERESTING:
                detail = dictionary[key]
                if isinstance(detail, pdfstruct.Ref):
                    detail = "-> object %d" % detail.number
                elif isinstance(detail, pdfstruct.Stream):
                    detail = "%d stream bytes" % len(detail.raw)
                elif isinstance(detail, (dict, list)):
                    detail = "(%s)" % type(detail).__name__
                hits.append({"object": number, "key": key, "severity": INTERESTING[key],
                             "detail": str(detail)[:80]})
        if isinstance(value, pdfstruct.Stream) and value.dictionary.get("Subtype") == "Form":
            hits.append({"object": number, "key": "Form XObject", "severity": "low", "detail": ""})
    order = {"high": 0, "medium": 1, "low": 2}
    hits.sort(key=lambda item: (order[item["severity"]], item["object"]))
    return hits


def command_scripts(document, args):
    hits = find_interesting(document)
    if args.json:
        print(json.dumps({"path": document.path, "hits": hits}, indent=2))
        return 0
    print("qirtas %s" % document.path)
    if not hits:
        print("  nothing that runs code: no /JavaScript, /OpenAction, /Launch or embedded files")
        return 0
    for hit in hits:
        print("  %-6s object %-5d %-14s %s" % (hit["severity"], hit["object"], hit["key"], hit["detail"]))
    print("\n%d entries" % len(hits))
    return 0


def command_text(document, args):
    text = document.document_text()
    if args.json:
        print(json.dumps({"path": document.path, "text": text}, indent=2))
        return 0
    print(text[:args.limit * 80] if args.limit else text)
    return 0


def command_scan(args):
    rows = []
    for root, _directories, files in os.walk(args.path):
        for name in sorted(files):
            if not name.lower().endswith(".pdf"):
                continue
            full = os.path.join(root, name)
            try:
                document = pdfstruct.Document(full)
                summary = summarise(document)
                hits = find_interesting(document)
            except pdfstruct.PDFError as error:
                rows.append({"path": full, "error": str(error)})
                continue
            rows.append({"path": full, "pages": summary["pages"], "objects": summary["objects"],
                         "streams": summary["streams"], "high": sum(1 for item in hits if item["severity"] == "high"),
                         "hits": hits})
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print("%-44s %-6s %-8s %-8s %s" % ("file", "pages", "objects", "streams", "high"))
    for row in rows:
        if "error" in row:
            print("%-44s %s" % (os.path.basename(row["path"])[:44], row["error"]))
            continue
        print("%-44s %-6d %-8d %-8d %d"
              % (os.path.basename(row["path"])[:44], row["pages"], row["objects"], row["streams"], row["high"]))
    print("\n%d files" % len(rows))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="qirtas", description="look inside a PDF")
    sub = parser.add_subparsers(dest="command")

    info = sub.add_parser("info", help="version, pages, objects, xref, encryption")
    info.add_argument("file")
    info.add_argument("--json", action="store_true")

    objects = sub.add_parser("objects", help="every object")
    objects.add_argument("file")
    objects.add_argument("--json", action="store_true")

    scripts = sub.add_parser("scripts", help="JavaScript, OpenAction, Launch, embedded files")
    scripts.add_argument("file")
    scripts.add_argument("--json", action="store_true")

    text = sub.add_parser("text", help="the strings the content streams draw")
    text.add_argument("file")
    text.add_argument("--limit", type=int, default=0)
    text.add_argument("--json", action="store_true")

    scan = sub.add_parser("scan", help="a table over a directory")
    scan.add_argument("path")
    scan.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    if args.command == "scan":
        return command_scan(args)
    try:
        document = pdfstruct.Document(args.file)
    except pdfstruct.PDFError as error:
        print("qirtas: %s" % error, file=sys.stderr)
        return 2
    handler = {"info": command_info, "objects": command_objects, "scripts": command_scripts,
               "text": command_text}[args.command]
    return handler(document, args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        os._exit(0)
