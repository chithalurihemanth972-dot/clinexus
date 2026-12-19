"""Clinical facts extracted from one document, each tied to a verified quote.

An LLM proposes facts; nothing here is trusted until ``QuoteVerification`` shows
the quote really occurs on the stated page of the OCR / text-layer output.
Facts whose quote cannot be found are kept separately as rejected, never used.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class FactType(str, Enum):
    CONDITION = "condition"
    MEDICATION = "medication"
    ALLERGY = "allergy"
    LAB_RESULT = "lab_result"
    VITAL = "vital"
    PROCEDURE = "procedure"
    IMAGING_STUDY = "imaging_study"
    IMAGING_FINDING = "imaging_finding"
    IMAGING_IMPRESSION = "imaging_impression"
    IMAGING_COMPARISON = "imaging_comparison"  # "Comparison: previous MRI dated ..." / "No prior available"
    FAMILY_HISTORY = "family_history"
    ADMISSION = "admission"
    OTHER = "other"


class Polarity(str, Enum):
    POSITIVE = "positive"
    NEGATIVE = "negative"  # "No history of asthma", "NKDA", "No consolidation"
    UNKNOWN = "unknown"


class Certainty(str, Enum):
    DOCUMENTED = "documented"
    SUSPECTED = "suspected"  # "likely", "possible", "?"
    RULED_OUT_REQUEST = "ruled_out_request"  # "rule out X": an indication, never a diagnosis
    UNCLEAR = "unclear"  # unreadable or ambiguous entry


class DatePrecision(str, Enum):
    DAY = "day"
    MONTH = "month"
    YEAR = "year"
    RELATIVE = "relative"  # "for 5 years"
    UNKNOWN = "unknown"


class QuoteStatus(str, Enum):
    EXACT = "exact"  # normalised quote is a substring of the page text
    FUZZY = "fuzzy"  # near match (OCR noise); score >= threshold
    REJECTED = "rejected"  # not found: the fact is not used


class QuoteVerification(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: QuoteStatus
    score: float = Field(ge=0, le=1)
    page: int | None = None  # page where it was found (may differ from the LLM's claim)
    matched_text: str | None = None  # the page text that matched (normalised)


class ExtractedFact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    fact_type: FactType
    text: str  # as written in the document
    normalized: str | None = None  # standard clinical name, proposed by the LLM
    subject: str = "patient"  # "patient" or "family:<relation>"
    polarity: Polarity = Polarity.POSITIVE
    certainty: Certainty = Certainty.DOCUMENTED
    status: str | None = None  # medication: prescribed / current / discontinued; condition: active / resolved
    value: str | None = None
    unit: str | None = None
    flag: str | None = None  # H / L for labs
    dose: str | None = None
    frequency: str | None = None
    body_site: str | None = None
    modality: str | None = None
    event_date: str | None = None  # ISO 8601 prefix: YYYY, YYYY-MM or YYYY-MM-DD
    date_precision: DatePrecision = DatePrecision.UNKNOWN
    quote: str
    page: int = Field(ge=1)
    verification: QuoteVerification


class DocumentHeader(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_type: str | None = None
    document_date: str | None = None  # ISO prefix, or None when the document has no date
    document_date_text: str | None = None  # as printed
    patient_name: str | None = None
    date_of_birth: str | None = None
    hospital: str | None = None
    hospital_number: str | None = None


class RejectedFact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: str  # "quote_not_found" | "schema"
    raw: dict


class DocumentFacts(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str
    model: str
    header: DocumentHeader
    facts: tuple[ExtractedFact, ...]
    rejected: tuple[RejectedFact, ...] = ()
    injection_suspected: bool = False  # the document contained instructions aimed at the AI
    unreadable_notes: tuple[str, ...] = ()
    input_tokens: int | None = None
    output_tokens: int | None = None
    duration_ms: int = 0
