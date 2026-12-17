"""Execute selected specialists, then consolidate their responses for the UI."""

import asyncio
import logging
from threading import Lock

from pydantic import ValidationError

from agents.agent_interface import build_agent_request, create_agent_response
from agents.supervisor_agent import SupervisorAgent
from integration.decision import DecisionAgent
from integration.evidence.satellite import SatelliteRequest, run_satellite
from integration.evidence.soil import SoilRequest, run_soil


LOGGER = logging.getLogger(__name__)
EXECUTION_LOCK = Lock()


class DynamicOrchestrator:
    AVAILABLE_AGENTS = {
        "Satellite Agent": "satellite",
        "Soil Agent": "soil",
        "Crop Diagnosis Agent": "image_analysis",
    }

    def __init__(self, decision_agent=None):
        self.decision_agent = decision_agent or DecisionAgent()

    async def _execute_agent(self, name, payload, options):
        implementation = self.AVAILABLE_AGENTS[name]
        if implementation == "image_analysis":
            return create_agent_response(
                payload["request_id"], name, "success",
                result=payload["attachments"]["image_analysis"],
                data_sources=["User-provided crop image", "Preliminary CropImageAnalyzer assessment"],
                warnings=["This is a preliminary AI image assessment, not a confirmed diagnosis."],
                language=payload.get("user_input", {}).get("response_language", "English"),
            )
        farmer = payload.get("farmer") or {}
        coordinates = {"latitude": farmer.get("farm_latitude"),
                       "longitude": farmer.get("farm_longitude")}
        try:
            if implementation == "satellite":
                request = SatelliteRequest.model_validate({**options, **coordinates})
                evidence = await run_satellite(request)
            else:
                request = SoilRequest.model_validate({
                    "crop": farmer.get("main_crop") or "",
                    "region": farmer.get("district") or farmer.get("state") or "",
                    **options, **coordinates,
                })
                evidence = await run_soil(request)
            status = {"ok": "success", "partial": "partial",
                      "needs_confirmation": "partial", "unavailable": "error"}.get(evidence.get("status"), "error")
            return create_agent_response(
                payload["request_id"], name, status, result=evidence,
                data_sources=[evidence.get("source", name)],
                warnings=evidence.get("warnings", []), language="English",
            )
        except ValidationError as error:
            fields = ", ".join(".".join(str(part) for part in item["loc"]) for item in error.errors())
            message = f"Check the required inputs: {fields}."
        except Exception:
            LOGGER.exception("Specialist execution failed: %s", name)
            message = "The specialist could not complete this request. No measurements were invented."
        return create_agent_response(payload["request_id"], name, "error", warnings=[message], error_message=message)

    async def coordinate_async(self, supervisor_result=None, request_payload=None, image_analysis=None, *,
                               satellite_options=None, soil_options=None, include_satellite=False,
                               include_soil=False, use_model=False):
        payload = dict(request_payload or build_agent_request(
            query=(supervisor_result or {}).get("query", ""),
            input_type=(supervisor_result or {}).get("input_type", "text"),
        ))
        payload.setdefault("request_id", "legacy-request")
        attachments = dict(payload.get("attachments") or {})
        if image_analysis is not None:
            attachments["image_analysis"] = image_analysis
        payload["attachments"] = attachments
        user_input = payload.get("user_input") or {}
        supervisor = supervisor_result if supervisor_result is not None else SupervisorAgent().understand(
            user_input.get("query", ""), input_type=user_input.get("input_type", "text"),
            image_analysis=attachments.get("image_analysis"),
        )
        selected = list(dict.fromkeys(supervisor.get("selected_agents", [])))
        for enabled, name in ((include_satellite, "Satellite Agent"), (include_soil, "Soil Agent")):
            if enabled and name not in selected:
                selected.append(name)
        supervisor = {**supervisor, "selected_agents": selected}
        payload["selected_agents"] = selected
        options = {"Satellite Agent": satellite_options or {},
               "Soil Agent": soil_options if soil_options is not None else {"source": "soilgrids"}}
        work = []
        pending = []
        for name in selected:
            implementation = self.AVAILABLE_AGENTS.get(name)
            if implementation is None or (implementation == "image_analysis" and not attachments.get("image_analysis")):
                pending.append({"agent": name, "status": "not_connected", "request_id": payload["request_id"]})
            else:
                work.append(self._execute_agent(name, payload, options.get(name, {})))
        responses = list(await asyncio.gather(*work))
        decision = await self.decision_agent.consolidate(payload, responses, pending, use_model)
        return {
            "request_id": payload["request_id"],
            "status": decision["status"],
            "supervisor": supervisor,
            "selected_agents": selected,
            "agent_responses": responses,
            "completed_agents": [{
                "agent": response["agent_name"], "status": "completed",
                "result": response["result"], "response": response,
                "component": "CropImageAnalyzer" if response["agent_name"] == "Crop Diagnosis Agent" else response["agent_name"],
            } for response in responses if response["status"] != "error"],
            "agents_to_integrate": pending,
            "decision": decision,
            "message": decision["result"]["summary"],
        }

    def coordinate(self, supervisor_result=None, request_payload=None, image_analysis=None, **options):
        with EXECUTION_LOCK:
            return asyncio.run(self.coordinate_async(supervisor_result, request_payload, image_analysis, **options))
