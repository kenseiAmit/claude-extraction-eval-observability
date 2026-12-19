"""Tests for OpenTelemetry instrumentation in supply-chain-risk."""
from __future__ import annotations

from pathlib import Path

from supply_chain_risk.coordinator import investigate
from supply_chain_risk.observability import get_in_memory_exporter, reset_spans
from supply_chain_risk.readers import NewsExtractor


def test_otel_spans_emitted_for_reader_and_investigate(
    data_dir: Path,
    news_extractor: NewsExtractor,
) -> None:
    reset_spans()
    exporter = get_in_memory_exporter()

    result = investigate(
        "Meridian Components",
        data_dir,
        news_extractor,
    )
    assert result.briefing is not None

    spans = exporter.get_finished_spans()
    names = [s.name for s in spans]
    assert "supply_chain.investigate" in names
    assert "supply_chain.reader" in names
    assert names.count("supply_chain.reader") >= 3
