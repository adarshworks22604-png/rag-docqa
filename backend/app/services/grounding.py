"""Server-side checks: never trust the model's own is_grounded flag."""
import re
import unicodedata

from ..schemas import Citation, GroundedAnswer

REFUSAL = "Insufficient information in provided documents"
_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def refusal() -> GroundedAnswer:
    return GroundedAnswer(answer=REFUSAL, citations=[], is_grounded=False)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    return re.sub(r"\s+", " ", text).strip().casefold()


def verify(result: GroundedAnswer, hits: list) -> GroundedAnswer:
    """Strict: one unverifiable quote rejects the whole answer."""
    if not result.is_grounded or not result.citations or REFUSAL in result.answer:
        return refusal()
    checked = []
    for c in result.citations:
        quote = _norm(c.quote)
        matches = [h for h in hits if h.filename == c.doc and quote in _norm(h.content)]
        if len(quote) < 8 or not matches:
            return refusal()
        in_range = any(h.page_start <= c.page <= h.page_end for h in matches)
        page = c.page if in_range else matches[0].page_start
        checked.append(Citation(doc=c.doc, page=page, quote=c.quote))
    return GroundedAnswer(answer=result.answer, citations=checked, is_grounded=True)
