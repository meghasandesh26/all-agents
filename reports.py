import csv
import io
import math
import re

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
import pytesseract

from .soil import Measurement

ALIASES = {
    "ph": "ph", "ec": "ec", "electrical conductivity": "ec",
    "oc": "organic_carbon", "organic carbon": "organic_carbon", "organic_carbon": "organic_carbon",
    "n": "nitrogen", "nitrogen": "nitrogen", "available nitrogen": "nitrogen",
    "p": "phosphorus", "phosphorus": "phosphorus", "available phosphorus": "phosphorus",
    "k": "potassium", "potassium": "potassium", "available potassium": "potassium",
}


def finite_value(raw) -> float:
    try:
        value = float(raw)
    except (ValueError, TypeError) as error:
        raise ValueError("Every report value must be a finite number.") from error
    if not math.isfinite(value):
        raise ValueError("Every report value must be a finite number.")
    return value


def parse_text(text: str) -> tuple[list[dict], list[str]]:
    candidates, warnings = [], []
    label_pattern = "|".join(re.escape(label) for label in sorted(ALIASES, key=len, reverse=True))
    pattern = re.compile(rf"^\s*({label_pattern})\s*[:=]?\s+(-?\d+(?:\.\d+)?)\s*(pH|dS/m|mS/cm|uS/cm|%|g/kg|mg/kg|kg/ha)?\s*$", re.IGNORECASE)
    units = {unit.lower(): unit for unit in ("pH", "dS/m", "mS/cm", "uS/cm", "%", "g/kg", "mg/kg", "kg/ha")}
    for line in text.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        label, number, unit = match.groups()
        parameter = ALIASES[label.lower()]
        unit = units.get((unit or "").lower(), "pH" if parameter == "ph" else "")
        candidates.append({"parameter": parameter, "value": finite_value(number), "unit": unit, "method": "", "original_text": line.strip()})
    if not candidates:
        warnings.append("No unambiguous measurement lines found. Enter values manually from the report.")
    return candidates, warnings


def extract_report(content: bytes, filename: str) -> dict:
    extension = filename.rsplit(".", 1)[-1].lower()
    warnings = ["Extracted values are unconfirmed. Verify every value, unit, field, date, depth and method against the original report."]
    method = "text"
    if extension == "csv":
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        if not {"parameter", "value", "unit"}.issubset(reader.fieldnames or []):
            raise ValueError("CSV needs parameter,value,unit columns; method is optional.")
        candidates = []
        for entry in reader:
            if len(candidates) >= 30:
                raise ValueError("Maximum 30 measurements per report")
            parameter = ALIASES.get((entry.get("parameter") or "").strip().lower())
            if not parameter:
                warnings.append("Skipped an unsupported CSV parameter.")
                continue
            candidates.append({"parameter": parameter, "value": finite_value(entry.get("value")),
                               "unit": (entry.get("unit") or "").strip(), "method": (entry.get("method") or "").strip()})
        method = "csv"
    else:
        if extension == "pdf":
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise ValueError("Encrypted PDFs are not supported.")
            if len(reader.pages) > 10:
                raise ValueError("Upload a report with at most 10 pages.")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
            method = "pdf_text"
            if not text.strip():
                warnings.append("Scanned PDF has no text layer. Upload a page as PNG/JPEG for OCR, or enter values manually.")
        elif extension in {"png", "jpg", "jpeg"}:
            try:
                image = Image.open(io.BytesIO(content))
                if image.width * image.height > 20_000_000:
                    raise ValueError("Image must be at most 20 megapixels.")
                text = pytesseract.image_to_string(image, timeout=30)
                method = "ocr"
            except pytesseract.TesseractNotFoundError as error:
                raise RuntimeError("Image OCR needs Tesseract installed on PATH. Use a text PDF, CSV, TXT or manual entry for now.") from error
            except (UnidentifiedImageError, Image.DecompressionBombError) as error:
                raise ValueError("The uploaded file is not a readable image.") from error
        elif extension == "txt":
            text = content.decode("utf-8-sig")
        else:
            raise ValueError("Supported formats: PDF, CSV, TXT, PNG and JPEG.")
        candidates, parse_warnings = parse_text(text[:50000])
        warnings.extend(parse_warnings)
    names = [entry["parameter"] for entry in candidates]
    for entry in candidates:
        try:
            Measurement.model_validate({key: value for key, value in entry.items() if key != "original_text"})
        except ValueError:
            warnings.append(f"Check the value and unit for {entry['parameter']} before analysis.")
    if len(names) != len(set(names)):
        warnings.append("Duplicate parameters found: resolve the correct sample/value manually; do not combine different samples.")
    return {"filename": filename, "extraction_method": method, "confirmed": False,
            "measurements": candidates, "text": text[:50000], "warnings": warnings}