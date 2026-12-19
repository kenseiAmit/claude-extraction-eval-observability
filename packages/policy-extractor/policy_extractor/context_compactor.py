"""Executable context compaction engine for long-running agent harnesses.

Implements the four deterministic context-engineering primitives documented in
``docs/harness_engineering_case_study.md``:
1. Deterministic ``57 -> 6`` tool-field schema pruner.
2. ``# Case Facts`` top-boundary structured header generator.
3. Resolved-thread summary compactor.
4. Byte-exact active-thread tail preserver at the bottom attention boundary.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

CORE_TOOL_FIELDS: tuple[str, ...] = (
    "name",
    "description",
    "input_schema",
    "type",
    "properties",
    "required",
)


def estimate_tokens(text: str) -> int:
    """Deterministic ~4-chars-per-token estimator for offline budget checks."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def count_schema_fields(schema: Mapping[str, Any]) -> int:
    """Count total key occurrences across a tool schema mapping."""
    total = 0
    for value in schema.values():
        total += 1
        if isinstance(value, Mapping):
            total += count_schema_fields(value)
    return total


def prune_tool_schema(
    schema: Mapping[str, Any],
    *,
    keep_fields: Collection[str] = CORE_TOOL_FIELDS,
) -> dict[str, Any]:
    """Deterministically prune a verbose tool schema to core fields only."""
    allowed = set(keep_fields)
    pruned: dict[str, Any] = {}
    for key, value in schema.items():
        if key not in allowed:
            continue
        if key == "input_schema" and isinstance(value, Mapping):
            pruned[key] = _prune_input_schema(value, allowed)
        else:
            pruned[key] = value
    return pruned


def _prune_input_schema(
    input_schema: Mapping[str, Any],
    allowed: set[str],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in input_schema.items():
        if key not in allowed:
            continue
        if key == "properties" and isinstance(value, Mapping):
            out[key] = {
                prop_name: (
                    {k: v for k, v in prop_spec.items() if k in allowed}
                    if isinstance(prop_spec, Mapping)
                    else prop_spec
                )
                for prop_name, prop_spec in value.items()
            }
        else:
            out[key] = value
    return out


def prune_tool_schemas(
    tools: Sequence[Mapping[str, Any]],
    *,
    keep_fields: Collection[str] = CORE_TOOL_FIELDS,
) -> list[dict[str, Any]]:
    """Prune a sequence of tool schemas to core fields."""
    return [prune_tool_schema(tool, keep_fields=keep_fields) for tool in tools]


@dataclass(frozen=True)
class CaseFacts:
    """Structured state pinned at the top boundary of the context window."""

    case_id: str
    customer_id: str
    issue_status: str
    active_thread_id: str
    extra: Mapping[str, str] = field(default_factory=dict)


def render_case_facts_header(facts: CaseFacts) -> str:
    """Render the load-bearing ``# Case Facts`` top-boundary header block."""
    lines = [
        "# Case Facts",
        f"- case_id: {facts.case_id}",
        f"- customer_id: {facts.customer_id}",
        f"- issue_status: {facts.issue_status}",
        f"- active_thread_id: {facts.active_thread_id}",
    ]
    for key in sorted(facts.extra):
        lines.append(f"- {key}: {facts.extra[key]}")
    return "\n".join(lines)


@dataclass(frozen=True)
class ConversationTurn:
    """Single turn in a multi-thread conversation transcript."""

    thread_id: str
    role: str
    content: str
    resolved: bool = False
    token_count: int | None = None

    def tokens(self, counter: Callable[[str], int] = estimate_tokens) -> int:
        if self.token_count is not None:
            return self.token_count
        return counter(f"{self.role}: {self.content}")


@dataclass(frozen=True)
class ResolvedThreadSummary:
    """Compacted summary of one resolved historical thread."""

    thread_id: str
    summary: str
    original_tokens: int
    compacted_tokens: int


def compact_resolved_thread(
    thread_id: str,
    turns: Sequence[ConversationTurn],
    *,
    max_summary_tokens: int = 400,
    token_counter: Callable[[str], int] = estimate_tokens,
) -> ResolvedThreadSummary:
    """Deterministically summarize a resolved thread within ``max_summary_tokens``."""
    original_tokens = sum(t.tokens(token_counter) for t in turns)
    if not turns:
        summary = f"### Thread `{thread_id}` (resolved)\nNo turns recorded."
        return ResolvedThreadSummary(
            thread_id=thread_id,
            summary=summary,
            original_tokens=0,
            compacted_tokens=token_counter(summary),
        )

    first_user = next((t.content for t in turns if t.role == "user"), turns[0].content)
    last_assistant = next(
        (t.content for t in reversed(turns) if t.role == "assistant"),
        turns[-1].content,
    )
    header = f"### Thread `{thread_id}` (resolved, {len(turns)} turns)"
    body = (
        f"- Opening request: {_truncate_to_chars(first_user, 240)}\n"
        f"- Final resolution: {_truncate_to_chars(last_assistant, 240)}"
    )
    candidate = f"{header}\n{body}"
    max_chars = max(80, max_summary_tokens * 4)
    if len(candidate) > max_chars:
        candidate = candidate[: max_chars - 3].rstrip() + "..."
    return ResolvedThreadSummary(
        thread_id=thread_id,
        summary=candidate,
        original_tokens=original_tokens,
        compacted_tokens=token_counter(candidate),
    )


def _truncate_to_chars(text: str, limit: int) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3].rstrip() + "..."


def preserve_active_tail(turns: Sequence[ConversationTurn]) -> str:
    """Preserve unresolved active-thread turns 100% byte-exact."""
    active = [t for t in turns if not t.resolved]
    return "\n".join(f"{t.role}: {t.content}" for t in active)


@dataclass(frozen=True)
class CompactionBudget:
    """Token accounting for baseline vs compacted context."""

    baseline_tokens: int
    assembled_tokens: int
    case_facts_tokens: int
    resolved_summary_tokens: int
    active_tail_tokens: int
    reduction_pct: float


@dataclass(frozen=True)
class CompactedContext:
    """Assembled context payload with structured header, summaries, and verbatim tail."""

    case_facts_header: str
    resolved_summaries: tuple[ResolvedThreadSummary, ...]
    active_tail: str
    pruned_tools: tuple[dict[str, Any], ...]
    rendered_text: str
    budget: CompactionBudget


def compact_context(
    turns: Sequence[ConversationTurn],
    *,
    case_facts: CaseFacts,
    tool_schemas: Sequence[Mapping[str, Any]] = (),
    max_summary_tokens_per_thread: int = 400,
    token_counter: Callable[[str], int] = estimate_tokens,
) -> CompactedContext:
    """Assemble compacted context and compute token reduction budget."""
    baseline_tokens = sum(t.tokens(token_counter) for t in turns)

    header = render_case_facts_header(case_facts)
    case_facts_tokens = token_counter(header)

    resolved_by_thread: dict[str, list[ConversationTurn]] = {}
    for turn in turns:
        if turn.resolved:
            resolved_by_thread.setdefault(turn.thread_id, []).append(turn)

    summaries = tuple(
        compact_resolved_thread(
            thread_id,
            thread_turns,
            max_summary_tokens=max_summary_tokens_per_thread,
            token_counter=token_counter,
        )
        for thread_id, thread_turns in resolved_by_thread.items()
    )
    resolved_summary_tokens = sum(s.compacted_tokens for s in summaries)

    active_turns = [t for t in turns if not t.resolved]
    active_tail = preserve_active_tail(active_turns)
    # Preserve exact token counts if provided on active turns; otherwise estimate.
    if active_turns and all(t.token_count is not None for t in active_turns):
        active_tail_tokens = sum(t.tokens(token_counter) for t in active_turns)
    else:
        active_tail_tokens = token_counter(active_tail)

    sections = [header]
    if summaries:
        sections.append("## Resolved Threads\n" + "\n\n".join(s.summary for s in summaries))
    if active_tail:
        sections.append("## Active Thread\n" + active_tail)
    rendered_text = "\n\n".join(sections)

    assembled_tokens = case_facts_tokens + resolved_summary_tokens + active_tail_tokens
    reduction_pct = (
        round(100.0 * (baseline_tokens - assembled_tokens) / baseline_tokens, 2)
        if baseline_tokens > 0
        else 0.0
    )

    pruned_tools = tuple(prune_tool_schemas(tool_schemas))
    budget = CompactionBudget(
        baseline_tokens=baseline_tokens,
        assembled_tokens=assembled_tokens,
        case_facts_tokens=case_facts_tokens,
        resolved_summary_tokens=resolved_summary_tokens,
        active_tail_tokens=active_tail_tokens,
        reduction_pct=reduction_pct,
    )
    return CompactedContext(
        case_facts_header=header,
        resolved_summaries=summaries,
        active_tail=active_tail,
        pruned_tools=pruned_tools,
        rendered_text=rendered_text,
        budget=budget,
    )
