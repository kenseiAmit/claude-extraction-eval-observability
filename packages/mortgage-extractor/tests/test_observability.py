"""Tests for OpenTelemetry instrumentation in mortgage-extractor."""
from __future__ import annotations

from mortgage_extractor.client import RecordingClient
from mortgage_extractor.models import DocumentType
from mortgage_extractor.observability import get_in_memory_exporter, reset_spans
from mortgage_extractor.pipeline import Pipeline
from mortgage_extractor.validator import validate

LOAN_APP_TEXT = """\
UNIFORM RESIDENTIAL LOAN APPLICATION
Borrower: Jordan Chen
Co-Borrower: Priya Chen
Property Address: 4218 Magnolia Street, Sacramento, CA 95816
Property Type: Single Family
Occupancy: Primary Residence
Year Built: 1962
Gross Living Area: 1,840 sq ft
Loan Amount: $485,000
Loan Term: 360 months
Interest Rate: 6.875%
Loan Purpose: Purchase
"""


def test_otel_spans_emitted_for_classify_extract_and_validate() -> None:
    reset_spans()
    exporter = get_in_memory_exporter()

    pipeline = Pipeline(client=RecordingClient(mode="auto"))
    classification = pipeline.classify_document(LOAN_APP_TEXT)
    assert classification.document_type is DocumentType.LOAN_APPLICATION

    extraction = pipeline.extract(LOAN_APP_TEXT, DocumentType.LOAN_APPLICATION)
    report = validate(extraction)
    assert report.consistent is True

    names = [s.name for s in exporter.get_finished_spans()]
    assert "mortgage.classify" in names
    assert "mortgage.extract" in names
    assert "mortgage.validate" in names
