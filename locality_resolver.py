"""
Hotspot Detective: Automatic Locality Resolver (locality_resolver.py)

Resolves Jaipur locality/neighbourhood names from stored cell coordinates
(centroid_lat, centroid_lon) without hardcoded cell-ID mappings or client GPS:
  1. Primary: Point-in-polygon matching against OpenStreetMap boundary polygons
     (Overpass API bulk query over Jaipur BBOX_WGS84, cached locally).
     Matches inside fine locality/neighbourhood/suburb polygons are marked
     'boundary_verified' with 'high' confidence.
  2. Secondary fallback (cells outside mapped boundaries): Komoot Photon OSM-backed
     reverse geocoding (or a self-hosted Nominatim URL configured via
     LOCALITY_GEOCODER_URL), avoiding systematic public nominatim.openstreetmap.org
     usage. Strict locality fields only (never roads/shops/landmarks).
     Reverse-geocoded hits are marked 'provider_reported' ('medium' confidence) or
     'approximate' ('low' confidence) — never 'boundary_verified'.
  3. Server-side JSON cache keyed by cell_id, coordinates, and dataset_version.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import linemerge, polygonize, unary_union

import config

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
PHOTON_REVERSE_URL = "https://photon.komoot.io/reverse"
SELF_HOSTED_NOMINATIM_ENV = "LOCALITY_GEOCODER_URL"
USER_AGENT = "HotspotDetectiveJaipurAudit/1.0 (OpenStreetMap attribution)"

GEOCODER_MIN_INTERVAL_S = 0.25
REQUEST_TIMEOUT_S = 15
CACHE_TTL_DAYS = 30
MAX_GEOCODER_CALLS_PER_BATCH = 30

# Generic top-level names that must NOT be presented as a local neighbourhood
_GENERIC_REGION_NAMES = {
    "jaipur",
    "jaipur municipal corporation",
    "greater jaipur",
    "jaipur district",
    "jaipur urban",
    "jaipur tehsil",
    "rajasthan",
    "india",
}

# Verified local OSM place values and priority tiers (lower = finer / higher priority)
_LOCALITY_PLACE_TIERS = {
    "neighbourhood": (1, "boundary_verified", "high"),
    "quarter": (1, "boundary_verified", "high"),
    "suburb": (2, "boundary_verified", "high"),
    "residential": (2, "boundary_verified", "medium"),
    "town": (2, "boundary_verified", "medium"),
    "village": (2, "boundary_verified", "medium"),
    "locality": (3, "approximate", "low"),
    "city_district": (3, "approximate", "low"),
}

_PHOTON_LOCALITY_FEATURE_TYPES = {
    "district",
    "locality",
    "suburb",
    "neighbourhood",
    "quarter",
    "village",
    "town",
}

_CACHE_LOCK = threading.Lock()
_LAST_GEOCODER_TS = 0.0


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


def _is_generic_name(name: Optional[str]) -> bool:
    if not name:
        return True
    cleaned = " ".join(str(name).strip().split())
    if len(cleaned) < 2 or cleaned.isdigit():
        return True
    return cleaned.lower() in _GENERIC_REGION_NAMES


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, path)


def _load_json_safe(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _is_cache_entry_fresh(
    entry: Dict[str, Any],
    cell_id: int,
    lat: float,
    lon: float,
    dataset_version: Optional[str],
    max_age_days: int = CACHE_TTL_DAYS,
) -> bool:
    if not isinstance(entry, dict):
        return False
    if entry.get("cell_id") != int(cell_id):
        return False
    if abs(float(entry.get("centroid_lat", 999.0)) - float(lat)) > 1e-5:
        return False
    if abs(float(entry.get("centroid_lon", 999.0)) - float(lon)) > 1e-5:
        return False
    if dataset_version and entry.get("dataset_version") != dataset_version:
        return False
    if (entry.get("source_metadata") or {}).get("transient_error"):
        return False
    # Invalidate older cache entries created under previous public nominatim/verified schema
    if entry.get("locality_status") == "verified":
        return False
    ts_str = entry.get("resolved_at_utc")
    if not ts_str:
        return False
    try:
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        age_days = (datetime.now(timezone.utc) - ts).total_seconds() / 86400.0
        return age_days <= max_age_days
    except Exception:
        return False


def _coords_from_overpass_geom(geom_list: List[Dict[str, float]]) -> List[Tuple[float, float]]:
    return [(float(pt["lon"]), float(pt["lat"])) for pt in geom_list if "lon" in pt and "lat" in pt]


def _build_polygon_from_overpass_element(el: Dict[str, Any]):
    el_type = el.get("type")
    if el_type == "way":
        coords = _coords_from_overpass_geom(el.get("geometry") or [])
        if len(coords) >= 4:
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            poly = Polygon(coords)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty and poly.area > 0:
                return poly
        return None

    if el_type == "relation":
        outer_lines: List[LineString] = []
        inner_polys: List[Polygon] = []
        for member in el.get("members") or []:
            if member.get("type") != "way":
                continue
            coords = _coords_from_overpass_geom(member.get("geometry") or [])
            if len(coords) < 2:
                continue
            role = member.get("role") or "outer"
            if role == "inner":
                if len(coords) >= 4:
                    if coords[0] != coords[-1]:
                        coords.append(coords[0])
                    p = Polygon(coords)
                    if not p.is_valid:
                        p = p.buffer(0)
                    if not p.is_empty:
                        inner_polys.append(p)
            else:
                outer_lines.append(LineString(coords))
        if not outer_lines:
            return None
        merged = linemerge(outer_lines)
        polys = list(polygonize(merged))
        if not polys:
            return None
        outer_geom = unary_union(polys)
        if inner_polys:
            outer_geom = outer_geom.difference(unary_union(inner_polys))
        if not outer_geom.is_valid:
            outer_geom = outer_geom.buffer(0)
        if not outer_geom.is_empty and outer_geom.area > 0:
            return outer_geom
    return None


def _classify_osm_boundary_tags(tags: Dict[str, Any]) -> Optional[Tuple[int, str, str]]:
    place = str(tags.get("place") or "").strip().lower()
    admin_level = str(tags.get("admin_level") or "").strip()
    if place in _LOCALITY_PLACE_TIERS:
        return _LOCALITY_PLACE_TIERS[place]
    if tags.get("boundary") == "administrative":
        if admin_level in ("10", "11"):
            return (1, "boundary_verified", "high")
        if admin_level == "9":
            return (2, "boundary_verified", "high")
        if admin_level in ("7", "8"):
            return (3, "approximate", "low")
    return None


def fetch_or_load_boundaries(
    bbox_wgs84: Optional[List[float]] = None,
    allow_network: bool = True,
    force_refresh: bool = False,
) -> List[Dict[str, Any]]:
    """Fetch named OSM locality/administrative boundary polygons over Jaipur bbox or read cache."""
    cache_path = config.LOCALITY_BOUNDARIES_CACHE_PATH
    if not force_refresh:
        cached = _load_json_safe(cache_path)
        if cached and isinstance(cached.get("features"), list) and len(cached["features"]) > 0:
            ts_str = cached.get("fetched_at_utc")
            try:
                ts = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
                if (datetime.now(timezone.utc) - ts).total_seconds() / 86400.0 <= CACHE_TTL_DAYS:
                    return cached["features"]
            except Exception:
                return cached["features"]

    if not allow_network:
        cached = _load_json_safe(cache_path)
        return list(cached.get("features", [])) if cached else []

    min_lon, min_lat, max_lon, max_lat = bbox_wgs84 or config.BBOX_WGS84
    south, west, north, east = min_lat - 0.02, min_lon - 0.02, max_lat + 0.02, max_lon + 0.02
    query = (
        f"[out:json][timeout:20];"
        f"("
        f'relation["boundary"="administrative"]["name"]({south},{west},{north},{east});'
        f'way["boundary"="administrative"]["name"]({south},{west},{north},{east});'
        f'relation["place"~"^(neighbourhood|quarter|suburb|town|village|city_district|locality)$"]["name"]({south},{west},{north},{east});'
        f'way["place"~"^(neighbourhood|quarter|suburb|town|village|city_district|locality)$"]["name"]({south},{west},{north},{east});'
        f");"
        f"out geom;"
    )

    raw_elements: Optional[List[Dict[str, Any]]] = None
    for endpoint in OVERPASS_URLS:
        try:
            resp = requests.post(
                endpoint,
                data={"data": query},
                headers={"User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT_S + 10,
            )
            resp.raise_for_status()
            if "json" not in (resp.headers.get("content-type") or "").lower():
                continue
            raw_elements = resp.json().get("elements", [])
            break
        except Exception:
            continue

    if raw_elements is None:
        cached = _load_json_safe(cache_path)
        return list(cached.get("features", [])) if cached else []

    features: List[Dict[str, Any]] = []
    for el in raw_elements:
        tags = el.get("tags") or {}
        name = tags.get("name:en") or tags.get("name")
        if _is_generic_name(name):
            continue
        cls = _classify_osm_boundary_tags(tags)
        if not cls:
            continue
        tier, status, confidence = cls
        geom = _build_polygon_from_overpass_element(el)
        if geom is None or geom.area > 0.04:
            continue
        features.append({
            "osm_ref": f"{el.get('type')}/{el.get('id')}",
            "name": " ".join(str(name).strip().split()),
            "place": tags.get("place"),
            "admin_level": tags.get("admin_level"),
            "tier": tier,
            "status": status,
            "confidence": confidence,
            "area_deg2": round(float(geom.area), 8),
            "geojson": json.loads(json.dumps(geom.__geo_interface__)),
        })

    _atomic_write_json(
        cache_path,
        {
            "provider": "OpenStreetMap Overpass Boundaries",
            "fetched_at_utc": _now_utc_iso(),
            "bbox_wgs84": [west, south, east, north],
            "feature_count": len(features),
            "features": features,
        },
    )
    return features


def _parse_boundary_geoms(features: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    parsed = []
    for feat in features:
        gj = feat.get("geojson") or {}
        gtype = gj.get("type")
        coords = gj.get("coordinates")
        if not coords:
            continue
        try:
            if gtype == "Polygon":
                geom = Polygon(coords[0], coords[1:])
            elif gtype == "MultiPolygon":
                geom = MultiPolygon([Polygon(p[0], p[1:]) for p in coords])
            else:
                continue
            if not geom.is_valid:
                geom = geom.buffer(0)
            if not geom.is_empty:
                parsed.append({**feat, "_geom": geom})
        except Exception:
            continue
    return parsed


def match_point_in_boundaries(
    lat: float,
    lon: float,
    parsed_boundaries: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Find best matching OSM polygon containing Point(lon, lat) ordered by tier and smallest area."""
    if not parsed_boundaries:
        return None
    pt = Point(float(lon), float(lat))
    hits = [b for b in parsed_boundaries if b["_geom"].covers(pt)]
    if not hits:
        return None
    hits.sort(key=lambda b: (int(b.get("tier", 9)), float(b.get("area_deg2", 1.0))))
    best = hits[0]
    return {
        "locality_name": best["name"],
        "locality_status": best["status"],
        "locality_source": "OpenStreetMap Overpass Boundaries",
        "locality_match_type": "boundary_polygon",
        "locality_confidence": best["confidence"],
        "source_metadata": {
            "osm_ref": best.get("osm_ref"),
            "place": best.get("place"),
            "admin_level": best.get("admin_level"),
            "area_deg2": best.get("area_deg2"),
        },
    }


def _is_in_jaipur_region(
    address: Dict[str, Any],
    queried_lat: float,
    queried_lon: float,
    returned_lat: Optional[float],
    returned_lon: Optional[float],
    boundingbox: Optional[List[float]],
) -> bool:
    """
    Strictly verify returned administrative context belongs to Jaipur, Rajasthan and is
    geographically consistent with the queried coordinate. Rejects conflicting city/district values.
    """
    country_code = str(address.get("countrycode") or address.get("country_code") or "").strip().lower()
    if country_code and country_code != "in":
        return False

    country = str(address.get("country") or "").strip().lower()
    if country and "india" not in country:
        return False

    state = str(address.get("state") or "").strip().lower()
    if state and "rajasthan" not in state:
        return False

    # Reject any conflicting city / state_district / county that does not reference Jaipur
    region_fields = ("city", "state_district", "county")
    confirmed_jaipur = False
    for key in region_fields:
        val = str(address.get(key) or "").strip().lower()
        if not val:
            continue
        if "jaipur" in val:
            confirmed_jaipur = True
        else:
            return False

    if not confirmed_jaipur:
        return False

    # Confirm returned point or extent matches queried coordinate within tight geographic tolerance
    if boundingbox and len(boundingbox) == 4:
        try:
            # Accept Nominatim [s, n, w, e] or Photon [w, s, e, n] via explicit min/max
            lats = sorted([float(boundingbox[0]), float(boundingbox[1])])
            lons = sorted([float(boundingbox[2]), float(boundingbox[3])])
            # Check if boundingbox was [w, s, e, n] (lon around 75, lat around 26)
            if abs(float(boundingbox[0])) > 60 and abs(float(boundingbox[1])) < 40:
                lons = sorted([float(boundingbox[0]), float(boundingbox[2])])
                lats = sorted([float(boundingbox[1]), float(boundingbox[3])])
            if (lats[0] - 0.03) <= queried_lat <= (lats[1] + 0.03) and (lons[0] - 0.03) <= queried_lon <= (lons[1] + 0.03):
                return True
        except Exception:
            pass

    if returned_lat is not None and returned_lon is not None:
        return _haversine_km(queried_lat, queried_lon, returned_lat, returned_lon) <= 5.0

    return False


def extract_locality_from_photon_payload(
    payload: Dict[str, Any],
    queried_lat: float,
    queried_lon: float,
) -> Dict[str, Any]:
    """Extract provider-reported locality from Komoot Photon GeoJSON (OSM-backed, never roads/shops)."""
    features = payload.get("features") if isinstance(payload, dict) else None
    if not features:
        return {
            "locality_name": None,
            "locality_status": "unresolved",
            "locality_source": "OpenStreetMap / Komoot Photon (reverse)",
            "locality_match_type": "none",
            "locality_confidence": "none",
            "source_metadata": {"reason": "empty_features"},
        }

    feat = features[0]
    props = feat.get("properties") or {}
    coords = (feat.get("geometry") or {}).get("coordinates") or []
    ret_lon = float(coords[0]) if len(coords) >= 2 else None
    ret_lat = float(coords[1]) if len(coords) >= 2 else None
    extent = props.get("extent")

    if not _is_in_jaipur_region(props, queried_lat, queried_lon, ret_lat, ret_lon, extent):
        return {
            "locality_name": None,
            "locality_status": "unresolved",
            "locality_source": "OpenStreetMap / Komoot Photon (reverse)",
            "locality_match_type": "none",
            "locality_confidence": "none",
            "source_metadata": {
                "reason": "jaipur_region_validation_failed",
                "city": props.get("city"),
                "county": props.get("county"),
                "state": props.get("state"),
            },
        }

    dist_km = (
        round(_haversine_km(queried_lat, queried_lon, ret_lat, ret_lon), 3)
        if ret_lat is not None and ret_lon is not None
        else None
    )

    candidate: Optional[Tuple[str, str]] = None
    for key in ("district", "locality", "suburb", "neighbourhood", "quarter"):
        val = props.get(key)
        if not _is_generic_name(val):
            candidate = (" ".join(str(val).strip().split()), key)
            break

    if candidate is None:
        ftype = str(props.get("type") or "").strip().lower()
        if ftype in _PHOTON_LOCALITY_FEATURE_TYPES and not _is_generic_name(props.get("name")):
            candidate = (" ".join(str(props["name"]).strip().split()), f"type:{ftype}")

    if candidate:
        name, field_used = candidate
        is_far = dist_km is not None and dist_km > 3.0
        return {
            "locality_name": name,
            "locality_status": "approximate" if is_far else "provider_reported",
            "locality_source": "OpenStreetMap / Komoot Photon (reverse)",
            "locality_match_type": "reverse_geocode_approximate" if is_far else "reverse_geocode_locality",
            "locality_confidence": "low" if is_far else "medium",
            "source_metadata": {
                "osm_type": props.get("osm_type"),
                "osm_id": props.get("osm_id"),
                "osm_key": props.get("osm_key"),
                "osm_value": props.get("osm_value"),
                "feature_type": props.get("type"),
                "address_key": field_used,
                "distance_km": dist_km,
            },
        }

    return {
        "locality_name": None,
        "locality_status": "unresolved",
        "locality_source": "OpenStreetMap / Komoot Photon (reverse)",
        "locality_match_type": "none",
        "locality_confidence": "none",
        "source_metadata": {
            "reason": "no_locality_level_field",
            "feature_type": props.get("type"),
        },
    }


def extract_locality_from_nominatim_payload(
    payload: Dict[str, Any],
    queried_lat: float,
    queried_lon: float,
    source_label: str = "Self-hosted Nominatim (reverse)",
) -> Dict[str, Any]:
    """Extract provider-reported or approximate locality from a Nominatim-compatible JSON payload."""
    if not isinstance(payload, dict) or payload.get("error"):
        return {
            "locality_name": None,
            "locality_status": "unresolved",
            "locality_source": source_label,
            "locality_match_type": "none",
            "locality_confidence": "none",
            "source_metadata": {"reason": str((payload or {}).get("error") or "empty_response")},
        }

    address = payload.get("address") or {}
    ret_lat = float(payload["lat"]) if payload.get("lat") is not None else None
    ret_lon = float(payload["lon"]) if payload.get("lon") is not None else None
    bbox = payload.get("boundingbox")

    if not _is_in_jaipur_region(address, queried_lat, queried_lon, ret_lat, ret_lon, bbox):
        return {
            "locality_name": None,
            "locality_status": "unresolved",
            "locality_source": source_label,
            "locality_match_type": "none",
            "locality_confidence": "none",
            "source_metadata": {"reason": "jaipur_region_validation_failed", "address_keys": list(address.keys())},
        }

    dist_km = (
        round(_haversine_km(queried_lat, queried_lon, ret_lat, ret_lon), 3)
        if ret_lat is not None and ret_lon is not None
        else None
    )

    for key in ("neighbourhood", "quarter", "suburb", "residential", "village", "town"):
        val = address.get(key)
        if not _is_generic_name(val):
            cleaned = " ".join(str(val).strip().split())
            is_far = dist_km is not None and dist_km > 3.0
            return {
                "locality_name": cleaned,
                "locality_status": "approximate" if is_far else "provider_reported",
                "locality_source": source_label,
                "locality_match_type": "reverse_geocode_approximate" if is_far else "reverse_geocode_locality",
                "locality_confidence": "low" if is_far else "medium",
                "source_metadata": {
                    "place_id": payload.get("place_id"),
                    "osm_type": payload.get("osm_type"),
                    "osm_id": payload.get("osm_id"),
                    "address_key": key,
                    "distance_km": dist_km,
                },
            }

    for key in ("city_district", "subdistrict", "municipality"):
        val = address.get(key)
        if not _is_generic_name(val):
            cleaned = " ".join(str(val).strip().split())
            return {
                "locality_name": cleaned,
                "locality_status": "approximate",
                "locality_source": source_label,
                "locality_match_type": "reverse_geocode_approximate",
                "locality_confidence": "low",
                "source_metadata": {
                    "place_id": payload.get("place_id"),
                    "osm_type": payload.get("osm_type"),
                    "osm_id": payload.get("osm_id"),
                    "address_key": key,
                    "distance_km": dist_km,
                },
            }

    return {
        "locality_name": None,
        "locality_status": "unresolved",
        "locality_source": source_label,
        "locality_match_type": "none",
        "locality_confidence": "none",
        "source_metadata": {"reason": "no_locality_level_field", "address_keys": list(address.keys())},
    }


def _query_reverse_geocoder(lat: float, lon: float, session: requests.Session) -> Tuple[str, Dict[str, Any]]:
    """
    Query permitted scalable reverse geocoder:
    - If LOCALITY_GEOCODER_URL env var is set (e.g. self-hosted Nominatim), uses that endpoint.
    - Otherwise uses OpenStreetMap-backed Komoot Photon (photon.komoot.io/reverse),
      never systematically hitting public nominatim.openstreetmap.org.
    """
    global _LAST_GEOCODER_TS
    elapsed = time.monotonic() - _LAST_GEOCODER_TS
    if elapsed < GEOCODER_MIN_INTERVAL_S:
        time.sleep(GEOCODER_MIN_INTERVAL_S - elapsed)
    _LAST_GEOCODER_TS = time.monotonic()

    custom_url = os.environ.get(SELF_HOSTED_NOMINATIM_ENV, "").strip()
    if custom_url:
        if "nominatim.openstreetmap.org" in custom_url.lower():
            raise ValueError("Public nominatim.openstreetmap.org is disallowed for automated grid geocoding.")
        resp = session.get(
            custom_url,
            params={
                "lat": f"{float(lat):.6f}",
                "lon": f"{float(lon):.6f}",
                "format": "jsonv2",
                "addressdetails": 1,
                "zoom": 14,
                "accept-language": "en",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT_S,
        )
        resp.raise_for_status()
        return ("nominatim", resp.json())

    resp = session.get(
        PHOTON_REVERSE_URL,
        params={
            "lat": f"{float(lat):.6f}",
            "lon": f"{float(lon):.6f}",
            "lang": "en",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT_S,
    )
    resp.raise_for_status()
    return ("photon", resp.json())


def resolve_cells_localities(
    cells: Iterable[Dict[str, Any]],
    dataset_version: Optional[str],
    allow_network: bool = True,
    force_refresh: bool = False,
) -> Dict[int, Dict[str, Any]]:
    """
    Resolve locality metadata for given cells ({cell_id, centroid_lat, centroid_lon})
    using automatic server-side caching, OSM boundary polygons, and Photon reverse fallback.
    """
    cell_list = list(cells)
    if not cell_list:
        return {}

    cache_path = config.LOCALITY_CACHE_PATH
    with _CACHE_LOCK:
        cache_doc = _load_json_safe(cache_path) or {}
        entries = cache_doc.get("entries") or {}

        results: Dict[int, Dict[str, Any]] = {}
        missing_cells: List[Dict[str, Any]] = []

        for c in cell_list:
            cid = int(c["cell_id"])
            lat = float(c["centroid_lat"])
            lon = float(c["centroid_lon"])
            cached = entries.get(str(cid))
            if not force_refresh and _is_cache_entry_fresh(cached, cid, lat, lon, dataset_version):
                results[cid] = cached
            else:
                missing_cells.append({"cell_id": cid, "centroid_lat": lat, "centroid_lon": lon})

        if not missing_cells:
            return results

        boundaries = fetch_or_load_boundaries(
            allow_network=allow_network,
            force_refresh=force_refresh,
        )
        parsed_boundaries = _parse_boundary_geoms(boundaries)

        unresolved_for_geocoder: List[Dict[str, Any]] = []
        for c in missing_cells:
            cid = c["cell_id"]
            hit = match_point_in_boundaries(c["centroid_lat"], c["centroid_lon"], parsed_boundaries)
            if hit:
                rec = {
                    "cell_id": cid,
                    "centroid_lat": round(c["centroid_lat"], 6),
                    "centroid_lon": round(c["centroid_lon"], 6),
                    "dataset_version": dataset_version,
                    **hit,
                    "resolved_at_utc": _now_utc_iso(),
                }
                entries[str(cid)] = rec
                results[cid] = rec
            else:
                unresolved_for_geocoder.append(c)

        if unresolved_for_geocoder:
            session = requests.Session()
            geo_count = 0
            for c in unresolved_for_geocoder:
                cid = c["cell_id"]
                if not allow_network or geo_count >= MAX_GEOCODER_CALLS_PER_BATCH:
                    rec = {
                        "cell_id": cid,
                        "centroid_lat": round(c["centroid_lat"], 6),
                        "centroid_lon": round(c["centroid_lon"], 6),
                        "dataset_version": dataset_version,
                        "locality_name": None,
                        "locality_status": "unresolved",
                        "locality_source": "none",
                        "locality_match_type": "none",
                        "locality_confidence": "none",
                        "source_metadata": {
                            "reason": "network_disabled_or_rate_cap",
                            "transient_error": not allow_network,
                        },
                        "resolved_at_utc": _now_utc_iso(),
                    }
                    results[cid] = rec
                    if allow_network:
                        entries[str(cid)] = rec
                    continue

                geo_count += 1
                try:
                    kind, payload = _query_reverse_geocoder(c["centroid_lat"], c["centroid_lon"], session)
                    if kind == "nominatim":
                        parsed = extract_locality_from_nominatim_payload(
                            payload, c["centroid_lat"], c["centroid_lon"]
                        )
                    else:
                        parsed = extract_locality_from_photon_payload(
                            payload, c["centroid_lat"], c["centroid_lon"]
                        )
                    rec = {
                        "cell_id": cid,
                        "centroid_lat": round(c["centroid_lat"], 6),
                        "centroid_lon": round(c["centroid_lon"], 6),
                        "dataset_version": dataset_version,
                        **parsed,
                        "resolved_at_utc": _now_utc_iso(),
                    }
                    entries[str(cid)] = rec
                    results[cid] = rec
                except Exception as exc:
                    rec = {
                        "cell_id": cid,
                        "centroid_lat": round(c["centroid_lat"], 6),
                        "centroid_lon": round(c["centroid_lon"], 6),
                        "dataset_version": dataset_version,
                        "locality_name": None,
                        "locality_status": "unresolved",
                        "locality_source": "OpenStreetMap / Komoot Photon (reverse)",
                        "locality_match_type": "none",
                        "locality_confidence": "none",
                        "source_metadata": {
                            "reason": f"provider_error: {type(exc).__name__}",
                            "transient_error": True,
                        },
                        "resolved_at_utc": _now_utc_iso(),
                    }
                    results[cid] = rec

        _atomic_write_json(
            cache_path,
            {
                "schema_version": 2,
                "dataset_version": dataset_version,
                "updated_at_utc": _now_utc_iso(),
                "entries": entries,
            },
        )
        return results


def resolve_dataframe_localities(
    df: pd.DataFrame,
    dataset_version: Optional[str],
    allow_network: bool = True,
    force_refresh: bool = False,
) -> Dict[int, Dict[str, Any]]:
    cells = [
        {
            "cell_id": int(r["cell_id"]),
            "centroid_lat": float(r["centroid_lat"]),
            "centroid_lon": float(r["centroid_lon"]),
        }
        for _, r in df.iterrows()
    ]
    return resolve_cells_localities(
        cells,
        dataset_version=dataset_version,
        allow_network=allow_network,
        force_refresh=force_refresh,
    )


if __name__ == "__main__":
    import agent
    import build_table

    ver = build_table.read_dataset_version(config.CELLS_PARQUET_PATH)
    top_df = agent.get_top_target_cells(count=config.TOP_HOTSPOTS_COUNT)
    resolved = resolve_dataframe_localities(top_df, dataset_version=ver, allow_network=True, force_refresh=True)
    for _, row in top_df.iterrows():
        cid = int(row["cell_id"])
        meta = resolved.get(cid, {})
        print(
            f"Rank {int(row['rank']):>2} | Cell #{cid} ({row['centroid_lat']:.4f}, {row['centroid_lon']:.4f}) -> "
            f"{meta.get('locality_name') or 'UNRESOLVED'} | {meta.get('locality_status')} | "
            f"{meta.get('locality_match_type')} | {meta.get('locality_confidence')} | {meta.get('locality_source')}"
        )
