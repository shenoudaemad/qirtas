# qirtas — مفتّش بنية PDF، بينافس Adobe Acrobat (مقفول)

**بنافس:** Adobe Acrobat (مقفول) كأداة PDF المرجعية. البدائل المفتوحة الموجودة established: pdfid وpdf-parser (Didier Stevens)، qpdf، mutool — والقارن معاهم بالأرقام تحت.
**بنكسب فين:** ملف Python واحد بالمكتبة الستاندرد (zlib بس)؛ بيقرا الـxref الكلاسيكي والـxref streams والـobject streams؛ وبيعرض البنية كاملة (كائنات، streams، فلاتر، تحديثات تراكمية، تشفير) ومعاها عرض ترياج للأشياء اللي بتشتغل: /JavaScript، /JS، /OpenAction، /AA، /Launch، /EmbeddedFile؛ وبيستخرج النص اللي الـcontent streams بترسمه (مع /ToUnicode و/Encoding /Differences)؛ وJSON.
**متأخرين فين:** مفيش فك تشفير (الملفات المشفّرة بتتقرا كبنية بس)، الفلاتر المدعومة Flate/ASCIIHex/ASCII85 بس (DCT وLZW وJPX بتتعدّ ومش بتتفك)، مفيش معالجة خاصة للملفات linearized، استخراج النص مش محرك تنسيق (مفيش حساب لعرض الحروف فالمسافات بتتحدد باللي الكاتب كتبه)، مفيش خطوط CID ثنائية البايت، ومفيش إصلاح لـxref مكسور.

Look inside a PDF: its structure, its objects, and the parts that run code. Standard library only.

**Competes with:** Adobe Acrobat (closed), the reference PDF tool. Established open alternatives: pdfid and pdf-parser (Didier Stevens), qpdf, mutool — compared against them below.
**Ahead on:** one file with no dependencies; reads classic xref tables, xref streams and object streams; reports the structure (objects, streams, filters, incremental updates, encryption) next to a triage view of the things that run code (`/JavaScript`, `/JS`, `/OpenAction`, `/AA`, `/Launch`, `/EmbeddedFile`); extracts the text the content streams draw, through `/ToUnicode` and `/Encoding /Differences`; JSON throughout.
**Behind on:** no decryption (an encrypted file is read as structure only); only Flate, ASCIIHex and ASCII85 filters are decoded (DCT, LZW and JPX streams are listed, not decoded); no special handling for linearized files; the text extractor is not a layout engine (no glyph widths, so word spacing is whatever the producer wrote); two-byte CID fonts are not mapped; a broken xref is not repaired.

## Run it

```bash
python3 qirtas.py info    file.pdf     # version, pages, objects, xref, filters, encryption
python3 qirtas.py objects file.pdf     # every object with its type and stream size
python3 qirtas.py scripts file.pdf     # JavaScript, OpenAction, Launch, embedded files
python3 qirtas.py text    file.pdf     # the characters the content streams draw
python3 qirtas.py scan    ./pdfs --json
```

## Measured against three independent readers

Corpus: six public PDFs (W3C's dummy file, four from the pdf.js test set), one copy of the W3C file rewritten by qpdf with object streams and compressed streams so the xref-stream path is exercised by a real producer, one PDF built by hand with `/OpenAction`, a `/JavaScript` action and an embedded file, and one deliberately broken file.

| check | result |
|---|---|
| page count vs `pdfinfo` and `qpdf --json` | 6/6 identical |
| object number sets vs `qpdf --json` | 5/5 identical |
| characters vs `pdftotext` (whitespace ignored) | 6/6 identical |
| triage on the hand-built PDF | `/OpenAction`, `/JavaScript`, `/EmbeddedFile` all reported |
| triage on the clean W3C PDF | 0 findings, 0 high |
| a file with no `startxref` | refused with "no cross-reference table", exit 2 |

The text comparison ignores whitespace on purpose: `pdftotext` knows glyph widths and inserts the spaces a producer left implicit, and qirtas does no width arithmetic. Comparing the characters in order measures what the content streams actually draw. On these files the characters match exactly, including the one whose text lives in a form field rather than in the page content.

**Read that honestly.** Six public files is a small corpus, and every one of them is a well-formed PDF. The object comparison against qpdf is the strongest structural check here; the page counts agree with two independent readers. Nothing in this corpus is a malicious PDF: the file that exercises the triage path was written by hand so the expected answer would be known, which means the triage was tested against a case designed to be found.

## Screenshots

![info and scripts](assets/info.png)
`qirtas info` on a qpdf-written file with object streams, then `qirtas scripts` on the hand-built PDF.

![scan](assets/scan.png)
`qirtas scan`: every PDF in the corpus with pages, objects, streams and high-severity findings.

![verify](assets/verify.png)
`python3 verify.py`: the comparison against pdfinfo, qpdf and pdftotext, plus the triage and error cases.

## Limits, written down

- Encrypted files: the structure is listed, the content is not decrypted, so text extraction returns nothing useful and the triage still works.
- Filters: Flate, ASCIIHex and ASCII85 are decoded. A DCT (JPEG) or JPX stream is reported by name and left as bytes.
- Text extraction: no glyph widths, no font metrics, no two-byte CID mapping. Text in a scanned image is not text.
- No xref repair. A file whose cross-reference table is wrong is reported as broken rather than guessed at.
- Linearized files are read through their xref like any other; the linearization hints are not used.
- The corpus is six well-formed public files plus one hand-built one. No malicious PDF, no encrypted PDF and no scanned document is in these numbers.
- Read-only.

## Files

`qirtas.py` the CLI · `pdfstruct.py` the parser, filters and text extraction · `samples.py` the corpus · `verify.py` the comparison.

MIT.
