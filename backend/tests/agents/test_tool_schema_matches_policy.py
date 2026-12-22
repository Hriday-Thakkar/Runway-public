"""The tool schemas the model sees must ask for exactly what the policy requires.

S6 found that the announcement extractor's schema did not mark fields as required, so Gemini
left them out. The planning agent's tool schemas are written by hand; this pins them to the
policy's argument rules so the two cannot drift apart.
"""

from __future__ import annotations

import pytest

from app.agents.policy import ARG_RULES
from app.agents.types import TOOL_SPECS

SPECS = {spec.name: spec for spec in TOOL_SPECS}


def test_every_tool_has_a_rule_and_every_rule_a_tool():
    assert set(SPECS) == set(ARG_RULES)


@pytest.mark.parametrize("name", sorted(ARG_RULES))
def test_schema_required_and_properties_match_the_policy(name):
    params = SPECS[name].parameters
    rule = ARG_RULES[name]
    assert set(params.get("required", [])) == set(rule.required)
    assert set(params.get("properties", {})) == set(rule.known)
