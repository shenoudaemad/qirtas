# changelog

## 1.0.0 — 2027-01-01

First release.

- `info`, `objects`, `scripts`, `text`, `scan`, all with `--json`.
- Reader: classic xref tables, xref streams with `/W` and `/Index`, object streams, `/Prev` chains for incremental updates, FlateDecode with PNG predictors, ASCIIHexDecode, ASCII85Decode, page tree walking, annotation and form-field text.
- Triage: `/JavaScript`, `/JS`, `/OpenAction`, `/AA`, `/Launch`, `/RichMedia`, `/EmbeddedFile`, `/SubmitForm`, `/GoToR`, `/ImportData`, `/XFA`, `/URI`, found as keys and as values.
- Text: content-stream operator walk with `/ToUnicode` CMap and `/Encoding /Differences` glyph-name mapping.
- `verify.py`: 6/6 page counts identical to pdfinfo and qpdf, 5/5 object sets identical to qpdf, 6/6 character-for-character against pdftotext, triage confirmed on a hand-built PDF, a broken file refused with a clear error.
