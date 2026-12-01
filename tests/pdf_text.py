"""Extract the text of a ReportLab PDF, so tests can assert on what a document
SAYS rather than only that it starts with %PDF.

ReportLab writes each page's content as an ASCII85 + Flate stream of drawing
operators; text shows up as `(...) Tj` / `[(...) ...] TJ` strings. This decodes
the streams and joins those strings in reading order. It is deliberately small
and only for generated test PDFs, not a general PDF parser."""

import base64
import re
import zlib


def _decode_streams(pdf: bytes) -> list[str]:
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        raw = m.group(1).strip()
        try:
            if raw.endswith(b"~>"):
                raw = base64.a85decode(raw[:-2])
            out.append(zlib.decompress(raw).decode("latin-1"))
        except Exception:
            out.append(m.group(1).decode("latin-1", "replace"))
    return out


def _unescape(text: str) -> str:
    text = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), text)
    return re.sub(r"\\(.)", r"\1", text)


def pdf_text(pdf: bytes) -> str:
    """All text strings in the PDF, one per line, in drawing order. Text drawn
    in several fragments (word by word) is joined with spaces within a line."""
    lines = []
    for stream in _decode_streams(pdf):
        for block in re.findall(r"BT(.*?)ET", stream, re.S):
            parts = re.findall(r"\(((?:\\.|[^\\)])*)\)\s*Tj", block)
            parts += [p for arr in re.findall(r"\[(.*?)\]\s*TJ", block, re.S) for p in re.findall(r"\(((?:\\.|[^\\)])*)\)", arr)]
            if parts:
                lines.append(_unescape("".join(parts)))
    return "\n".join(lines)
