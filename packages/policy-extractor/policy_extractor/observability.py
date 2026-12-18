"""OpenTelemetry instrumentation helpers for policy-extractor.

Uses an in-memory span exporter by default so offline tests and local runs
capture structured spans with zero network calls. When
``OTEL_EXPORTER_OTLP_ENDPOINT`` is set and ``opentelemetry-exporter-otlp`` is
installed, an OTLP span processor is also attached.
"""
from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Span, Status, StatusCode, Tracer
from opentelemetry.util.types import AttributeValue

_SERVICE_NAME = "policy-extractor"

_memory_exporter: InMemorySpanExporter | None = None
_tracer_provider: TracerProvider | None = None


def _maybe_attach_otlp_processor(provider: TracerProvider) -> None:
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    except ImportError:
        return
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))


def get_tracer_provider() -> TracerProvider:
    """Return the singleton TracerProvider, initializing it on first call."""
    global _memory_exporter, _tracer_provider
    if _tracer_provider is None:
        _memory_exporter = InMemorySpanExporter()
        resource = Resource.create({"service.name": _SERVICE_NAME})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(SimpleSpanProcessor(_memory_exporter))
        _maybe_attach_otlp_processor(provider)
        _tracer_provider = provider
    return _tracer_provider


def get_in_memory_exporter() -> InMemorySpanExporter:
    """Return the InMemorySpanExporter bound to the active TracerProvider."""
    get_tracer_provider()
    assert _memory_exporter is not None
    return _memory_exporter


def reset_spans() -> None:
    """Clear all recorded spans in the in-memory exporter."""
    get_in_memory_exporter().clear()


def get_tracer(instrumentation_name: str = _SERVICE_NAME) -> Tracer:
    """Return a Tracer from the configured TracerProvider."""
    return get_tracer_provider().get_tracer(instrumentation_name)


@contextmanager
def traced_span(
    name: str,
    *,
    attributes: Mapping[str, AttributeValue] | None = None,
    instrumentation_name: str = _SERVICE_NAME,
) -> Iterator[Span]:
    """Context manager that emits a structured OpenTelemetry span."""
    tracer = get_tracer(instrumentation_name)
    with tracer.start_as_current_span(name, attributes=attributes) as span:
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            raise
