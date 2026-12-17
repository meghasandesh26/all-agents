
"""Dynamic Orchestrator for AgriAgent.

Executes available implementations and reports agents
that still need integration.
"""


class DynamicOrchestrator:

    AVAILABLE_AGENTS = {
        "Crop Diagnosis Agent": "image_analysis",
    }

    def coordinate(self, supervisor_result, image_analysis=None):

        selected = supervisor_result.get("selected_agents", [])

        execution = []
        pending = []

        for agent_name in selected:

            implementation = self.AVAILABLE_AGENTS.get(agent_name)

            if implementation == "image_analysis" and image_analysis:

                execution.append({
                    "agent": agent_name,
                    "status": "completed",
                    "result": image_analysis,
                    "component": "CropImageAnalyzer",
                })

            else:
                pending.append({
                    "agent": agent_name,
                    "status": "not_connected",
                })

        return {
            "status": "success",
            "selected_agents": selected,
            "completed_agents": execution,
            "agents_to_integrate": pending,
            "message": (
                "Routing completed. Some selected agents still need "
                "their implementation connected."
                if pending else
                "All selected agents returned an available result."
            ),
        }
"""Dynamic Orchestrator for AgriAgent.

Executes available implementations, passes a common request payload, and
reports agents that still need integration. The current image-analysis
component is a preliminary component, not a complete Crop Diagnosis Agent.
"""

from agents.agent_interface import create_agent_response

class DynamicOrchestrator:
    AVAILABLE_AGENTS = {
        "Crop Diagnosis Agent": "image_analysis",
    }

    def coordinate(self, supervisor_result, request_payload=None, image_analysis=None):
        """Coordinate selected agents using a shared request/response structure.

        The optional image_analysis argument and default request_payload keep
        compatibility with the earlier UI calls while the UI is being updated.
        """
        request_payload = request_payload or {}
        selected = supervisor_result.get("selected_agents", [])
        request_id = request_payload.get("request_id", "legacy-request")
        user_input = request_payload.get("user_input", {})
        attachments = request_payload.get("attachments", {})

        # Prefer image assessment already stored in the common payload.
        available_image_analysis = (
            image_analysis
            or attachments.get("image_analysis")
        )

        execution = []
        pending = []

        for agent_name in selected:
            implementation = self.AVAILABLE_AGENTS.get(agent_name)

            if implementation == "image_analysis" and available_image_analysis:
                agent_response = create_agent_response(
                    request_id=request_id,
                    agent_name=agent_name,
                    status="success",
                    result=available_image_analysis,
                    data_sources=["User-provided crop image", "Preliminary CropImageAnalyzer assessment"],
                    confidence=None,
                    warnings=[
                        "This is a preliminary AI image assessment, not a confirmed diagnosis."
                    ],
                    language=user_input.get("response_language", "English"),
                )
                execution.append({
                    "agent": agent_name,
                    "status": "completed",
                    "result": agent_response["result"],
                    "component": "CropImageAnalyzer",
                    "response": agent_response,
                })
            else:
                pending.append({
                    "agent": agent_name,
                    "status": "not_connected",
                    "request_id": request_id,
                })

        return {
            "status": "success",
            "request_id": request_id,
            "selected_agents": selected,
            "completed_agents": execution,
            "agents_to_integrate": pending,
            "message": (
                "Routing completed. Some selected agents still need "
                "their implementation connected."
                if pending else
                "All selected agents returned an available result."
            ),
        }
