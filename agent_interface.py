"""Shared request and response structures for AgriAgent agents.

All specialised agents should receive the same request dictionary and return
the same response dictionary. Keep agent-specific values inside the relevant
sections rather than creating a different top-level format for each agent.

New specialists should put compact, JSON-serializable findings intended for
decision synthesis in result["decision_context"]. Include source dates, units,
regional applicability and limitations; use data_sources for provenance.
Exclude credentials and personal identifiers from this model-facing context.
Execution still requires a supervisor route and an orchestrator implementation.
"""

from datetime import datetime, timezone
from uuid import uuid4



FARMER_FIELDS = (
    "id",
    "farmer_code",
    "full_name",
    "email",
    "phone",
    "preferred_language",
    "state",
    "district",
    "taluk",
    "village",
    "farm_latitude",
    "farm_longitude",
    "land_area",
    "land_area_unit",
    "main_crop",
    "soil_type",
    "irrigation_method",
)

VALID_RESPONSE_STATUSES = {"success", "partial", "error", "not_applicable"}


def build_agent_request(
    farmer_profile=None,
    query="",
    input_type="text",
    detected_language="unknown",
    response_language=None,
    attachments=None,
    selected_agents=None,
    request_id=None,
):
    """Build the common input payload that the UI sends to the orchestrator."""
    profile = farmer_profile or {}
    farmer = {field: profile.get(field) for field in FARMER_FIELDS}

    language = response_language or profile.get("preferred_language") or "English"

    return {
        "request_id": request_id or str(uuid4()),
        "farmer": farmer,
        "user_input": {
            "query": query or "",
            "input_type": input_type or "text",
            "detected_language": detected_language or "unknown",
            "response_language": language,
            "submitted_at": datetime.now(timezone.utc).isoformat(),
        },
        "attachments": attachments or {
            "files": [],
            "extracted_text": "",
            "image_analysis": None,
        },
        "selected_agents": selected_agents or [],
    }


def create_agent_response(
    request_id,
    agent_name,
    status,
    result=None,
    data_sources=None,
    confidence=None,
    warnings=None,
    language=None,
    error_message=None,
):
    """Create a consistent response dictionary from any specialised agent."""
    if status not in VALID_RESPONSE_STATUSES:
        raise ValueError(
            f"Invalid agent response status: {status}. "
            f"Expected one of {sorted(VALID_RESPONSE_STATUSES)}."
        )

    return {
        "request_id": request_id,
        "agent_name": agent_name,
        "status": status,
        "result": result,
        "data_sources": data_sources or [],
        "confidence": confidence,
        "warnings": warnings or [],
        "language": language or "English",
        "error_message": error_message,
    }
