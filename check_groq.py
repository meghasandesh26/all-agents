"""Check model access and the real decision contract without sending farm data."""

import asyncio
import json
import os
import re
from pathlib import Path

import httpx
from dotenv import dotenv_values, load_dotenv

from integration.decision import DecisionAgent


async def diagnose(transport=None):
    model = os.getenv("AGRIAGENT_DECISION_MODEL", "").strip() or "llama-3.3-70b-versatile"
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    safe_model = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,159}", model)) and not model.startswith(("gsk_", "sk-", "sk_")) and model != api_key
    report = {
        "effective_model": model if safe_model else "[invalid setting omitted]",
        "key_present": bool(api_key),
        "proxy_environment_present": any(os.getenv(name) for name in (
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy",
        )),
        "models_http_status": None,
        "models_list_valid": False,
        "configured_model_listed": None,
        "decision_mode": None,
        "decision_error": None,
    }
    if not safe_model:
        report["next_step"] = "Correct AGRIAGENT_DECISION_MODEL; it must contain a model ID, not a URL, Markdown or credential."
        return report
    if not api_key:
        report["next_step"] = "Configure GROQ_API_KEY privately in the environment used to launch the app."
        return report
    try:
        async with httpx.AsyncClient(timeout=20, transport=transport) as client:
            response = await client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
        report["models_http_status"] = response.status_code
        if response.is_success:
            try:
                body = response.json()
            except ValueError:
                body = None
            models = body.get("data") if isinstance(body, dict) else None
            if isinstance(models, list) and all(isinstance(item, dict) and isinstance(item.get("id"), str) for item in models):
                report["models_list_valid"] = True
                report["configured_model_listed"] = any(item["id"] == model for item in models)
    except httpx.TimeoutException:
        report["models_transport_error"] = "timeout"
    except httpx.HTTPError:
        report["models_transport_error"] = "connection_error"

    decision = await DecisionAgent(transport).consolidate(
        {"request_id": "connection-check", "farmer": {}, "user_input": {
            "query": "In one sentence, explain what crop rotation means.", "response_language": "English",
        }}, [], [], use_model=True,
    )
    report["decision_mode"] = decision["mode"]
    report["decision_error"] = decision.get("model_error")
    if decision["mode"] == "model_synthesis":
        report["next_step"] = "The decision API and response contract work in this process. Fully restart Streamlit with this environment."
    elif (report["decision_error"] or {}).get("http_status") == 200:
        report["next_step"] = "Groq accepted the request, but the final reply failed validation. Check decision_error for truncation, empty content, JSON/schema problems or unsupported evidence. Update the decision module and restart; changing the key or model access settings is not indicated by this result."
    elif report["models_http_status"] in {401, 403}:
        report["next_step"] = "Verify the replacement key and account permissions in the launching environment."
    elif report["models_http_status"] == 404:
        report["next_step"] = "Both the model-list route and completion request need investigation. Check deployment endpoint/network routing with the administrator; changing model names alone is not a diagnosis."
    elif report["configured_model_listed"] is False:
        report["next_step"] = "The configured model is not in this account's returned model list. Check account access and select an available chat model."
    elif report["configured_model_listed"] is True:
        report["next_step"] = "The model is listed, but the decision request failed. Use decision_error to check completion access, request compatibility or provider availability."
    else:
        report["next_step"] = "Model access remains unconfirmed. Check the reported HTTP status and decision_error with the provider or network administrator."
    return report


def main():
    environment_model = os.getenv("AGRIAGENT_DECISION_MODEL")
    config_path = Path(__file__).resolve().parents[1] / ".env"
    local_settings = dotenv_values(config_path)
    load_dotenv(config_path)
    report = asyncio.run(diagnose())
    report["model_setting_source"] = "process_environment" if environment_model is not None else "local_file" if "AGRIAGENT_DECISION_MODEL" in local_settings else "default"
    report["environment_overrides_different_local_model"] = (
        environment_model is not None and "AGRIAGENT_DECISION_MODEL" in local_settings
        and environment_model.strip() != (local_settings["AGRIAGENT_DECISION_MODEL"] or "").strip()
    )
    print(json.dumps(report, indent=2))
    return 0 if report["decision_mode"] == "model_synthesis" else 1


if __name__ == "__main__":
    raise SystemExit(main())