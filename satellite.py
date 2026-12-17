import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx
import numpy as np
import rasterio
from pydantic import Field
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform, transform_bounds
from rasterio.windows import Window

from .soil import Location

STAC = "https://earth-search.aws.element84.com/v1"
RASTER_SLOTS = asyncio.Semaphore(2)


class SatelliteRequest(Location):
    history_days: int = Field(default=60, ge=7, le=180)
    demo: bool = False


def indices(red, nir, blue, scl):
    valid = np.isin(scl, [4, 5]) & np.isfinite(red) & np.isfinite(nir)
    valid &= (red >= 0) & (nir >= 0) & (red <= 1.5) & (nir <= 1.5) & (nir + red > 1e-6)
    ndvi = np.full(red.shape, np.nan, dtype=float)
    np.divide(nir - red, nir + red, out=ndvi, where=valid)
    denominator = nir + 6 * red - 7.5 * blue + 1
    evi_valid = valid & np.isfinite(blue) & (blue >= 0) & (blue <= 1.5) & (np.abs(denominator) > 1e-6)
    evi = np.full(red.shape, np.nan, dtype=float)
    np.divide(2.5 * (nir - red), denominator, out=evi, where=evi_valid)
    return ndvi, evi, float(valid.mean())


def read_scene(item: dict, request: SatelliteRequest) -> dict | None:
    assets = item["assets"]
    for name in ("red", "nir", "blue", "scl"):
        parsed = urlparse(assets[name]["href"])
        if parsed.scheme != "https" or parsed.hostname != "sentinel-cogs.s3.us-west-2.amazonaws.com":
            raise ValueError("Unexpected raster asset host")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="8", GDAL_HTTP_MAX_RETRY="0", VSI_CACHE=True):
        with rasterio.open(assets["red"]["href"]) as reference:
            east, north = transform("EPSG:4326", reference.crs, [request.longitude], [request.latitude])
            row, column = reference.index(east[0], north[0])
            window = Window(column - 5, row - 5, 10, 10)
            if window.col_off < 0 or window.row_off < 0 or column + 5 > reference.width or row + 5 > reference.height:
                raise ValueError("Sample intersects tile boundary")
            target_transform, target_crs = reference.window_transform(window), reference.crs
            bounds = transform_bounds(target_crs, "EPSG:4326", *reference.window_bounds(window))
        bands = {}
        for name in ("red", "nir", "blue", "scl"):
            with rasterio.open(assets[name]["href"]) as source:
                with WarpedVRT(source, crs=target_crs, transform=target_transform, width=10, height=10,
                               resampling=Resampling.nearest) as aligned:
                    raw = aligned.read(1, masked=True).astype(float).filled(np.nan)
            if name != "scl":
                calibration = assets[name]["raster:bands"][0]
                raw = raw * calibration["scale"] + calibration.get("offset", 0)
            bands[name] = raw
    ndvi, evi, coverage = indices(bands["red"], bands["nir"], bands["blue"], bands["scl"])
    if coverage < 0.5:
        return None
    return {"scene_id": item["id"], "date": item["properties"]["datetime"],
            "source_url": STAC + "/collections/sentinel-2-l2a/items/" + item["id"],
            "ndvi": round(float(np.nanmedian(ndvi)), 4),
            "evi": round(float(np.nanmedian(evi)), 4) if np.isfinite(evi).any() else None,
            "valid_fraction": round(coverage, 3), "evi_valid_fraction": round(float(np.isfinite(evi).mean()), 3),
            "bounds": list(bounds), "scene_cloud_percent": item["properties"].get("eo:cloud_cover"),
            "ndvi_grid": [[round(float(value), 3) if np.isfinite(value) else None for value in values] for values in ndvi]}


def farmer_satellite_report(result: dict) -> dict:
    report = {"headline": "No usable view of the field", "decision": "Wait for a usable image or inspect the field directly.",
              "findings": [], "actions": ["Try a longer search period or check the location."],
              "limits": ["This is a roughly 100 m square sample, not your entire farm.",
                         "NDVI is an index from -1 to +1, not a percentage of green area or a crop-health score.",
                         "Greenness bands are a broad display guide, not crop-specific agronomic thresholds: below 0.20 little signal; 0.20 to below 0.40 sparse; 0.40 to below 0.60 moderate; 0.60 and above strong."]}
    if not result["scenes"]:
        return report
    latest = result["scenes"][-1]
    value = latest["ndvi"]
    level = "Little vegetation signal" if value < 0.2 else "Sparse greenness signal" if value < 0.4 else "Moderate greenness signal" if value < 0.6 else "Strong greenness signal"
    report["headline"] = level + " in the observed part of the sample"
    report["findings"].append({"label": "How green is it?", "value": f"NDVI {value:.3f}",
                               "meaning": f"{level}. Higher NDVI generally indicates more green vegetation, but crop type, growth stage and exposed soil affect it. It does not prove the crop is healthy."})
    coverage = latest.get("valid_fraction")
    report["findings"].append({"label": "How much could be checked?", "value": f"{coverage:.0%} usable" if coverage is not None else "Unknown coverage",
                               "meaning": f"About {coverage * 100:.0f} of the 100 sample pixels were usable; the rest cannot be assessed. This is observation coverage, not percent green." if coverage is not None else "Coverage was not supplied; do not assume the whole sample was assessed."})
    change = result["ndvi_change"]
    if change is None:
        trend_value, trend_meaning = "Change unknown", "Only one usable date is available; improvement or decline cannot be determined."
    else:
        first = result["scenes"][0]
        trend_value = f"{'Increased' if change > 0 else 'Decreased' if change < 0 else 'Unchanged'}: {change:+.4f} NDVI units"
        trend_meaning = f"From {first['ndvi']:.4f} on {first['date'][:10]} to {value:.4f} on {latest['date'][:10]}. This is a first-to-last comparison, not necessarily a steady trend. Different usable pixels and image conditions can affect the change."
    report["findings"].append({"label": "Has greenness changed?", "value": trend_value, "meaning": trend_meaning})
    evi_coverage = latest.get("evi_valid_fraction", 0)
    evi_usable = latest.get("evi") is not None and evi_coverage >= 0.5
    report["findings"].append({"label": "Second vegetation check (EVI)",
                               "value": f"EVI {latest['evi']:.3f}" if evi_usable else "Too little evidence for advice",
                               "meaning": f"Only {evi_coverage:.0%} of the sample supports EVI; its value is not used to judge this field." if not evi_usable else f"EVI uses near-infrared, red and blue light to describe vegetation. Coverage: {evi_coverage:.0%}. It is not a percentage or an independent diagnosis."})
    report["findings"].append({"label": "When was the field observed?", "value": latest["date"][:10],
                               "meaning": f"The latest usable image is {result['age_days']} days old. It is not a live view."})
    report["decision"] = "Continue routine field monitoring; these readings alone do not justify a treatment."
    report["actions"] = ["Compare the observed greenness with the crop's expected growth stage and recent harvest or field work.",
                         "Inspect visibly weak or patchy areas for water conditions, crop establishment and damage before choosing a response.",
                         "Do not choose fertilizer, irrigation amounts or pesticides from these indices alone."]
    if value < 0.4 or (change is not None and change < 0):
        report["decision"] = "Check the field before taking action: the observed greenness is low or has declined."
    if result["age_days"] > 14:
        report["decision"] = "Get a recent observation or inspect the field; this image is too old for a current-condition decision."
    if result["source_kind"] == "synthetic":
        report["headline"] = "Synthetic example: " + report["headline"]
        report["decision"] = "Demonstration only. Do not make a field decision from these invented measurements."
    report["limits"].append("A higher NDVI does not identify the cause of change, prove better yield or distinguish crops from weeds.")
    return report


def summarize(scenes: list[dict], warnings: list[str], request: SatelliteRequest, now: datetime) -> dict:
    scenes.sort(key=lambda scene: scene["date"])
    result = {"agent": "satellite", "source": "Synthetic demonstration" if request.demo else "Sentinel-2 L2A / Earth Search",
              "source_kind": "synthetic" if request.demo else "observation", "scenes": scenes,
              "location": {"latitude": request.latitude, "longitude": request.longitude}, "sample_width_m": 100,
              "warnings": warnings, "ndvi_change": None, "status": "unavailable"}
    if not scenes:
        warnings.append("No usable scenes were returned; no measurement or trend has been invented.")
        result["farmer_report"] = farmer_satellite_report(result)
        return result
    age = (now - datetime.fromisoformat(scenes[-1]["date"].replace("Z", "+00:00"))).days
    result["age_days"] = age
    if len(scenes) > 1:
        result["ndvi_change"] = round(scenes[-1]["ndvi"] - scenes[0]["ndvi"], 4)
    else:
        warnings.append("One usable date cannot establish a trend.")
    if age > 14:
        warnings.append("The latest usable sample is older than 14 days.")
    if any(scene.get("evi_valid_fraction", 1) < 0.5 for scene in scenes):
        warnings.append("Some dates have limited valid EVI coverage; do not treat their EVI as a complete sample.")
    result["status"] = "ok" if len(scenes) > 1 and age <= 14 else "partial"
    result["summary"] = f"Latest median NDVI: {scenes[-1]['ndvi']}. Usable dates: {len(scenes)}."
    result["farmer_report"] = farmer_satellite_report(result)
    result["next_step"] = result["farmer_report"]["decision"]
    return result


async def run_satellite(request: SatelliteRequest) -> dict:
    now = datetime.now(timezone.utc)
    warnings = ["100 m x 100 m sample around the pin, not an exact field-boundary aggregate.",
                "NDVI/EVI measure vegetation greenness, not disease, soil nutrients, yield or soil moisture."]
    if request.demo:
        warnings.insert(0, "SYNTHETIC DEMO: these values do not describe the selected field.")
        scenes = [{"scene_id": f"demo-{days}", "date": (now - timedelta(days=days)).isoformat(),
                   "ndvi": value, "evi": round(value * 0.8, 3), "valid_fraction": 0.9,
                   "evi_valid_fraction": 0.9,
                   "ndvi_grid": [[None if column == 0 else round(value + (row + column - 9) * 0.009, 3)
                                  for column in range(10)] for row in range(10)]}
                  for days, value in [(6, 0.67), (3, 0.62), (1, 0.54)]]
        return summarize(scenes, warnings, request, now)
    scenes = []
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(STAC + "/search", json={
                "collections": ["sentinel-2-l2a"],
                "intersects": {"type": "Point", "coordinates": [request.longitude, request.latitude]},
                "datetime": f"{(now - timedelta(days=request.history_days)).strftime('%Y-%m-%dT%H:%M:%SZ')}/{now.strftime('%Y-%m-%dT%H:%M:%SZ')}",
                "query": {"eo:cloud_cover": {"lte": 70}}, "limit": 24,
                "sortby": [{"field": "properties.datetime", "direction": "desc"}],
            })
            response.raise_for_status()
            candidates = response.json().get("features", [])
        seen_days = set()
        attempts = 0
        for item in candidates:
            day = item.get("properties", {}).get("datetime", "")[:10]
            if not day or day in seen_days:
                continue
            if attempts >= 6 or len(scenes) >= 3:
                break
            attempts += 1
            try:
                async with RASTER_SLOTS:
                    scene = await asyncio.to_thread(read_scene, item, request)
                if scene:
                    scenes.append(scene)
                    seen_days.add(day)
                else:
                    warnings.append(f"{day}: fewer than 50% usable pixels; scene excluded.")
            except (rasterio.errors.RasterioError, ValueError, KeyError, TypeError, IndexError):
                warnings.append(f"{day}: raster data or calibration unavailable; scene excluded.")
        warnings.append(f"Checked {attempts} candidates from the latest catalog page (maximum 6); this is not an exhaustive historical search.")
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        warnings.append("Earth Search is unavailable or returned invalid data; try again later.")
    return summarize(scenes, warnings, request, now)