"""Check that a quote proposed by the LLM really occurs in the extracted page text.

OCR of old scans adds small noise ("Penicillin'V", a dropped word), so an exact
match alone would reject true facts. A quote is accepted when its normalised
form is a substring of the page text (EXACT), or when the best same-length
window of the page text is at least ``threshold`` similar (FUZZY). Anything
else is REJECTED and the fact is not used. Uses only the standard library.

Safety guards on FUZZY matches (an exact match needs none):
- numbers must be identical, so a misread "6.0" vs "8.0" is rejected rather than trusted;
- negation words must be identical, so "No penicillin allergy" never verifies "Penicillin allergy".
"""

from __future__ import annotations

import html
import re
from difflib import SequenceMatcher

from app.domain.clinical import QuoteStatus, QuoteVerification

DEFAULT_THRESHOLD = 0.88
MIN_QUOTE_CHARS = 4
MIN_WORD_QUOTE_CHARS = 3  # an abbreviation such as HTN or DM is accepted only as a whole word, exactly

_TAG = re.compile(r"</?[a-zA-Z][^>]*>")  # OCR can return tables as HTML; cells become words
_MARKUP = re.compile(r"[|*#`_]+")
_RULE = re.compile(r"^\s*[-:| ]{3,}\s*$", re.M)  # Markdown table separator rows
_BULLET = re.compile(r"(^|\s)[-•]\s+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_NEGATION = re.compile(r"\b(no|not|nil|none|negative|denies|denied|without|absent|non|nkda)\b")


def _guards_hold(quote: str, window: str) -> bool:
    return (sorted(_NUMBER.findall(quote)) == sorted(_NUMBER.findall(window))
            and sorted(_NEGATION.findall(quote)) == sorted(_NEGATION.findall(window)))


def normalize(text: str) -> str:
    text = html.unescape(_TAG.sub(" ", text))
    text = _RULE.sub(" ", text)
    text = _MARKUP.sub(" ", text.lower())
    text = _BULLET.sub(" ", text)
    text = text.replace("’", "'").replace("‘", "'")
    return " ".join(text.split())


def _best_window(quote: str, page: str) -> tuple[float, str]:
    n, m = len(quote), len(page)
    if m <= n:
        return SequenceMatcher(None, quote, page, autojunk=False).ratio(), page
    step = max(1, n // 8)
    best, best_at = 0.0, 0
    for start in range(0, m - n + 1, step):
        r = SequenceMatcher(None, quote, page[start:start + n], autojunk=False).ratio()
        if r > best:
            best, best_at = r, start
    # refine around the best coarse window, also trying slightly shorter/longer windows
    lo, hi = max(0, best_at - step), min(m - 1, best_at + step + n // 4)  # a shorter OCR line may start later
    best_text = page[best_at:best_at + n]
    lengths = range(max(1, int(n * 0.8)), int(n * 1.15) + 1, max(1, n // 25))  # OCR drops or adds characters
    for start in range(lo, hi + 1):
        for length in lengths:
            if length <= 0 or start + length > m:
                continue
            window = page[start:start + length]
            r = SequenceMatcher(None, quote, window, autojunk=False).ratio()
            if r > best:
                best, best_text = r, window
    return best, best_text


def verify_quote(quote: str, pages: dict[int, str], claimed_page: int | None,
                 threshold: float = DEFAULT_THRESHOLD) -> QuoteVerification:
    """pages: page number -> raw page text. The claimed page is tried first, then the others."""
    q = normalize(quote)
    if len(q) < MIN_WORD_QUOTE_CHARS:
        return QuoteVerification(status=QuoteStatus.REJECTED, score=0.0)
    order = sorted(pages, key=lambda p: (p != claimed_page, p))
    normed = {p: normalize(pages[p]) for p in order}
    if len(q) < MIN_QUOTE_CHARS:
        for p in order:
            if re.search(rf"(?<![a-z0-9]){re.escape(q)}(?![a-z0-9])", normed[p]):
                return QuoteVerification(status=QuoteStatus.EXACT, score=1.0, page=p, matched_text=q)
        return QuoteVerification(status=QuoteStatus.REJECTED, score=0.0)
    for p in order:
        if q in normed[p]:
            return QuoteVerification(status=QuoteStatus.EXACT, score=1.0, page=p, matched_text=q)
    best = QuoteVerification(status=QuoteStatus.REJECTED, score=0.0)
    for p in order:
        score, text = _best_window(q, normed[p])
        if score >= threshold and not _guards_hold(q, text):
            score = min(score, threshold - 0.0001)  # near match that changes a number or a negation
        if score > best.score:
            status = QuoteStatus.FUZZY if score >= threshold else QuoteStatus.REJECTED
            best = QuoteVerification(status=status, score=round(score, 4), page=p if status is QuoteStatus.FUZZY else None,
                                     matched_text=text if status is QuoteStatus.FUZZY else None)
    return best
