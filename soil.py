from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .soilgrids import WCS_URL, fetch_soilgrids


class Location(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class Measurement(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    parameter: Literal["ph", "ec", "organic_carbon", "nitrogen", "phosphorus", "potassium"]
    value: float = Field(ge=0)
    unit: str = Field(max_length=30)
    method: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def check_measurement(self):
        allowed = {
            "ph": {"pH"}, "ec": {"dS/m", "mS/cm", "uS/cm"},
            "organic_carbon": {"%", "g/kg"},
            "nitrogen": {"kg/ha", "mg/kg", "g/kg", "%"},
            "phosphorus": {"kg/ha", "mg/kg"}, "potassium": {"kg/ha", "mg/kg"},
        }
        if self.unit not in allowed[self.parameter]:
            raise ValueError(f"Unsupported unit for {self.parameter}; confirm the original report")
        if self.parameter == "ph" and self.value > 14:
            raise ValueError("pH must be between 0 and 14")
        if self.parameter == "organic_carbon" and self.value > (100 if self.unit == "%" else 1000):
            raise ValueError("Organic carbon exceeds the physical range")
        return self


class SoilRequest(Location):
    source: Literal["report", "soilgrids"] = "report"
    demo: bool = False
    field_name: str = Field(default="", max_length=120)
    crop: str = Field(default="", max_length=80)
    region: str = Field(default="", max_length=120)
    report_name: str = Field(default="", max_length=200)
    sample_date: date | None = None
    depth_top_cm: float = Field(default=0, ge=0, le=200)
    depth_bottom_cm: float = Field(default=15, gt=0, le=200)
    confirmed: bool = False
    field_match_confirmed: bool = False
    include_regional_context: bool = False
    measurements: list[Measurement] = Field(default_factory=list, max_length=30)
    grid_depth: Literal["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm"] = "0-5cm"

    @model_validator(mode="after")
    def check_report(self):
        if self.depth_bottom_cm <= self.depth_top_cm:
            raise ValueError("Sample bottom depth must exceed top depth")
        if self.sample_date and self.sample_date > date.today():
            raise ValueError("Sample date cannot be in the future")
        names = [entry.parameter for entry in self.measurements]
        if len(names) != len(set(names)):
            raise ValueError("Resolve duplicate soil parameters before analysis")
        return self


def farmer_soil_report(result: dict) -> dict:
    regional = result["source_kind"] == "regional_estimate"
    report = {"headline": "Soil readings explained", "decision": "Use the confirmed report for a local crop-specific review before changing fertilizer or lime.",
              "findings": [], "actions": [],
              "limits": ["These readings do not by themselves establish that the soil is fertile or suitable for a particular crop.",
                         "No fertilizer or lime dose is calculated; locally validated rules, crop requirements and test methods are needed."]}
    if result["status"] == "needs_confirmation":
        report.update(headline="Soil result is not ready for a decision", decision="Check and confirm every extracted value and unit against the original report.")
        report["actions"] = ["Correct missing or misread numbers, units and test methods, then confirm the report."]
        return report
    if not result["measurements"]:
        report.update(headline="No usable soil measurements", decision="Arrange a soil test or provide an existing laboratory report; soil condition cannot be judged yet.")
        report["actions"] = ["Upload a readable laboratory report or enter its measurements manually."]
        if regional:
            report["headline"] = result.get("availability_message", "Regional estimates unavailable")
            report["limits"].insert(0, "A failed service request is not proof that this location has no soil data.")
        return report
    labels = {"ph": "Soil reaction (pH)", "ec": "Soluble salts (EC)", "organic_carbon": "Organic carbon",
              "nitrogen": "Nitrogen (N)", "phosphorus": "Phosphorus (P)", "potassium": "Potassium (K)"}
    meanings = {"nitrogen": "Nitrogen supports leaf and stem growth.", "phosphorus": "Phosphorus supports root development and energy transfer.",
                "potassium": "Potassium supports water regulation and other plant functions."}
    for row in result["measurements"]:
        parameter, value, unit = row["parameter"], row.get("normalized_value", row["value"]), row.get("normalized_unit", row["unit"])
        if parameter in ("ph", "pH in water"):
            reaction = "acidic" if value < 7 else "alkaline" if value > 7 else "neutral"
            meaning = f"The soil reaction is {reaction}: pH 7 is neutral, lower values are acidic and higher values alkaline. This affects nutrient availability. Whether it needs correction depends on the crop and laboratory method; do not add lime from pH alone."
        elif parameter == "ec":
            meaning = "EC measures dissolved salts. Excess salts can make it harder for roots to take up water. This number cannot be called safe or harmful without the extraction method and crop tolerance; ask the laboratory to interpret it for your crop."
        elif parameter == "organic_carbon":
            meaning = f"This is {value:g}% carbon by mass, about {value * 10:g} grams per kilogram of dry soil. Organic carbon is related to soil structure and nutrient cycling; it is not organic matter percentage. A low/adequate rating requires the applicable local reference."
        elif parameter in meanings:
            meaning = meanings[parameter] + " This is a laboratory-reported amount, not a fertilizer dose. Whether it is low or sufficient depends on the test method, nutrient form, crop and local reference ranges."
        elif parameter in ("Clay", "Sand", "Silt"):
            meaning = f"Estimated {parameter.lower()} content at the selected depth. Texture influences drainage and water holding, but this regional estimate cannot set an irrigation schedule."
        elif parameter == "Organic carbon":
            meaning = "Estimated carbon content, related to soil structure and nutrient cycling. This is not a measured field value or organic matter percentage."
        else:
            meaning = "Estimated total nitrogen, including forms plants cannot immediately use. It is not available nitrogen or a fertilizer requirement."
        if regional:
            meaning += f" Regional estimate only. The model's 90% prediction interval is {row.get('lower') if row.get('lower') is not None else 'unknown'} to {row.get('upper') if row.get('upper') is not None else 'unknown'} {unit}."
        report["findings"].append({"label": ("Estimated " if regional else "") + labels.get(parameter, parameter), "value": f"{value:g} {unit}", "meaning": meaning})
    report["actions"] = ["Take the confirmed report and your crop details to the local soil laboratory or KVK (agricultural extension centre) for a crop-specific recommendation.",
                         "Keep fertilizer and lime decisions on hold until the report's nutrient forms, methods and local recommendation are checked."]
    if result.get("missing_information"):
        report["actions"].insert(0, "Complete the missing information listed below before seeking field-specific advice.")
    if result.get("sample_date") and (date.today() - date.fromisoformat(result["sample_date"])).days > 365:
        report["decision"] = "Check whether this older report still represents the field; arrange a fresh sample if conditions or management have changed."
    if regional:
        report["headline"] = "Regional soil background, not a field soil test"
        report["decision"] = "Arrange a field-specific soil test before making nutrient or amendment decisions."
        report["actions"] = ["Ask a local laboratory how to collect a representative sample at the relevant depth.", "Use these mapped estimates only as background until laboratory results are available."]
        report["limits"].insert(0, "One 250 m x 250 m SoilGrids cell represents approximately 6.25 hectares / 15.4 acres. Field accuracy is not verified; no confidence rating is assigned.")
    if result["source_kind"] == "synthetic":
        report["headline"] = "Synthetic example: soil readings explained"
        report["decision"] = "Demonstration only. Obtain your own soil report before making a field decision."
    return report


def report_priority(request: SoilRequest) -> dict:
    reasons = []
    if not request.measurements:
        reasons.append("No report measurements supplied.")
    if not request.confirmed:
        reasons.append("Report values have not been confirmed.")
    if request.demo:
        reasons.append("Synthetic values are not field evidence.")
    if not request.field_name.strip() or not request.field_match_confirmed:
        reasons.append("Confirm that the report belongs to the named selected field.")
    if not request.sample_date:
        reasons.append("Report sample date is missing.")
    elif (date.today() - request.sample_date).days > 365:
        reasons.append("Report is over one year old; verify whether it still represents the field.")
    return {"report_preferred": not reasons,
            "reason": "Confirmed, recent report for the selected field takes precedence over regional estimates." if not reasons else " ".join(reasons),
            "recency_policy_days": 365,
            "policy_note": "The one-year check is a review policy, not a guarantee that a sample still represents the field. No automatic blending or filling of report gaps with mapped values."}


def interpret_report(request: SoilRequest) -> dict:
    warnings = []
    gaps = []
    if not request.confirmed:
        gaps.append("Confirm the extracted values and units against the original report.")
    if not request.measurements:
        gaps.append("Provide laboratory measurements or request regional SoilGrids context.")
    if not request.field_name:
        gaps.append("Identify the sampled field.")
    if not request.sample_date:
        gaps.append("Provide the sample date.")
    elif (date.today() - request.sample_date).days > 365:
        warnings.append("The sample is over one year old; check whether it still represents current field conditions.")
    rows = []
    for measurement in request.measurements:
        row = measurement.model_dump()
        row["interpretation"] = "Awaiting confirmation against the original report."
        if request.confirmed:
            if measurement.parameter == "ph":
                row["interpretation"] = (
                    "Acidic reaction (below pH 7)." if measurement.value < 7 else
                    "Alkaline reaction (above pH 7)." if measurement.value > 7 else "Neutral reaction (pH 7)."
                ) + " Crop suitability and amendment needs require local guidance and the test method."
            elif measurement.parameter == "ec":
                row["normalized_value"] = measurement.value / 1000 if measurement.unit == "uS/cm" else measurement.value
                row["normalized_unit"] = "dS/m"
                row["interpretation"] = "Electrical conductivity indicates soluble salts; thresholds depend on extraction method and crop."
            elif measurement.parameter == "organic_carbon":
                row["normalized_value"] = measurement.value / 10 if measurement.unit == "g/kg" else measurement.value
                row["normalized_unit"] = "%"
                row["interpretation"] = "Measured organic carbon; this is not organic matter or available nitrogen."
            else:
                row["interpretation"] = "Reported nutrient value. Confirm available versus total nutrient and elemental versus oxide basis before classification."
            if not measurement.method.strip():
                gaps.append(f"Confirm the test method for {measurement.parameter}.")
        rows.append(row)
    if not request.crop or not request.region:
        gaps.append("Provide crop and region before requesting locally applicable recommendations.")
    result = {
        "agent": "soil", "status": "needs_confirmation" if not request.confirmed else "partial" if gaps else "ok",
        "source": "Synthetic soil report" if request.demo else "Farmer-supplied laboratory report / Soil Health Card",
        "source_kind": "synthetic" if request.demo else "reported_measurement",
        "report_name": request.report_name, "location": {"latitude": request.latitude, "longitude": request.longitude},
        "field_name": request.field_name, "sample_date": str(request.sample_date) if request.sample_date else None,
        "depth_cm": [request.depth_top_cm, request.depth_bottom_cm], "measurements": rows,
        "warnings": warnings, "missing_information": gaps,
        "source_selection": report_priority(request),
        "fertilizer_dose": None,
        "recommendation": "No fertilizer or lime dose issued: an expert-reviewed crop/region rule and all required inputs are needed. Take the confirmed report to the local KVK or soil laboratory.",
        "references": [{"title": "Soil Health Card", "url": "https://soilhealth.dac.gov.in/"},
                       {"title": "ICAR (local guidance must be selected and reviewed)", "url": "https://icar.org.in/"}],
    }
    result["farmer_report"] = farmer_soil_report(result)
    return result


def parse_soilgrids(payload: dict, depth: str) -> list[dict]:
    rows = []
    labels = {"phh2o": "pH in water", "soc": "Organic carbon", "clay": "Clay", "sand": "Sand", "silt": "Silt", "nitrogen": "Total nitrogen (not plant-available N)"}
    for layer in payload.get("properties", {}).get("layers", []):
        name = layer.get("name")
        if name not in labels:
            continue
        units = layer.get("unit_measure", {})
        factor = units.get("d_factor")
        if not isinstance(factor, (float, int)) or factor <= 0:
            continue
        for entry in layer.get("depths", []):
            if entry.get("label") != depth:
                continue
            values = entry.get("values", {})
            if values.get("mean") is None:
                continue
            rows.append({"parameter": labels[name], "value": values["mean"] / factor,
                         "unit": units.get("target_units", "unknown"), "depth": depth,
                         "lower": values["Q0.05"] / factor if values.get("Q0.05") is not None else None,
                         "upper": values["Q0.95"] / factor if values.get("Q0.95") is not None else None})
    return rows


async def run_soil(request: SoilRequest) -> dict:
    report = interpret_report(request) if request.source == "report" or request.measurements else None
    if request.source == "report" and not request.include_regional_context:
        return report
    result = {"agent": "soil", "source": "ISRIC SoilGrids / WCS", "source_kind": "regional_estimate",
              "source_url": WCS_URL, "location": {"latitude": request.latitude, "longitude": request.longitude},
              "depth": request.grid_depth, "measurements": [], "fertilizer_dose": None,
              "resolution_m": 250, "cell_area_hectares": 6.25, "cell_area_acres": 15.4,
              "field_accuracy": "not_verified", "confidence_rating": None,
              "warnings": ["250 m x 250 m mapped cell: approximately 6.25 hectares / 15.4 acres, not a laboratory measurement of this field.",
                           "Total nitrogen is not plant-available nitrogen. SoilGrids does not supply available NPK or justify a fertilizer dose."],
              "missing_information": ["Obtain a field-specific laboratory report for nutrient advice."],
              "recommendation": "Arrange a soil test at the relevant sampling depth before field-specific recommendations."}
    result.update(await fetch_soilgrids(request.latitude, request.longitude, request.grid_depth))
    messages = {"complete": "All requested regional properties and prediction bounds are available.",
                "incomplete_properties": "Some regional properties or prediction bounds are missing; available values are shown without filling gaps.",
                "service_error": "SoilGrids requests failed or timed out. Coverage at this location has not been established; try again later.",
                "invalid_response": "SoilGrids returned unusable raster data; this does not prove that the location lacks coverage.",
                "no_coverage": "The returned rasters have no mapped value at this point and depth. The cause is not determined."}
    result["availability_message"] = messages[result["availability"]]
    result["status"] = "partial" if result["measurements"] else "unavailable"
    if result["availability"] != "complete":
        result["warnings"].append(result["availability_message"])
    result["farmer_report"] = farmer_soil_report(result)
    priority = report_priority(request)
    if report and (request.source == "report" or priority["report_preferred"]):
        report["regional_context"] = result
        return report
    result["source_selection"] = priority
    if report:
        result["report_context"] = report
    return result