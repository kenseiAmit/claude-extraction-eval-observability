"""Tests for OpenTelemetry instrumentation and the executable context compactor."""
from __future__ import annotations

from typing import Any

from policy_extractor.context_compactor import (
    CORE_TOOL_FIELDS,
    CaseFacts,
    ConversationTurn,
    compact_context,
    compact_resolved_thread,
    count_schema_fields,
    preserve_active_tail,
    prune_tool_schema,
    render_case_facts_header,
)
from policy_extractor.observability import get_in_memory_exporter, reset_spans
from policy_extractor.records import PolicyExtraction
from policy_extractor.retry import extract_with_retry
from policy_extractor.reviewer import FieldAgreement, ReviewResult, independent_review
from policy_extractor.routing import route_extraction
from tests.conftest import RecordedClient, make_tool_use_message

# ---------- OpenTelemetry span tests ----------


def test_otel_spans_emitted_for_extract_review_and_route() -> None:
    reset_spans()
    exporter = get_in_memory_exporter()

    extract_client = RecordedClient(
        [
            make_tool_use_message(
                "extract_policy",
                {
                    "policy_type": "auto",
                    "premium_amount": 1200.0,
                    "deductible": 500.0,
                    "coverage_limit": 100000.0,
                    "endorsements": [],
                    "exclusions": [],
                    "confidence": {
                        "policy_type": 0.99,
                        "premium_amount": 0.98,
                        "deductible": 0.97,
                        "coverage_limit": 0.96,
                        "endorsements": 0.95,
                        "exclusions": 0.95,
                    },
                },
            )
        ]
    )
    outcome = extract_with_retry(
        client=extract_client,
        policy_id="POL-OTEL-001",
        document_text="Auto policy POL-OTEL-001 premium $1,200 deductible $500 limit $100,000.",
    )
    assert isinstance(outcome, PolicyExtraction)

    review_client = RecordedClient(
        [
            make_tool_use_message(
                "review_extraction",
                {
                    "field_reviews": [
                        {
                            "field": "policy_type",
                            "agreement": "agree",
                            "reason": None,
                            "review_confidence": 0.99,
                        }
                    ]
                },
            )
        ]
    )
    review: ReviewResult = independent_review(
        client=review_client,
        source_document="Auto policy POL-OTEL-001",
        extracted_record={"policy_type": "auto"},
    )
    assert isinstance(review.agreements["policy_type"], FieldAgreement)

    decision = route_extraction(
        extraction=outcome,
        review=review,
        integration_findings=[],
    )
    assert decision.decision == "auto_approve"

    spans = exporter.get_finished_spans()
    names = [s.name for s in spans]
    assert "policy.extract_with_retry" in names
    assert "policy.blind_review" in names
    assert "policy.route_hitl" in names

    extract_span = next(s for s in spans if s.name == "policy.extract_with_retry")
    assert extract_span.attributes is not None
    assert extract_span.attributes["policy.id"] == "POL-OTEL-001"
    assert extract_span.attributes["policy.outcome"] == "success"

    route_span = next(s for s in spans if s.name == "policy.route_hitl")
    assert route_span.attributes is not None
    assert route_span.attributes["policy.decision"] == "auto_approve"


# ---------- Context compactor tests ----------


def _build_57_field_tool_schema() -> dict[str, Any]:
    """Construct a verbose 57-field tool schema matching the case-study audit."""
    schema: dict[str, Any] = {
        "name": "lookup_policy",
        "description": "Look up a policy record by ID.",
        "type": "function",
        "input_schema": {
            "type": "object",
            "properties": {
                "policy_id": {
                    "type": "string",
                    "description": "Policy identifier",
                    "examples": ["POL-100"],
                    "x_ui_label": "Policy ID",
                    "x_pii": False,
                    "x_audit": True,
                    "x_deprecated": False,
                },
                "include_history": {
                    "type": "boolean",
                    "description": "Include prior renewals",
                    "default": False,
                    "x_ui_label": "History",
                    "x_pii": False,
                    "x_audit": False,
                    "x_deprecated": False,
                },
            },
            "required": ["policy_id"],
            "additionalProperties": False,
            "x_schema_version": "2.4.1",
            "x_owner_team": "underwriting-platform",
        },
        # 31 extra top-level metadata/telemetry/governance fields -> total 57 fields
        **{f"x_meta_{idx:02d}": f"val-{idx}" for idx in range(31)},
    }
    return schema


def test_tool_schema_pruner_reduces_57_fields_to_6_core_fields() -> None:
    verbose = _build_57_field_tool_schema()
    assert count_schema_fields(verbose) == 57

    pruned = prune_tool_schema(verbose)
    assert set(pruned.keys()) <= set(CORE_TOOL_FIELDS)
    assert set(pruned.keys()) == {"name", "description", "type", "input_schema"}
    assert set(pruned["input_schema"].keys()) == {"type", "properties", "required"}
    for prop_spec in pruned["input_schema"]["properties"].values():
        assert set(prop_spec.keys()) <= set(CORE_TOOL_FIELDS)
    assert len(CORE_TOOL_FIELDS) == 6


def test_case_facts_header_at_top_boundary() -> None:
    facts = CaseFacts(
        case_id="CASE-9042",
        customer_id="CUST-118",
        issue_status="in_progress",
        active_thread_id="payment_update",
        extra={"refund_status": "completed", "subscription_status": "cancelled"},
    )
    header = render_case_facts_header(facts)
    assert header.startswith("# Case Facts\n")
    assert "- issue_status: in_progress" in header
    assert "- active_thread_id: payment_update" in header


def test_context_compactor_achieves_case_study_reduction_and_preserves_exact_tail() -> None:
    # Mirrors docs/harness_engineering_case_study.md System 2 budget:
    # baseline 38,708 tokens -> assembled 16,736 tokens (-56.76%, >= 55% reduction).
    turns = [
        ConversationTurn(
            thread_id="resolved_refund",
            role="user",
            content="Please refund order #ORD-771 for $142.50 due to duplicate charge.",
            resolved=True,
            token_count=6167,
        ),
        ConversationTurn(
            thread_id="resolved_refund",
            role="assistant",
            content="Refund of $142.50 processed to original Visa ending in 4242.",
            resolved=True,
            token_count=6167,
        ),
        ConversationTurn(
            thread_id="resolved_subscription",
            role="user",
            content="Cancel annual Pro subscription; switching to seasonal plan.",
            resolved=True,
            token_count=5292,
        ),
        ConversationTurn(
            thread_id="resolved_subscription",
            role="assistant",
            content="Subscription cancelled with $48.20 prorated credit applied.",
            resolved=True,
            token_count=5293,
        ),
        ConversationTurn(
            thread_id="payment_update",
            role="user",
            content="My card ending in 9912 failed with error_code=CARD_DECLINED_AVS.",
            resolved=False,
            token_count=7894,
        ),
        ConversationTurn(
            thread_id="payment_update",
            role="assistant",
            content="Let's verify your billing ZIP code to retry card ending in 9912.",
            resolved=False,
            token_count=7895,
        ),
    ]
    facts = CaseFacts(
        case_id="CASE-9042",
        customer_id="CUST-118",
        issue_status="in_progress",
        active_thread_id="payment_update",
    )

    compacted = compact_context(
        turns,
        case_facts=facts,
        tool_schemas=[_build_57_field_tool_schema()],
    )

    assert compacted.budget.baseline_tokens == 38708
    assert compacted.budget.active_tail_tokens == 15789
    assert compacted.budget.assembled_tokens <= 16736
    assert compacted.budget.reduction_pct >= 55.0
    assert compacted.rendered_text.startswith("# Case Facts\n")
    assert "- issue_status: in_progress" in compacted.rendered_text

    expected_tail = (
        "user: My card ending in 9912 failed with error_code=CARD_DECLINED_AVS.\n"
        "assistant: Let's verify your billing ZIP code to retry card ending in 9912."
    )
    assert compacted.active_tail == expected_tail
    assert preserve_active_tail(turns) == expected_tail
    assert len(compacted.pruned_tools) == 1
    assert set(compacted.pruned_tools[0].keys()) == {"name", "description", "type", "input_schema"}


def test_compact_resolved_thread_respects_token_cap() -> None:
    long_turns = [
        ConversationTurn(
            thread_id="resolved_claim",
            role="user",
            content="word " * 500,
            resolved=True,
        ),
        ConversationTurn(
            thread_id="resolved_claim",
            role="assistant",
            content="ack " * 500,
            resolved=True,
        ),
    ]
    summary = compact_resolved_thread("resolved_claim", long_turns, max_summary_tokens=120)
    assert summary.compacted_tokens <= 120
    assert summary.original_tokens > summary.compacted_tokens
