"""Wraps the gateway for one call site and keeps a record of what it did (no text, ever).

`process_announcement` makes one model call. The trace for the admin needs its size, hash, tokens
and error kind, so this wrapper remembers the `CallRecord` of each call it forwards. It is made per
announcement, so nothing is shared between students (the process-wide gateway's sinks are global;
this is not).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.ai.llm import CallRecord, LLMError, LLMGateway, LLMRequest, LLMResult


@dataclass
class RecordingGateway:
    gateway: LLMGateway
    records: list[CallRecord] = field(default_factory=list)
    error_kinds: list[str] = field(default_factory=list)

    def generate(self, req: LLMRequest) -> LLMResult:
        try:
            result = self.gateway.generate(req)
        except LLMError as exc:
            self.error_kinds.append(exc.kind.value)
            raise
        self.records.append(result.call)
        return result

    @property
    def input_tokens(self) -> int:
        return sum(r.input_tokens for r in self.records)

    @property
    def output_tokens(self) -> int:
        return sum(r.output_tokens for r in self.records)

    @property
    def latency_ms(self) -> int:
        return sum(r.latency_ms for r in self.records)
