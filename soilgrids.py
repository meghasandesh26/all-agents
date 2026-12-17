import asyncio
from datetime import datetime, timezone

import httpx
import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.warp import transform

WCS_URL = "https://maps.isric.org/mapserv"
NATIVE_CRS = "+proj=igh +datum=WGS84 +units=m +no_defs"
WCS_CRS = "http://www.opengis.net/def/crs/EPSG/0/152160"
UNITS_SOURCE = "https://docs.isric.org/globaldata/soilgrids/SoilGrids_faqs_01.html"
PROPERTIES = {
    "phh2o": ("pH in water", 10, "pH"),
    "soc": ("Organic carbon", 10, "g/kg"),
    "clay": ("Clay", 10, "%"),
    "sand": ("Sand", 10, "%"),
    "silt": ("Silt", 10, "%"),
    "nitrogen": ("Total nitrogen (not plant-available N)", 100, "g/kg"),
}
MAX_CONCURRENT_REQUESTS = 3


def sample_raster(content: bytes, latitude: float, longitude: float) -> float | None:
    if content[:4] not in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        raise ValueError("Expected a GeoTIFF coverage")
    with MemoryFile(content) as memory:
        with memory.open() as dataset:
            if not dataset.crs or dataset.count != 1 or dataset.width * dataset.height > 4096:
                raise ValueError("Unexpected raster dimensions or coordinate system")
            east, north = transform("EPSG:4326", dataset.crs, [longitude], [latitude])
            row, column = dataset.index(east[0], north[0])
            if not (0 <= row < dataset.height and 0 <= column < dataset.width):
                raise ValueError("Coverage does not contain the requested point")
            value = dataset.read(1, masked=True)[row, column]
            if np.ma.is_masked(value):
                return None
            if not np.isfinite(value) or value < 0:
                raise ValueError("Invalid soil property value")
            return float(value)


async def fetch_coverage(client, property_name, depth, statistic, latitude, longitude, *, request_slots=None):
    east, north = transform("EPSG:4326", NATIVE_CRS, [longitude], [latitude])
    coverage_id = f"{property_name}_{depth}_{statistic}"
    params = [("map", f"/map/{property_name}.map"), ("SERVICE", "WCS"), ("VERSION", "2.0.1"),
              ("REQUEST", "GetCoverage"), ("COVERAGEID", coverage_id), ("FORMAT", "GEOTIFF_INT16"),
              ("SUBSETTINGCRS", WCS_CRS), ("OUTPUTCRS", WCS_CRS),
              ("SUBSET", f"X({east[0] - 250},{east[0] + 250})"),
              ("SUBSET", f"Y({north[0] - 250},{north[0] + 250})")]
    evidence = {"coverage_id": coverage_id, "source_url": str(httpx.URL(WCS_URL, params=params)),
                "status": "service_error", "value": None}
    if request_slots is None:
        request_slots = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
    try:
        async with request_slots:
            async with client.stream("GET", WCS_URL, params=params) as response:
                response.raise_for_status()
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > 2 * 1024 * 1024:
                        raise ValueError("Coverage exceeds the response size limit")
            value = sample_raster(bytes(content), latitude, longitude)
        evidence.update(status="no_data" if value is None else "ok", value=value)
    except httpx.TimeoutException:
        evidence["reason"] = "request_timeout"
    except httpx.HTTPStatusError as error:
        evidence["reason"] = f"http_{error.response.status_code}"
    except httpx.HTTPError:
        evidence["reason"] = "connection_error"
    except (ValueError, rasterio.errors.RasterioError):
        evidence.update(status="invalid_response", reason="unusable_raster_response")
    return evidence


async def fetch_soilgrids(latitude: float, longitude: float, depth: str) -> dict:
    keys = [(name, statistic) for name in PROPERTIES for statistic in ("mean", "Q0.05", "Q0.95")]
    request_slots = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        tasks = [asyncio.create_task(fetch_coverage(
            client, name, depth, statistic, latitude, longitude, request_slots=request_slots,
        ))
                 for name, statistic in keys]
        try:
            await asyncio.wait(tasks, timeout=75)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        evidence = [
            {"coverage_id": f"{name}_{depth}_{statistic}", "status": "service_error", "value": None,
             "reason": "overall_timeout" if isinstance(outcome, asyncio.CancelledError) else "coverage_task_failed"}
            if isinstance(outcome, BaseException) else outcome
            for (name, statistic), outcome in zip(keys, outcomes)
        ]
    rows = []
    for index, (name, (label, factor, unit)) in enumerate(PROPERTIES.items()):
        mean, lower, upper = evidence[index * 3:index * 3 + 3]
        if mean["status"] != "ok":
            continue
        bounds_valid = lower["status"] == upper["status"] == "ok" and lower["value"] <= upper["value"]
        if lower["status"] == upper["status"] == "ok" and not bounds_valid:
            lower.update(status="invalid_response", reason="reversed_prediction_bounds")
            upper.update(status="invalid_response", reason="reversed_prediction_bounds")
        rows.append({"parameter": label, "value": mean["value"] / factor, "unit": unit, "depth": depth,
                     "lower": lower["value"] / factor if bounds_valid else None,
                     "upper": upper["value"] / factor if bounds_valid else None,
                     "source_url": mean["source_url"], "conversion_factor": factor,
                     "prediction_interval_status": "available" if bounds_valid else "unavailable"})
    failures = {entry["status"] for entry in evidence if entry["status"] != "ok"}
    availability = "complete" if not failures else "incomplete_properties" if rows else "service_error" if "service_error" in failures else "invalid_response" if "invalid_response" in failures else "no_coverage"
    return {"measurements": rows, "availability": availability, "coverage_evidence": evidence,
            "retrieved_at": datetime.now(timezone.utc).isoformat(), "units_reference": UNITS_SOURCE}