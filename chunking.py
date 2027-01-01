"""Text extraction, cleaning and heading-aware chunking."""
from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Union

from .config import CHUNK_OVERLAP, CHUNK_SIZE, MAX_UPLOAD_BYTES

HEADING_RE = re.compile(
    r"^(?:SCHEDULE\s+\d+.*"
    r"|Part\s+[A-Z]\s*-.*"
    r"|\d{1,2}\.\s+[A-Z][A-Z ,&/()-]{3,}"
    r"|\d{1,2}\.\s+[A-Z][A-Za-z ,&/()-]{3,70}"
    r"|[A-Z][A-Z ,&/()-]{12,})$",
    re.M,
)


@dataclass
class Chunk:
    index: int
    text: str       # exact slice of the cleaned document text
    start: int
    end: int
    heading: str    # nearest preceding heading, e.g. "Part D - Customer Employee Directory"


def extract_pages(source: Union[str, Path, bytes], filename: str = "") -> list[str]:
    """Return one string per page (PDF) or a single string (TXT)."""
    name = (filename or (str(source) if not isinstance(source, bytes) else "")).lower()
    if isinstance(source, (str, Path)):
        data = Path(source).read_bytes()
    else:
        data = source
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(f"File too large ({len(data)/1e6:.1f} MB > {MAX_UPLOAD_BYTES/1e6:.0f} MB)")
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return [(p.extract_text() or "") for p in reader.pages]
    return [data.decode("utf-8", errors="replace")]


def strip_repeated(pages: list[str]) -> list[str]:
    """Drop running headers/footers that repeat on most pages."""
    if len(pages) < 3:
        return pages
    counts: Counter = Counter()
    for p in pages:
        keys = {re.sub(r"\bPage\s+\d+\b", "", ln).strip() for ln in p.splitlines()}
        counts.update(k for k in keys if k)
    repeated = {k for k, n in counts.items() if n >= max(3, int(0.6 * len(pages)))}
    return ["\n".join(ln for ln in p.splitlines() if re.sub(r"\bPage\s+\d+\b", "", ln).strip() not in repeated)
            for p in pages]


def clean_pages(pages: list[str]) -> str:
    """Drop running headers/footers, repair line-wrapped emails, join pages."""
    pages = strip_repeated(pages)
    text = "\n\n".join(pages)
    text = re.sub(r"(?m)^\s*Page\s+\d+\s*$\n?", "", text)  # standalone page-number lines
    return normalize_text(text)


# ---------------------------------------------------------------------------------------- source locations
def _norm_line(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def build_line_index(pages: list[str], count_blank: bool = False) -> dict:
    """normalized line text -> [(page, line_no)].  PDF: line_no counts the non-empty text lines of the page
    (running headers and 'Page N' lines excluded). TXT (count_blank=True): real file line numbers."""
    pages = strip_repeated(pages) if not count_blank else pages
    idx: dict = {}
    for pi, page in enumerate(pages, 1):
        n = 0
        for raw in page.splitlines():
            if not count_blank and (not raw.strip() or re.fullmatch(r"\s*Page\s+\d+\s*", raw)):
                continue
            n += 1
            key = _norm_line(raw)
            if key:
                idx.setdefault(key, []).append((pi, n))
    return idx


def locate_chunk(chunk_text: str, idx: dict, hint: tuple = (1, 0)):
    """((page, line) start, (page, line) end) of a chunk, or None. Uses exact line matches, moving forward only."""
    keys = [_norm_line(l) for l in chunk_text.splitlines() if l.strip()]

    def pick(key, floor):
        locs = idx.get(key)
        if not locs:
            return None
        return next((loc for loc in locs if loc >= floor), locs[-1])

    start = next((loc for loc in (pick(k, hint) for k in keys[:8]) if loc), None)
    if start is None:
        return None
    end = start
    for k in reversed(keys[-8:]):
        loc = pick(k, start)
        if loc and loc >= start:
            end = loc
            break
    return start, end


_CLAUSE_RE = re.compile(r"(?m)^\s*(\d{1,2}\.\d{1,2})\b")


def clause_range(text: str) -> str:
    nums = _CLAUSE_RE.findall(text)
    if not nums:
        return ""
    return nums[0] if nums[0] == nums[-1] else f"{nums[0]}\u2013{nums[-1]}"


_LABELS = ("By", "Name", "Title", "Position", "Role", "Email", "E-mail", "Phone", "Tel", "Date", "Signature")
_LABEL_RE = re.compile(r"^\s*(" + "|".join(_LABELS) + r")\s*:", re.I)


def fix_two_column_blocks(text: str, min_pairs: int = 3) -> str:
    """PDF extraction interleaves two-column layouts (e.g. signature blocks) line by line:
        Name: A / Name: B / Title: A / Title: B / Email: A / Email: B
    A reader (or LLM) then pairs the wrong name with the wrong e-mail. Rebuild one block per column."""
    lines, out, i = text.split("\n"), [], 0
    while i < len(lines):
        j, left, right = i, [], []
        while j + 1 < len(lines):
            m1, m2 = _LABEL_RE.match(lines[j]), _LABEL_RE.match(lines[j + 1])
            if m1 and m2 and m1.group(1).lower() == m2.group(1).lower():
                left.append(lines[j].strip())
                right.append(lines[j + 1].strip())
                j += 2
            else:
                break
        if len(left) < min_pairs:
            out.append(lines[i])
            i += 1
            continue
        h1, h2 = "Signatory 1 (left column)", "Signatory 2 (right column)"
        tail = out[-6:]
        idx = [len(out) - len(tail) + k for k, ln in enumerate(tail) if ln.strip().lower().startswith("signed for")]
        if len(idx) == 2:  # fold "Signed for <party A> ... Signed for <party B>" into the block headers
            h1 = " ".join(x.strip() for x in out[idx[0]:idx[1]]).replace("Signed for", "Signatory for", 1)
            h2 = " ".join(x.strip() for x in out[idx[1]:]).replace("Signed for", "Signatory for", 1)
            del out[idx[0]:]
        out += [h1 + ":"] + left + [h2 + ":"] + right
        i = j
    return "\n".join(out)


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    # "daniel.koh\n@example.com" -> "daniel.koh@example.com" (PDF line-wrap inside an email)
    text = re.sub(r"([A-Za-z0-9._%+-])[ \t]*\n[ \t]*(@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)", r"\1\2", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = fix_two_column_blocks(text)
    return text.strip()


def split_spans(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    n, start = len(text), 0
    while start < n:
        end = min(start + size, n)
        if end < n:
            floor = start + int(size * 0.6)
            for sep in ("\n\n", "\n", ". ", " "):
                idx = text.rfind(sep, floor, end)
                if idx != -1:
                    end = idx + len(sep)
                    break
        spans.append((start, end))
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return spans


def find_headings(text: str) -> list[tuple[int, str]]:
    return [(m.start(), m.group(0).strip()) for m in HEADING_RE.finditer(text)]


def chunk_document(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[Chunk]:
    headings = find_headings(text)
    chunks: list[Chunk] = []
    for i, (s, e) in enumerate(split_spans(text, size, overlap)):
        heading = ""
        for pos, h in headings:
            if pos <= s:
                heading = h
            else:
                break
        # If the chunk starts mid-section but contains a newer heading near its top, prefer it.
        for pos, h in headings:
            if s < pos < s + 80:
                heading = h
        chunks.append(Chunk(index=i, text=text[s:e], start=s, end=e, heading=heading))
    return chunks


# ---------------------------------------------------------------------------------------- section-level groups
_SECTION_RE = re.compile(r"(?m)^(\d{1,2})\.\s+[A-Z]\S.*$")


def chunk_by_sections(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[tuple["Chunk", str]]:
    """Chunk a vendor contract section by section, so no chunk mixes access groups (e.g. prices vs. personnel data).
    Returns [(chunk, group)] with group from config.PROCUREMENT_SECTION_GROUPS; single lines matching
    config.PROCUREMENT_RESTRICTED_LINES (e.g. the purchase-order number) are split out as restricted."""
    from .config import (PROCUREMENT_COVER_GROUP, PROCUREMENT_DEFAULT_GROUP, PROCUREMENT_RESTRICTED_LINES,
                         PROCUREMENT_SECTION_GROUPS)

    restricted = [re.compile(p, re.I) for p in PROCUREMENT_RESTRICTED_LINES]
    marks = [(m.start(), int(m.group(1))) for m in _SECTION_RE.finditer(text)]
    bounds = [(0, None)] + marks
    out: list[tuple[Chunk, str]] = []
    idx = 0
    for k, (start, num) in enumerate(bounds):
        end = bounds[k + 1][0] if k + 1 < len(bounds) else len(text)
        if end <= start:
            continue
        sec_group = PROCUREMENT_COVER_GROUP if num is None else PROCUREMENT_SECTION_GROUPS.get(num, PROCUREMENT_DEFAULT_GROUP)
        # contiguous runs of lines with the same effective group
        runs: list[list] = []
        pos = start
        for line in text[start:end].splitlines(keepends=True):
            g = PROCUREMENT_DEFAULT_GROUP if any(r.search(line) for r in restricted) else sec_group
            if runs and runs[-1][2] == g:
                runs[-1][1] = pos + len(line)
            else:
                runs.append([pos, pos + len(line), g])
            pos += len(line)
        for rs, re_, group in runs:
            if not text[rs:re_].strip():
                continue
            for ch in chunk_document(text[rs:re_], size, overlap):
                out.append((Chunk(index=idx, text=ch.text, start=rs + ch.start, end=rs + ch.end, heading=ch.heading), group))
                idx += 1
    return out
