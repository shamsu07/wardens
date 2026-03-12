"""Prompt builder functions for Claude API calls in WARDENS."""

import json


def build_strategy_mutation_prompt(
    round_history: list[dict[str, object]],
    escalation_level: int,
) -> str:
    """Build the strategy mutation prompt for Claude.

    Claude is instructed to respond ONLY in JSON — no preamble, no markdown.

    Args:
        round_history: List of recent round result dicts.
        escalation_level: The current escalation level (1, 2, or 3).

    Returns:
        A fully formatted prompt string ready to send to the Claude API.

    """
    history_json = json.dumps(round_history, indent=2)
    available_vectors = ["network_chaos", "resource_starvation", "container_kill", "cascade"]
    available_services = [
        "frontend",
        "productcatalogservice",
        "cartservice",
        "currencyservice",
        "paymentservice",
        "shippingservice",
        "emailservice",
        "checkoutservice",
        "recommendationservice",
        "adservice",
    ]

    return f"""You are the red-team strategy advisor for a chaos engineering simulation.

The blue team has been successfully detecting and remediating attacks. You must recommend
a new attack strategy that the blue team is less likely to handle quickly.

Current escalation level: {escalation_level} (valid range: 1-3)

Recent round history:
{history_json}

Available attack vectors: {json.dumps(available_vectors)}
Available target services: {json.dumps(available_services)}

Respond ONLY with the following JSON object.
No preamble, no markdown, no explanation outside the JSON:
{{
  "recommended_vector": "<one of the available attack vectors>",
  "target_service": "<one of the available target services>",
  "escalation_adjustment": <-1, 0, or 1>,
  "reasoning": "<one sentence explaining your recommendation>"
}}"""


def build_root_cause_prompt(
    anomaly_report: dict[str, object],
    recent_attacks: list[dict[str, object]],
) -> str:
    """Build the root cause analysis prompt for Claude.

    Claude is instructed to respond ONLY in JSON — no preamble, no markdown.

    Args:
        anomaly_report: The structured anomaly report from AnomalyDetectorAgent.
        recent_attacks: List of the last 3 attack records from game state.

    Returns:
        A fully formatted prompt string ready to send to the Claude API.

    """
    report_json = json.dumps(anomaly_report, indent=2)
    attacks_json = json.dumps(recent_attacks, indent=2)

    return f"""You are a site reliability engineer performing root cause analysis on a
distributed system anomaly.

Anomaly report (last 60 seconds of metrics):
{report_json}

Recent attack history (last 3 known attacks):
{attacks_json}

Based on the degraded services and attack history, identify the most likely root cause.

Respond ONLY with the following JSON object.
No preamble, no markdown, no explanation outside the JSON:
{{
  "suspected_vector":
    "<one of: network_chaos | resource_starvation | container_kill | cascade | unknown>",
  "affected_service_chain": ["<service>", "<service>"],
  "confidence": <float between 0.0 and 1.0>,
  "recommended_remediation":
    "<one of: restart_container | remove_toxics | restore_resources | unknown>",
  "remediation_target": "<service name>"
}}"""
