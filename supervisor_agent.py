
"""Supervisor Agent for AgriAgent.

Identifies farmer intent and dynamically selects the required specialists.
"""

import re


class SupervisorAgent:

    KEYWORDS = {
        "weather": (
            "weather", "rain", "rainfall", "temperature", "humidity",
            "forecast", "ಮಳೆ", "ಹವಾಮಾನ", "बारिश", "मौसम"
        ),

        "soil": (
            "soil", "ph", "nitrogen", "phosphorus", "potassium",
            "ಮಣ್ಣು", "ಮಣ್ಣಿನ", "मिट्टी"
        ),

        "crop_health": (
            "disease", "pest", "yellow", "yellowing", "spots",
            "leaf", "leaves", "wilting", "drying", "infection",
            "ರೋಗ", "ಹಳದಿ", "ಎಲೆ", "कीट", "रोग", "पीले"
        ),

        "satellite": (
            "satellite", "ndvi", "evi", "vegetation", "vegtation", "greenness", "field condition",
            "water stress", "ಬೆಳೆ ಸ್ಥಿತಿ", "ಉಪಗ್ರಹ"
        ),

        "market": (
            "market", "price", "mandi", "income", "profit", "profitable", "profitability", "selling",
            "cost", "revenue", "yield income",
            "ಬೆಲೆ", "ಮಾರುಕಟ್ಟೆ", "ಆದಾಯ", "ಲಾಭ",
            "ಖರ್ಚು", "ವೆಚ್ಚ", "ಮಾರಾಟ", "ಇಳುವರಿ ಬೆಲೆ",
            "ಕೃಷಿ ಆದಾಯ", "ಮಾರುಕಟ್ಟೆ ಬೆಲೆ",
            "कीमत", "मंडी", "आय", "कमाई", "लाभ",
            "मुनाफा", "खर्च", "बिक्री"
        ),

        "schemes": (
            "scheme", "subsidy", "government", "loan", "electricity",
            "power supply", "pump connection",
            "ಸಬ್ಸಿಡಿ", "ಯೋಜನೆ", "ವಿದ್ಯುತ್",
            "सरकारी योजना", "सब्सिडी"
        ),

        "farming": (
            "irrigation", "fertilizer", "cultivation",
            "crop planning", "sowing", "water requirement",
            "ನೀರಾವರಿ", "ಗೊಬ್ಬರ", "ಬಿತ್ತನೆ",
            "ಸಾಗುವಳಿ", "ಸಿಂಚನೆ",
            "सिंचाई", "खाद"
        ),
    }

    def understand(self, query, input_type="text", image_analysis=None):

        text = (query or "").strip().lower()
        crop_selection = bool(
            re.search(r"\b(?:crop|crops)\b", text)
            and re.search(r"\b(?:suit\w*|best|recommend\w*|select\w*|choos\w*|grow|plant)\b", text)
            or re.search(r"\bwhat (?:should|can|could) (?:i|we) (?:grow|plant|sow)\b", text)
        )

        if not crop_selection and input_type != "image" and re.search(
            r"^(?:what (?:is|are)|what's|how (?:does|do)|explain|what can)\b", text
        ) and not re.search(r"\b(?:my|our|today|tomorrow|current|this (?:field|soil|farm|land|plot)|these)\b", text):
            return {
                "status": "success", "query": query or "", "input_type": input_type,
                "intents": ["general_information"], "selected_agents": [],
                "image_analysis_available": bool(image_analysis),
            }

        if input_type == "image":
            intents = ["crop_health"]

        else:
            intents = [
                intent
                for intent, words in self.KEYWORDS.items()
                if any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text) for word in words)
            ]

        if crop_selection:
            for intent in ("crop_selection", "soil", "weather", "farming"):
                if intent not in intents:
                    intents.append(intent)

        # Income and market questions should not be treated
        # as general farming questions merely because they mention crops.
        if "market" in intents and not crop_selection:
            intents = [
                intent for intent in intents
                if intent != "farming"
            ]

        # Irrigation and water-stress decisions need combined evidence.
        if any(term in text for term in (
            "water stress", "irrigation", "ನೀರಾವರಿ", "ಸಿಂಚನೆ", "सिंचाई"
        )):
            for intent in ("weather", "satellite", "soil", "farming"):
                if intent not in intents:
                    intents.append(intent)

        # General farming questions.
        if not intents:
            intents = ["farming"]

        selected = []

        def add(agent_name):
            if agent_name not in selected:
                selected.append(agent_name)

        if "weather" in intents:
            add("Weather Agent")

        if "soil" in intents:
            add("Soil Agent")

        if "satellite" in intents:
            add("Satellite Agent")

        if "crop_health" in intents:
            add("Crop Diagnosis Agent")
            add("Agricultural Knowledge Agent")

        if "market" in intents:
            add("Market and Income Agent")

        if "schemes" in intents:
            add("Infrastructure and Government Scheme Agent")

        if "farming" in intents:
            add("Agricultural Knowledge Agent")

        # Supporting knowledge for combined decisions.
        if "satellite" in intents and (
            "weather" in intents or "farming" in intents
        ):
            add("Agricultural Knowledge Agent")

        if "weather" in intents and "farming" in intents:
            add("Agricultural Knowledge Agent")

        return {
            "status": "success",
            "query": query or "",
            "input_type": input_type,
            "intents": intents,
            "selected_agents": selected,
            "image_analysis_available": bool(image_analysis),
        }
