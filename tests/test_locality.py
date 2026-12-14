"""
Tests for automatic geographic locality resolution, caching, boundary matching,
strict Jaipur region conflict rejection, confidence separation, and /cells/top exposure.
"""

from fastapi.testclient import TestClient

import config
import locality_resolver
import server


def test_no_manual_cell_id_mappings_and_no_public_nominatim_default():
    """Confirm no hardcoded cell-ID locality mappings exist and public nominatim.openstreetmap.org is not used."""
    src = (config.BASE_DIR / "locality_resolver.py").read_text(encoding="utf-8")
    for forbidden in (
        "Vaishali Nagar",
        "Johari Bazaar",
        "Bapu Nagar",
        "MI Road",
        "4220 ->",
        "https://nominatim.openstreetmap.org",
    ):
        assert forbidden not in src


def test_boundary_polygon_point_in_polygon_confirms_boundary_verified_high():
    """Point-in-polygon boundary containment confirms boundary_verified/high using (lon, lat)."""
    coarse = {
        "osm_ref": "relation/100",
        "name": "Jaipur Urban District",
        "place": "city_district",
        "admin_level": "8",
        "tier": 3,
        "status": "approximate",
        "confidence": "low",
        "area_deg2": 0.01,
        "geojson": {
            "type": "Polygon",
            "coordinates": [[[75.70, 26.90], [75.80, 26.90], [75.80, 27.00], [75.70, 27.00], [75.70, 26.90]]],
        },
    }
    fine = {
        "osm_ref": "way/200",
        "name": "Bani Park",
        "place": "neighbourhood",
        "admin_level": None,
        "tier": 1,
        "status": "boundary_verified",
        "confidence": "high",
        "area_deg2": 0.0004,
        "geojson": {
            "type": "Polygon",
            "coordinates": [[[75.77, 26.92], [75.79, 26.92], [75.79, 26.94], [75.77, 26.94], [75.77, 26.92]]],
        },
    }
    parsed = locality_resolver._parse_boundary_geoms([coarse, fine])
    hit = locality_resolver.match_point_in_boundaries(lat=26.93, lon=75.78, parsed_boundaries=parsed)
    assert hit is not None
    assert hit["locality_name"] == "Bani Park"
    assert hit["locality_status"] == "boundary_verified"
    assert hit["locality_confidence"] == "high"
    assert hit["locality_match_type"] == "boundary_polygon"


def test_photon_and_nominatim_negative_region_and_landmark_rejection():
    """Reject roads/landmarks, non-Jaipur cities, conflicting counties/districts, and distant results."""
    # 1. Photon street feature without district/locality must stay unresolved (never report road name)
    street_only = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "osm_key": "highway",
                "type": "street",
                "name": "Sansar Chandra Road",
                "city": "Jaipur Municipal Corporation",
                "county": "Jaipur Tehsil",
                "state": "Rajasthan",
                "countrycode": "IN",
            },
            "geometry": {"type": "Point", "coordinates": [75.80, 26.92]},
        }],
    }
    r1 = locality_resolver.extract_locality_from_photon_payload(street_only, 26.92, 75.80)
    assert r1["locality_name"] is None
    assert r1["locality_status"] == "unresolved"

    # 2. Conflicting city (Ajmer) even when county mentions Jaipur or coords are inside Jaipur bbox -> REJECT
    conflicting_city = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "type": "district",
                "district": "Vaishali Nagar",
                "city": "Ajmer",
                "county": "Jaipur Tehsil",
                "state": "Rajasthan",
                "countrycode": "IN",
            },
            "geometry": {"type": "Point", "coordinates": [75.76, 26.95]},
        }],
    }
    r2 = locality_resolver.extract_locality_from_photon_payload(conflicting_city, 26.95, 75.76)
    assert r2["locality_name"] is None
    assert r2["locality_status"] == "unresolved"

    # 3. Conflicting county/state_district (Sikar / Dausa) with city Jaipur -> REJECT
    conflicting_county = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "district": "Some Locality",
                "city": "Jaipur",
                "county": "Dausa Tehsil",
                "state": "Rajasthan",
                "countrycode": "IN",
            },
            "geometry": {"type": "Point", "coordinates": [75.76, 26.95]},
        }],
    }
    r3 = locality_resolver.extract_locality_from_photon_payload(conflicting_county, 26.95, 75.76)
    assert r3["locality_name"] is None
    assert r3["locality_status"] == "unresolved"

    # 4. Missing Jaipur confirmation altogether -> REJECT
    no_jaipur_region = {
        "place_id": 10,
        "lat": "26.95",
        "lon": "75.76",
        "address": {"suburb": "Unknown Colony", "state": "Rajasthan", "country_code": "in"},
    }
    r4 = locality_resolver.extract_locality_from_nominatim_payload(no_jaipur_region, 26.95, 75.76)
    assert r4["locality_name"] is None
    assert r4["locality_status"] == "unresolved"

    # 5. Valid Photon locality is marked provider_reported / medium (NEVER boundary_verified / high)
    valid_photon = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "osm_type": "W",
                "osm_id": 676107898,
                "type": "street",
                "name": "Benad Road",
                "district": "Vidyadhar Nagar",
                "city": "Jaipur Municipal Corporation",
                "county": "Jaipur Tehsil",
                "state": "Rajasthan",
                "countrycode": "IN",
            },
            "geometry": {"type": "Point", "coordinates": [75.7601, 26.9561]},
        }],
    }
    r5 = locality_resolver.extract_locality_from_photon_payload(valid_photon, 26.9566, 75.7628)
    assert r5["locality_name"] == "Vidyadhar Nagar"
    assert r5["locality_status"] == "provider_reported"
    assert r5["locality_confidence"] == "medium"


def test_automatic_cache_reuse_coordinate_order_and_offline_resilience(tmp_path, monkeypatch):
    """Verify (lat, lon) coordinate order, cache reuse, disallowed public nominatim URL, and offline resilience."""
    monkeypatch.setattr(config, "LOCALITY_CACHE_PATH", tmp_path / "locality_cache.json")
    monkeypatch.setattr(config, "LOCALITY_BOUNDARIES_CACHE_PATH", tmp_path / "boundaries_cache.json")
    monkeypatch.setattr(locality_resolver, "fetch_or_load_boundaries", lambda **kw: [])

    seen_coords = []

    def _fake_geocoder(lat, lon, session):
        seen_coords.append((lat, lon))
        return (
            "photon",
            {
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "properties": {
                        "district": "Vidyadhar Nagar",
                        "city": "Jaipur Municipal Corporation",
                        "county": "Jaipur Tehsil",
                        "state": "Rajasthan",
                        "countrycode": "IN",
                    },
                    "geometry": {"type": "Point", "coordinates": [lon, lat]},
                }],
            },
        )

    monkeypatch.setattr(locality_resolver, "_query_reverse_geocoder", _fake_geocoder)

    sample_cells = [
        {"cell_id": 4220, "centroid_lat": 26.956638, "centroid_lon": 75.762805},
        {"cell_id": 4109, "centroid_lat": 26.959362, "centroid_lon": 75.759801},
    ]

    out1 = locality_resolver.resolve_cells_localities(sample_cells, dataset_version="observed-fbb88d2a93b3")
    assert seen_coords[0] == (26.956638, 75.762805)
    assert out1[4220]["locality_name"] == "Vidyadhar Nagar"
    assert out1[4220]["locality_status"] == "provider_reported"
    assert out1[4220]["locality_confidence"] == "medium"
    assert out1[4109]["cell_id"] == 4109

    # Cache hit: 0 additional calls
    locality_resolver.resolve_cells_localities(sample_cells, dataset_version="observed-fbb88d2a93b3")
    assert len(seen_coords) == 2

    # Provider outage on uncached cell degrades safely
    monkeypatch.setattr(locality_resolver, "fetch_or_load_boundaries", lambda **kw: [])
    monkeypatch.setattr(
        locality_resolver,
        "_query_reverse_geocoder",
        lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("Simulated timeout")),
    )
    out_fail = locality_resolver.resolve_cells_localities(
        [{"cell_id": 7777, "centroid_lat": 26.91, "centroid_lon": 75.78}],
        dataset_version="observed-fbb88d2a93b3",
    )
    assert out_fail[7777]["locality_name"] is None
    assert out_fail[7777]["locality_status"] == "unresolved"


def test_disallows_public_nominatim_override(monkeypatch):
    """Configuring public nominatim.openstreetmap.org via LOCALITY_GEOCODER_URL must be rejected."""
    import pytest
    import requests

    monkeypatch.setenv(locality_resolver.SELF_HOSTED_NOMINATIM_ENV, "https://nominatim.openstreetmap.org/reverse")
    with pytest.raises(ValueError, match="disallowed"):
        locality_resolver._query_reverse_geocoder(26.9566, 75.7628, requests.Session())


def test_cells_top_endpoint_exposes_honest_provider_statuses_and_survives_outage(tmp_path, monkeypatch):
    """Verify GET /cells/top exposes honest provider_reported/unresolved metadata and handles outages safely."""
    client = TestClient(server.app)
    resp = client.get("/cells/top?count=25")
    assert resp.status_code == 200
    cells = resp.json()["cells"]
    assert len(cells) == 25

    resolved_count = 0
    for c in cells:
        assert c["locality_status"] in ("boundary_verified", "provider_reported", "approximate", "unresolved")
        if c["locality_status"] == "provider_reported":
            assert c["locality_confidence"] == "medium"
            assert isinstance(c["locality_name"], str) and len(c["locality_name"]) > 0
            resolved_count += 1
        elif c["locality_status"] == "boundary_verified":
            assert c["locality_match_type"] == "boundary_polygon"
            resolved_count += 1
        elif c["locality_status"] == "unresolved":
            assert c["locality_name"] is None
    assert resolved_count >= 15

    # Outage resilience check
    monkeypatch.setattr(config, "LOCALITY_CACHE_PATH", tmp_path / "empty_cache.json")
    monkeypatch.setattr(locality_resolver, "fetch_or_load_boundaries", lambda **kw: [])
    monkeypatch.setattr(
        locality_resolver,
        "_query_reverse_geocoder",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("Offline")),
    )
    resp_offline = client.get("/cells/top?count=5")
    assert resp_offline.status_code == 200
    for c in resp_offline.json()["cells"]:
        assert c["locality_name"] is None
        assert c["locality_status"] == "unresolved"
