"""pdfstruct.py - read a PDF file's structure with nothing but the standard library.

A PDF is a set of numbered objects plus a table that says where each one lives.
Reading it means four things:

  the table    a classic xref table, or (PDF 1.5 and later) an xref stream that is
               itself a compressed object; /Prev chains make incremental updates
  the objects  dictionaries, arrays, names, strings, numbers and references, plus
               streams whose bytes are usually compressed
  the filters  FlateDecode with PNG predictors, ASCIIHexDecode, ASCII85Decode
  the pages    a tree of /Pages nodes ending in /Page leaves

Only the standard library is used: zlib does the decompression, everything else is
parsing.
"""

import re
import zlib

WHITESPACE = b"\x00\t\n\x0c\r "
DELIMITERS = b"()<>[]{}/%"


class PDFError(Exception):
    pass


class Name(str):
    """A PDF name (/Type), kept distinct from a string value."""
    __slots__ = ()


class Ref(object):
    __slots__ = ("number", "generation")

    def __init__(self, number, generation):
        self.number = number
        self.generation = generation

    def __repr__(self):
        return "Ref(%d,%d)" % (self.number, self.generation)

    def __eq__(self, other):
        return isinstance(other, Ref) and (self.number, self.generation) == (other.number, other.generation)

    def __hash__(self):
        return hash((self.number, self.generation))


class Stream(object):
    __slots__ = ("dictionary", "raw")

    def __init__(self, dictionary, raw):
        self.dictionary = dictionary
        self.raw = raw

    def __repr__(self):
        return "Stream(%d bytes)" % len(self.raw)


class Lexer(object):
    def __init__(self, data, position=0):
        self.data = data
        self.position = position

    def skip_space(self):
        data = self.data
        while self.position < len(data):
            byte = data[self.position]
            if byte in WHITESPACE:
                self.position += 1
            elif byte == 0x25:  # % comment
                while self.position < len(data) and data[self.position] not in b"\r\n":
                    self.position += 1
            else:
                return

    def token(self):
        self.skip_space()
        if self.position >= len(self.data):
            return None
        data = self.data
        byte = data[self.position]
        if byte == 0x2F:  # /name
            start = self.position + 1
            position = start
            while position < len(data) and data[position] not in WHITESPACE and data[position] not in DELIMITERS:
                position += 1
            self.position = position
            raw = data[start:position]
            raw = re.sub(rb"#([0-9A-Fa-f]{2})", lambda match: bytes([int(match.group(1), 16)]), raw)
            return Name(raw.decode("latin-1"))
        if data.startswith(b"<<", self.position):
            self.position += 2
            return "<<"
        if data.startswith(b">>", self.position):
            self.position += 2
            return ">>"
        if byte == 0x5B:
            self.position += 1
            return "["
        if byte == 0x5D:
            self.position += 1
            return "]"
        if byte == 0x28:  # literal string
            return self._literal_string()
        if byte == 0x3C:  # hex string
            end = data.find(b">", self.position)
            if end < 0:
                raise PDFError("unterminated hex string")
            raw = re.sub(rb"\s+", b"", data[self.position + 1:end])
            if len(raw) % 2:
                raw += b"0"
            self.position = end + 1
            return bytes.fromhex(raw.decode("latin-1"))
        start = self.position
        position = start
        while position < len(data) and data[position] not in WHITESPACE and data[position] not in DELIMITERS:
            position += 1
        if position == start:
            self.position += 1
            return data[start:start + 1].decode("latin-1")
        word = data[start:position]
        self.position = position
        if word == b"true":
            return True
        if word == b"false":
            return False
        if word == b"null":
            return None
        if re.match(rb"^[+-]?[0-9]+$", word):
            return int(word)
        if re.match(rb"^[+-]?[0-9]*\.[0-9]+$", word):
            return float(word)
        return word.decode("latin-1")

    def _literal_string(self):
        data = self.data
        position = self.position + 1
        depth = 1
        out = bytearray()
        while position < len(data):
            byte = data[position]
            if byte == 0x5C:  # backslash
                position += 1
                if position >= len(data):
                    break
                escape = data[position]
                mapping = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}
                if escape in mapping:
                    out.append(mapping[escape])
                    position += 1
                elif escape in b"01234567":
                    digits = bytearray()
                    while position < len(data) and len(digits) < 3 and data[position] in b"01234567":
                        digits.append(data[position])
                        position += 1
                    out.append(int(digits, 8) & 0xFF)
                elif escape in b"\r\n":
                    position += 1
                else:
                    out.append(escape)
                    position += 1
                continue
            if byte == 0x28:
                depth += 1
            elif byte == 0x29:
                depth -= 1
                if depth == 0:
                    position += 1
                    break
            out.append(byte)
            position += 1
        self.position = position
        return bytes(out)


def parse_object(lexer, data=None):
    """Parse one object, resolving the N G R form into a Ref."""
    data = data if data is not None else lexer.data
    token = lexer.token()
    if token == "<<":
        result = {}
        while True:
            key = lexer.token()
            if key == ">>" or key is None:
                break
            if not isinstance(key, Name):
                continue
            result[str(key)] = parse_object(lexer, data)
        # a stream follows a dictionary directly
        saved = lexer.position
        word = lexer.token()
        if word == "stream":
            start = lexer.position
            if data[start:start + 2] == b"\r\n":
                start += 2
            elif data[start:start + 1] in (b"\n", b"\r"):
                start += 1
            end = data.find(b"endstream", start)
            if end < 0:
                raise PDFError("stream without endstream")
            raw = data[start:end]
            lexer.position = end + len(b"endstream")
            return Stream(result, raw)
        lexer.position = saved
        return result
    if token == "[":
        items = []
        while True:
            saved = lexer.position
            peek = lexer.token()
            if peek == "]" or peek is None:
                break
            lexer.position = saved
            items.append(parse_object(lexer, data))
        return items
    if isinstance(token, int):
        saved = lexer.position
        second = lexer.token()
        if isinstance(second, int):
            third = lexer.token()
            if third == "R":
                return Ref(token, second)
        lexer.position = saved
        return token
    return token


# ---- filters

def apply_predictor(data, parameters):
    predictor = parameters.get("Predictor", 1)
    if not isinstance(predictor, int) or predictor < 10:
        return data
    columns = parameters.get("Columns", 1) or 1
    colors = parameters.get("Colors", 1) or 1
    bits = parameters.get("BitsPerComponent", 8) or 8
    row_length = (columns * colors * bits + 7) // 8
    out = bytearray()
    previous = bytearray(row_length)
    position = 0
    while position + row_length < len(data) + 1:
        tag = data[position]
        row = bytearray(data[position + 1:position + 1 + row_length])
        position += 1 + row_length
        if len(row) < row_length:
            row.extend(b"\x00" * (row_length - len(row)))
        for index in range(row_length):
            left = row[index - 1] if index else 0
            up = previous[index]
            up_left = previous[index - 1] if index else 0
            if tag == 1:
                row[index] = (row[index] + left) & 0xFF
            elif tag == 2:
                row[index] = (row[index] + up) & 0xFF
            elif tag == 3:
                row[index] = (row[index] + ((left + up) >> 1)) & 0xFF
            elif tag == 4:
                estimate = left + up - up_left
                pa, pb, pc = abs(estimate - left), abs(estimate - up), abs(estimate - up_left)
                nearest = left if (pa <= pb and pa <= pc) else (up if pb <= pc else up_left)
                row[index] = (row[index] + nearest) & 0xFF
        out.extend(row)
        previous = row
    return bytes(out)


def decode_stream(stream):
    """Return the decoded bytes of a stream, applying the filters it declares."""
    data = stream.raw
    filters = stream.dictionary.get("Filter")
    parameters = stream.dictionary.get("DecodeParms") or stream.dictionary.get("DP")
    if filters is None:
        return data
    if not isinstance(filters, list):
        filters = [filters]
    if not isinstance(parameters, list):
        parameters = [parameters] * len(filters)
    for index, name in enumerate(filters):
        parameter = parameters[index] if index < len(parameters) else None
        if name in ("FlateDecode", "Fl"):
            try:
                data = zlib.decompress(data)
            except zlib.error:
                try:
                    data = zlib.decompressobj().decompress(data)
                except zlib.error as error:
                    raise PDFError("FlateDecode failed: %s" % error)
            if isinstance(parameter, dict):
                data = apply_predictor(data, parameter)
        elif name in ("ASCIIHexDecode", "AHx"):
            raw = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
            if len(raw) % 2:
                raw += b"0"
            data = bytes.fromhex(raw.decode("latin-1"))
        elif name in ("ASCII85Decode", "A85"):
            import base64
            body = data.strip()
            if body.startswith(b"<~"):
                body = body[2:]
            if not body.endswith(b"~>"):
                body += b"~>"
            data = base64.a85decode(body, adobe=True)
        else:
            raise PDFError("unsupported filter %s" % name)
    return data


# ---- the document

class Document(object):
    def __init__(self, path):
        self.path = path
        try:
            with open(path, "rb") as handle:
                self.data = handle.read()
        except (IOError, OSError) as error:
            raise PDFError("cannot read %s: %s" % (path, error))
        if b"%PDF-" not in self.data[:1024]:
            raise PDFError("%s does not start with a PDF header" % path)
        self.warnings = []
        self.header = self._header_version()
        self.offsets = {}
        self.compressed = {}
        self.trailers = []
        self.object_streams = {}
        self._read_xref()
        self._load_object_streams()

    def _header_version(self):
        match = re.search(rb"%PDF-(\d+\.\d+)", self.data[:1024])
        return match.group(1).decode("latin-1") if match else "unknown"

    # ---- xref

    def _read_xref(self):
        position = self.data.rfind(b"startxref")
        if position < 0:
            raise PDFError("no startxref: the file has no cross-reference table")
        lexer = Lexer(self.data, position + len(b"startxref"))
        offset = lexer.token()
        if not isinstance(offset, int):
            raise PDFError("startxref does not point at a number")
        seen = set()
        while isinstance(offset, int) and offset not in seen and 0 <= offset < len(self.data):
            seen.add(offset)
            trailer = self._read_xref_section(offset)
            if trailer is None:
                break
            self.trailers.append(trailer)
            offset = trailer.get("Prev")

    def _read_xref_section(self, offset):
        lexer = Lexer(self.data, offset)
        saved = lexer.position
        word = lexer.token()
        if word == "xref":
            return self._read_classic_xref(lexer)
        lexer.position = saved
        return self._read_xref_stream(offset)

    def _read_classic_xref(self, lexer):
        while True:
            saved = lexer.position
            start = lexer.token()
            if start == "trailer":
                break
            count = lexer.token()
            if not isinstance(start, int) or not isinstance(count, int):
                lexer.position = saved
                break
            for index in range(count):
                offset = lexer.token()
                generation = lexer.token()
                kind = lexer.token()
                if not isinstance(offset, int):
                    continue
                if kind == "n":
                    self.offsets[start + index] = offset
                elif kind == "f":
                    self.offsets.setdefault(start + index, None)
        return parse_object(lexer)

    def _read_xref_stream(self, offset):
        lexer = Lexer(self.data, offset)
        try:
            # skip the "N G obj" header: the stream follows it
            number = lexer.token()
            generation = lexer.token()
            keyword = lexer.token()
            if not isinstance(number, int) or keyword != "obj":
                self.warnings.append("startxref does not point at an object")
                return None
            stream = parse_object(lexer)
        except PDFError:
            return None
        if not isinstance(stream, Stream):
            self.warnings.append("startxref points at something that is not an xref stream")
            return None
        dictionary = stream.dictionary
        if dictionary.get("Type") != "XRef":
            self.warnings.append("startxref points at an object that is not /Type /XRef")
            return None
        try:
            data = decode_stream(stream)
        except PDFError as error:
            self.warnings.append(str(error))
            return None
        widths = dictionary.get("W") or []
        index = dictionary.get("Index") or [0, dictionary.get("Size", 0)]
        if len(widths) < 3:
            self.warnings.append("xref stream has a short /W array")
            return None
        entry_size = sum(widths)
        position = 0
        for pair in range(0, len(index) - 1, 2):
            first, count = index[pair], index[pair + 1]
            for number in range(first, first + count):
                if position + entry_size > len(data):
                    break
                fields = []
                cursor = position
                for width in widths:
                    fields.append(int.from_bytes(data[cursor:cursor + width], "big") if width else None)
                    cursor += width
                position += entry_size
                kind = fields[0] if fields[0] is not None else 1
                if kind == 0:
                    self.offsets.setdefault(number, None)
                elif kind == 1:
                    self.offsets[number] = fields[1]
                elif kind == 2:
                    self.compressed[number] = (fields[1], fields[2] or 0)
        return dictionary

    def _load_object_streams(self):
        for number, (container, _index) in self.compressed.items():
            if container in self.object_streams:
                continue
            try:
                stream = self.object(container)
            except PDFError:
                continue
            if not isinstance(stream, Stream):
                continue
            try:
                data = decode_stream(stream)
            except PDFError as error:
                self.warnings.append(str(error))
                continue
            count = stream.dictionary.get("N", 0)
            first = stream.dictionary.get("First", 0)
            header = data[:first].split()
            pairs = []
            for index in range(0, min(len(header) - 1, count * 2), 2):
                try:
                    pairs.append((int(header[index]), int(header[index + 1])))
                except (ValueError, IndexError):
                    break
            self.object_streams[container] = (data, first, pairs)

    # ---- objects

    def object(self, number):
        if number in self.compressed and number not in self.offsets:
            container, _index = self.compressed[number]
            entry = self.object_streams.get(container)
            if entry is None:
                raise PDFError("object %d lives in object stream %d, which was not read" % (number, container))
            data, first, pairs = entry
            for object_number, relative in pairs:
                if object_number == number:
                    lexer = Lexer(data, first + relative)
                    return parse_object(lexer)
            raise PDFError("object %d is not in object stream %d" % (number, container))
        offset = self.offsets.get(number)
        if offset is None:
            if number in self.compressed:
                return self.object(number)
            raise PDFError("object %d is free or missing" % number)
        lexer = Lexer(self.data, offset)
        parsed_number = lexer.token()
        generation = lexer.token()
        keyword = lexer.token()
        if parsed_number != number or keyword != "obj":
            self.warnings.append("xref entry for object %d points at the wrong place" % number)
        return parse_object(lexer)

    def resolve(self, value, depth=0):
        if isinstance(value, Ref) and depth < 16:
            return self.resolve(self.object(value.number), depth + 1)
        return value

    def all_objects(self):
        numbers = set(self.offsets) | set(self.compressed)
        numbers.discard(0)
        for number in sorted(numbers):
            try:
                yield number, self.object(number)
            except PDFError as error:
                self.warnings.append("object %d: %s" % (number, error))

    # ---- the document itself

    def trailer_value(self, key, default=None):
        for trailer in self.trailers:
            if key in trailer:
                return trailer[key]
        return default

    def catalog(self):
        root = self.resolve(self.trailer_value("Root"))
        if not isinstance(root, dict):
            raise PDFError("the trailer has no /Root dictionary")
        return root

    def pages(self):
        catalog = self.catalog()
        node = self.resolve(catalog.get("Pages"))
        results = []

        def walk(item, depth=0):
            if depth > 64 or not isinstance(item, dict):
                return
            children = self.resolve(item.get("Kids"))
            if item.get("Type") == "Page" or (children is None and "Contents" in item):
                results.append(item)
                return
            if isinstance(children, list):
                for child in children:
                    walk(self.resolve(child), depth + 1)

        walk(node)
        return results

    def page_text(self, page):
        contents = self.resolve(page.get("Contents"))
        streams = []
        if isinstance(contents, list):
            streams = [self.resolve(item) for item in contents]
        elif contents is not None:
            streams = [contents]
        text = []
        for stream in streams:
            if not isinstance(stream, Stream):
                continue
            try:
                data = decode_stream(stream)
            except PDFError as error:
                self.warnings.append(str(error))
                continue
            text.append(text_from_content(data, page_fonts(self, page)))
        # text that lives in annotations and form fields is part of the page too
        annotations = self.resolve(page.get("Annots"))
        if isinstance(annotations, list):
            for reference in annotations:
                annotation = self.resolve(reference)
                if not isinstance(annotation, dict):
                    continue
                subtype = str(annotation.get("Subtype", ""))
                if subtype not in ("FreeText", "Widget", "Text"):
                    continue
                for key in ("V", "Contents"):
                    value = self.resolve(annotation.get(key))
                    if isinstance(value, bytes):
                        text.append("\n" + value.decode("latin-1", "replace"))
        return "".join(text)

    def document_text(self):
        return "\n".join(self.page_text(page) for page in self.pages())


GLYPH_NAMES = {
    "space": " ", "exclam": "!", "quotedbl": '"', "numbersign": "#", "dollar": "$",
    "percent": "%", "ampersand": "&", "quotesingle": "'", "parenleft": "(", "parenright": ")",
    "asterisk": "*", "plus": "+", "comma": ",", "hyphen": "-", "period": ".", "slash": "/",
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "colon": ":", "semicolon": ";", "less": "<",
    "equal": "=", "greater": ">", "question": "?", "at": "@", "bracketleft": "[",
    "backslash": "\\", "bracketright": "]", "asciicircum": "^", "underscore": "_",
    "grave": "`", "braceleft": "{", "bar": "|", "braceright": "}", "asciitilde": "~",
    "quoteleft": "\u2018", "quoteright": "\u2019", "quotedblleft": "\u201c",
    "quotedblright": "\u201d", "endash": "\u2013", "emdash": "\u2014", "bullet": "\u2022",
    "fi": "fi", "fl": "fl", "ff": "ff", "ffi": "ffi", "ffl": "ffl", "ellipsis": "\u2026",
}


def glyph_to_unicode(name):
    if name in GLYPH_NAMES:
        return GLYPH_NAMES[name]
    if len(name) == 1:
        return name
    match = re.match(r"^uni([0-9A-Fa-f]{4})$", name)
    if match:
        return chr(int(match.group(1), 16))
    match = re.match(r"^u([0-9A-Fa-f]{4,6})$", name)
    if match:
        return chr(int(match.group(1), 16))
    return ""


def parse_tounicode(data):
    """Read the bfchar and bfrange blocks of a /ToUnicode CMap."""
    mapping = {}
    for block in re.finditer(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for pair in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block.group(1)):
            source = int(pair.group(1), 16)
            target = bytes.fromhex(pair.group(2).decode("latin-1")).decode("utf-16-be", "ignore")
            mapping[source] = target
    for block in re.finditer(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for triple in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[(.*?)\])",
                                  block.group(1), re.S):
            low = int(triple.group(1), 16)
            high = int(triple.group(2), 16)
            if triple.group(3):
                start = bytes.fromhex(triple.group(3).decode("latin-1")).decode("utf-16-be", "ignore")
                if not start:
                    continue
                base = ord(start[0])
                for offset in range(0, min(high - low + 1, 65536)):
                    mapping[low + offset] = chr(base + offset) + start[1:]
            elif triple.group(4):
                items = re.findall(rb"<([0-9A-Fa-f]+)>", triple.group(4))
                for offset, item in enumerate(items):
                    mapping[low + offset] = bytes.fromhex(item.decode("latin-1")).decode("utf-16-be", "ignore")
    return mapping


def font_map(document, font):
    """Build code -> text for one font: /ToUnicode first, then /Encoding /Differences."""
    mapping = {}
    font = document.resolve(font)
    if not isinstance(font, dict):
        return mapping
    tounicode = document.resolve(font.get("ToUnicode"))
    if isinstance(tounicode, Stream):
        try:
            mapping.update(parse_tounicode(decode_stream(tounicode)))
        except PDFError:
            pass
    encoding = document.resolve(font.get("Encoding"))
    if isinstance(encoding, dict):
        differences = document.resolve(encoding.get("Differences"))
        if isinstance(differences, list):
            code = 0
            for item in differences:
                item = document.resolve(item)
                if isinstance(item, int):
                    code = item
                elif isinstance(item, Name):
                    text = glyph_to_unicode(str(item))
                    if text and code not in mapping:
                        mapping[code] = text
                    code += 1
    return mapping


def decode_string(raw, mapping):
    if not mapping:
        return raw.decode("latin-1")
    return "".join(mapping.get(byte, "") for byte in raw)


def page_fonts(document, page):
    resources = document.resolve(page.get("Resources"))
    fonts = {}
    if isinstance(resources, dict):
        table = document.resolve(resources.get("Font"))
        if isinstance(table, dict):
            for name, reference in table.items():
                fonts[name] = font_map(document, reference)
    return fonts


TOKEN = re.compile(rb"\((?:[^()\\]|\\.)*\)|<[0-9A-Fa-f\s]*>|\[[^\]]*\]|/[^\s/<>\[\]()]+|[-+]?[0-9.]+|[A-Za-z'\"*]+")


def text_from_content(data, fonts=None):
    """Walk a content stream and collect the strings it draws.

    This reads the operators that place text (Tj, TJ, ', ") and the ones that move
    the cursor (Td, TD, T*, ET), with the font set by Tf deciding how a byte maps to
    a character. It is not a layout engine: no glyph widths, no spacing arithmetic.
    """
    fonts = fonts or {}
    mapping = {}
    pieces = []
    stack = []
    pending = []

    for match in TOKEN.finditer(data):
        token = match.group(0)
        if token.startswith(b"(") or token.startswith(b"<"):
            stack.append(("string", token))
            continue
        if token.startswith(b"["):
            stack.append(("array", token))
            continue
        if token.startswith(b"/"):
            stack.append(("name", token[1:].decode("latin-1")))
            continue
        if re.match(rb"^[-+]?[0-9.]+$", token):
            stack.append(("number", token))
            continue
        operator = token.decode("latin-1")
        if operator == "Tf":
            names = [value for kind, value in stack if kind == "name"]
            if names:
                mapping = fonts.get(names[-1], {})
        elif operator in ("Tj", "'", '"'):
            strings = [value for kind, value in stack if kind == "string"]
            if operator in ("'", '"'):
                pieces.append("\n")
            if strings:
                pending.append(decode_string(_literal(strings[-1]), mapping))
        elif operator == "TJ":
            arrays = [value for kind, value in stack if kind == "array"]
            if arrays:
                body = arrays[-1]
                for literal in re.finditer(rb"\((?:[^()\\]|\\.)*\)|<[0-9A-Fa-f\s]*>", body):
                    pending.append(decode_string(_literal(literal.group(0)), mapping))
        elif operator in ("Td", "TD", "T*", "ET"):
            if pending:
                pieces.append("".join(pending))
                pending = []
            pieces.append("\n")
        if operator not in ("true", "false", "null"):
            stack = []
    if pending:
        pieces.append("".join(pending))
    return "".join(pieces)


def _literal(raw):
    if raw.startswith(b"<"):
        cleaned = re.sub(rb"\s+", b"", raw[1:-1])
        if len(cleaned) % 2:
            cleaned += b"0"
        try:
            return bytes.fromhex(cleaned.decode("latin-1"))
        except ValueError:
            return b""
    body = raw[1:-1]
    body = re.sub(rb"\\([nrtbf()\\])", lambda match: {b"n": b"\n", b"r": b"\r", b"t": b"\t",
                                                          b"b": b"\b", b"f": b"\f",
                                                          b"(": b"(", b")": b")",
                                                          b"\\": b"\\"}[match.group(1)], body)
    return body
