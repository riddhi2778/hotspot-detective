import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import ts from "typescript";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

// Compile frontend/utils/metrics.ts in-memory using TypeScript compiler
const metricsPath = path.resolve(process.cwd(), "utils", "metrics.ts");
const metricsSource = fs.readFileSync(metricsPath, "utf8");
const transpiled = ts.transpileModule(metricsSource, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
});
const mod = { exports: {} };
const fn = new Function("exports", "module", transpiled.outputText);
fn(mod.exports, mod);
const metrics = mod.exports;

test("map layer colors reflect exact selected variable (heat, people, tree_frac)", () => {
  const sampleCell = {
    cell_id: 4220,
    centroid_lat: 26.95,
    centroid_lon: 75.76,
    observed_lst_c: 49.4,
    baseline_lst_c: 46.0,
    residual_excess_lst_c: 3.4,
    city_median_lst_c: 45.6,
    excess_over_median_c: 3.84,
    excess_lst_c: 3.84,
    population: 1072,
    tree_frac: 0.0,
    priority_rank: 1,
  };
  const forestedCell = {
    ...sampleCell,
    excess_over_median_c: 0.2,
    excess_lst_c: 0.2,
    tree_frac: 0.42,
    population: 120,
  };

  assert.equal(metrics.getLayerMetricValue(sampleCell, "heat"), 3.84);
  assert.equal(metrics.getLayerMetricValue(sampleCell, "people"), 1072);
  assert.equal(metrics.getLayerMetricValue(sampleCell, "tree"), 0.0);

  // Tree cover uses green canopy ramp on tree_frac, NOT temperature residual
  assert.notEqual(
    metrics.getLayerColor("tree", metrics.getLayerMetricValue(forestedCell, "tree")),
    metrics.getLayerColor("tree", metrics.getLayerMetricValue(sampleCell, "tree"))
  );
  assert.equal(metrics.getLayerColor("tree", 0.42), "#1B5E2D");
  assert.equal(metrics.getLayerColor("tree", 0.0), "#EFECE4");
  assert.equal(metrics.getLayerColor("tree", null), "#D4D4D8");
  assert.match(metrics.formatLayerTooltip("Cell #4220", forestedCell, "tree"), /42\.0% tree canopy/);
  assert.match(metrics.formatLayerTooltip("Cell #4220", { ...forestedCell, tree_frac: null }, "tree"), /unavailable/);
  assert.match(metrics.formatLayerTooltip("Cell #4220", sampleCell, "people"), /1,072 estimated population \(WorldPop 2020\)/);
  assert.equal(metrics.LAYER_RAMPS.people.legendTitle, "Estimated population (WorldPop 2020) per 300 m cell");
});

test("model residual and study-area median excess calculations never mix", () => {
  assert.equal(metrics.computeModelResidual(49.43, 46.02), 3.41);
  assert.equal(metrics.computeMedianExcess(49.43, 45.60), 3.83);
  assert.equal(metrics.computeMedianExcess(44.10, 45.60), -1.50);
  assert.equal(metrics.computeMedianExcess(49.43, null), null);
});

test("missing feature values render Data unavailable instead of 0.0 while preserving genuine 0.0", () => {
  const realZero = metrics.formatFeatureStat({ value: 0.0, percentile: 15.4 }, 100, "%", 1);
  assert.equal(realZero.hasData, true);
  assert.equal(realZero.valStr, "0.0%");
  assert.equal(realZero.pctText, "15.4th");

  const missing = metrics.formatFeatureStat(undefined, 100, "%", 1);
  assert.equal(missing.hasData, false);
  assert.equal(missing.valStr, "Data unavailable");
  assert.equal(missing.pct, null);
  assert.equal(missing.pctText, "—");

  assert.equal(metrics.formatNullableTempDiff(null), "—");
  assert.equal(metrics.formatNullablePValue(null), "—");
});

test("trace version & cell_id validation prevents stale or mismatched evidence display", () => {
  const validTrace = { cell_id: 4220, dataset_version: "observed-fbb88d2a93b3" };
  assert.equal(metrics.isTraceValidForCell(validTrace, 4220, "observed-fbb88d2a93b3"), true);
  assert.equal(metrics.isTraceValidForCell(validTrace, 4109, "observed-fbb88d2a93b3"), false);
  assert.equal(metrics.isTraceValidForCell(validTrace, 4220, "observed-different"), false);
  assert.equal(metrics.isTraceValidForCell({ cell_id: 4220 }, 4220, "observed-fbb88d2a93b3"), false);
});

test("partitionHypotheses keeps supported, rejected, and not_testable cleanly separate", () => {
  const timeline = [
    { type: "hypothesis_test", feature: "tree_frac", status: "supported", effect_c: 2.58, p_value: 0.001 },
    { type: "hypothesis_test", feature: "bare_frac", status: "rejected", effect_c: 0.0, p_value: 0.997 },
    { type: "hypothesis_test", feature: "dist_water_m", status: "not_testable", effect_c: null, p_value: null, reason: "Exogenous control" },
  ];
  const { testable, notTestable } = metrics.partitionHypotheses(timeline, {});
  assert.equal(testable.length, 2);
  assert.equal(notTestable.length, 1);
  assert.equal(notTestable[0].feature, "dist_water_m");
  assert.equal(notTestable[0].effect_c, null);
});

test("sortHotspots distinguishes priority score order vs heat-only reordering of 25 cells", () => {
  const sample = [
    { cell_id: 1, priority_rank: 1, priority_score: 4000, excess_over_median_c: 2.0, population: 2000 },
    { cell_id: 2, priority_rank: 2, priority_score: 3000, excess_over_median_c: 5.0, population: 600 },
  ];
  const byPeople = metrics.sortHotspots(sample, "people");
  assert.equal(byPeople[0].cell_id, 1);
  const byHeat = metrics.sortHotspots(sample, "heat");
  assert.equal(byHeat[0].cell_id, 2);
});

test("isFullGridVersionValid requires both versions present and identical", () => {
  assert.equal(
    metrics.isFullGridVersionValid(11312, "observed-fbb88d2a93b3", "observed-fbb88d2a93b3"),
    true
  );
  assert.equal(
    metrics.isFullGridVersionValid(0, "observed-fbb88d2a93b3", "observed-fbb88d2a93b3"),
    false
  );
  assert.equal(
    metrics.isFullGridVersionValid(11312, "", "observed-fbb88d2a93b3"),
    false
  );
  assert.equal(
    metrics.isFullGridVersionValid(11312, "observed-fbb88d2a93b3", ""),
    false
  );
  assert.equal(
    metrics.isFullGridVersionValid(11312, null, undefined),
    false
  );
  assert.equal(
    metrics.isFullGridVersionValid(11312, "observed-fbb88d2a93b3", "observed-stale"),
    false
  );
});

test("resolveWorkCardExcess preserves missing excess as unavailable and never substitutes Ridge residual", () => {
  assert.equal(metrics.resolveWorkCardExcess({ city_median_excess_heat: null }), null);
  assert.equal(metrics.resolveWorkCardExcess({}), null);
  // Part 5 1C: must NEVER substitute Ridge model residual for study-area median excess
  assert.equal(metrics.resolveWorkCardExcess({ residual_excess_heat: 3.41 }), null);
  assert.equal(metrics.formatWorkCardExcess(metrics.resolveWorkCardExcess({ residual_excess_heat: 3.41 })), "Data unavailable");
  assert.equal(metrics.formatWorkCardExcess(null), "Data unavailable");
  assert.equal(metrics.formatWorkCardExcess(0), "+0.00°C");
  assert.equal(metrics.resolveWorkCardExcess({ city_median_excess_heat: 3.15 }), 3.15);
  assert.equal(metrics.formatWorkCardExcess(3.15), "+3.15°C");
});

test("resolveApiBaseUrl uses same-origin on public deployments and backend port in local Next dev", () => {
  assert.equal(metrics.resolveApiBaseUrl("https://api.example.com/", null), "https://api.example.com");
  assert.equal(metrics.resolveApiBaseUrl("", { protocol: "https:", hostname: "hotspot.example.org", port: "" }), "");
  assert.equal(metrics.resolveApiBaseUrl("", { protocol: "http:", hostname: "127.0.0.1", port: "8000" }), "");
  assert.equal(metrics.resolveApiBaseUrl("", { protocol: "http:", hostname: "localhost", port: "3000" }), "http://localhost:8000");
  assert.equal(metrics.resolveApiBaseUrl("", { protocol: "http:", hostname: "127.0.0.1", port: "3000" }), "http://127.0.0.1:8000");
});

test("validateCompletedInvestigationStream enforces complete event, matching cell/version, and validated work card", () => {
  const validStream = {
    cellId: 4220,
    expectedDatasetVersion: "observed-fbb88d2a93b3",
    completePayload: {
      cell_id: 4220,
      status: "investigation_complete",
      dataset_version: "observed-fbb88d2a93b3",
      evidence_validated: true,
    },
    workCardPayload: {
      cell_id: 4220,
      evidence_validated: true,
    },
  };
  assert.equal(metrics.validateCompletedInvestigationStream(validStream).valid, true);

  // Incomplete / truncated SSE stream (no complete event even after evidence received)
  assert.equal(
    metrics.validateCompletedInvestigationStream({ ...validStream, completePayload: null }).valid,
    false
  );
  // Mismatched cell_id
  assert.equal(
    metrics.validateCompletedInvestigationStream({
      ...validStream,
      completePayload: { ...validStream.completePayload, cell_id: 4109 },
    }).valid,
    false
  );
  // Mismatched dataset_version
  const verFail = metrics.validateCompletedInvestigationStream({
    ...validStream,
    completePayload: { ...validStream.completePayload, dataset_version: "observed-stale" },
  });
  assert.equal(verFail.valid, false);
  assert.equal(verFail.isVersionMismatch, true);
  // Missing or unvalidated work card
  assert.equal(
    metrics.validateCompletedInvestigationStream({ ...validStream, workCardPayload: null }).valid,
    false
  );
  assert.equal(
    metrics.validateCompletedInvestigationStream({
      ...validStream,
      workCardPayload: { cell_id: 4220, evidence_validated: false },
    }).valid,
    false
  );
});

test("getDashboardModeLabel never falls back to Offline Emulator when no completed run exists", () => {
  assert.equal(
    metrics.getDashboardModeLabel({
      useLiveAgent: true,
      isStreaming: false,
      activeTrace: null,
      traceStatusState: "ready",
    }),
    "No completed run"
  );
  assert.equal(
    metrics.getDashboardModeLabel({
      useLiveAgent: true,
      isStreaming: false,
      activeTrace: null,
      traceStatusState: "error",
    }),
    "Investigation unavailable"
  );
  assert.equal(
    metrics.getDashboardModeLabel({
      useLiveAgent: false,
      isStreaming: false,
      activeTrace: null,
      traceStatusState: "unavailable",
    }),
    "Investigation unavailable"
  );
  assert.equal(
    metrics.getDashboardModeLabel({
      useLiveAgent: true,
      isStreaming: true,
      activeTrace: null,
      traceStatusState: "loading",
    }),
    "Running Agent…"
  );
});

test("execution-mode labels and replay origin preserve honest live/emulator/fallback/skipped states", () => {
  assert.equal(metrics.formatExecutionModeDisplay("live_api", false), "Live API");
  assert.equal(metrics.formatExecutionModeDisplay("offline_emulator", false), "Offline Emulator");
  assert.equal(metrics.formatExecutionModeDisplay("simulated_fallback", false), "Simulated Fallback");
  assert.equal(metrics.formatExecutionModeDisplay("skipped", false), "Skipped");
  assert.equal(
    metrics.formatExecutionModeDisplay("offline_emulator", true, "offline_emulator"),
    "Saved Replay (origin: Offline Emulator)"
  );
  assert.equal(
    metrics.formatExecutionModeDisplay("saved_replay", true, "live_api"),
    "Saved Replay (origin: Live API)"
  );
  assert.equal(
    metrics.formatExecutionModeDisplay("saved_replay", true, null),
    "Saved Replay (origin unrecorded)"
  );

  // Telemetry badge must never promote non-live calls to Live API
  assert.equal(metrics.formatTelemetryModeBadge("live_api", true), "Live API");
  assert.equal(metrics.formatTelemetryModeBadge("live_api", false), "Legacy / Unverified");
  assert.equal(metrics.formatTelemetryModeBadge("offline_emulator", false), "Offline Emulator");
  assert.equal(metrics.formatTelemetryModeBadge("simulated_fallback", false), "Simulated Fallback");
  assert.equal(metrics.formatTelemetryModeBadge("skipped", false), "Skipped");
});

test("Part 4 active frontend sources contain no misleading causal, critic, or telemetry claims", () => {
  const root = process.cwd();
  const activeFiles = [
    path.join(root, "app", "page.tsx"),
    path.join(root, "components", "Header.tsx"),
    path.join(root, "components", "RunStrip.tsx"),
    path.join(root, "components", "ModelCallsRail.tsx"),
    path.join(root, "components", "SettingsDashboard.tsx"),
    path.join(root, "components", "WorkCardView.tsx"),
    path.join(root, "components", "DetailPane.tsx"),
    path.join(root, "components", "InvestigationTimeline.tsx"),
    path.join(root, "components", "RankedHotspots.tsx"),
    path.join(root, "components", "MapPane.tsx"),
    path.join(root, "utils", "featureLabels.ts"),
    path.join(root, "utils", "metrics.ts"),
  ];
  const forbidden = [
    "Verified Cause",
    "Confirmed Cause",
    "Validated for Municipal Intervention",
    "Validated for municipal intervention",
    "Estimated Cooling",
    "Guaranteed Cooling",
    "Independent scientific peer reviewer",
    "Live monitoring active",
    "exact timestamps, tokens, and response payloads",
    "Prioritized first",
    "hasLiveApiKey ? \"Live API\"",
    "hasLiveApiKey ? \"Live Meta API\"",
    "Lawn cover",
    "Urban Green Lawn",
    "Bare/paved ground",
    "Exposed Bare & Paved",
    "Heat × people",
    "< 250 residents",
    ">Residents<",
    "Concrete & Built-up",
    "Impervious concrete",
    "Built-up density",
  ];
  for (const file of activeFiles) {
    const text = fs.readFileSync(file, "utf8");
    for (const pat of forbidden) {
      assert.equal(
        text.includes(pat),
        false,
        `Forbidden Part 4 phrase '${pat}' found in ${path.basename(file)}`
      );
    }
  }
});

test("formatCellLocalityDisplay distinguishes boundary_verified, provider_reported, approximate, and unresolved without static gazetteer fallback", () => {
  const boundaryVerified = metrics.formatCellLocalityDisplay({
    cell_id: 100,
    locality_name: "Bani Park",
    locality_status: "boundary_verified",
    locality_match_type: "boundary_polygon",
    locality_source: "OpenStreetMap Overpass Boundaries",
    locality_confidence: "high",
  });
  assert.equal(boundaryVerified.primaryLabel, "Bani Park");
  assert.equal(boundaryVerified.secondaryLabel, "Cell #100");
  assert.equal(boundaryVerified.isBoundaryVerified, true);
  assert.match(boundaryVerified.badgeText, /Boundary-confirmed locality \(high\)/);

  const provider1 = metrics.formatCellLocalityDisplay({
    cell_id: 4220,
    locality_name: "Vidyadhar Nagar",
    locality_status: "provider_reported",
    locality_match_type: "reverse_geocode_locality",
    locality_source: "OpenStreetMap / Komoot Photon (reverse)",
    locality_confidence: "medium",
  });
  const provider2 = metrics.formatCellLocalityDisplay({
    cell_id: 4109,
    locality_name: "Vidyadhar Nagar",
    locality_status: "provider_reported",
    locality_match_type: "reverse_geocode_locality",
    locality_source: "OpenStreetMap / Komoot Photon (reverse)",
    locality_confidence: "medium",
  });
  assert.equal(provider1.primaryLabel, "Vidyadhar Nagar");
  assert.equal(provider1.secondaryLabel, "Cell #4220");
  assert.equal(provider2.secondaryLabel, "Cell #4109");
  assert.equal(provider1.isBoundaryVerified, false);
  assert.match(provider1.badgeText, /Provider-reported locality \(medium\)/);

  const approx = metrics.formatCellLocalityDisplay({
    cell_id: 9001,
    locality_name: "Sanganer",
    locality_status: "approximate",
    locality_confidence: "low",
  });
  assert.equal(approx.primaryLabel, "Sanganer (approx.)");
  assert.equal(approx.secondaryLabel, "Cell #9001");
  assert.equal(approx.isApproximate, true);

  const unresolved = metrics.formatCellLocalityDisplay({
    cell_id: 9999,
    locality_name: null,
    locality_status: "unresolved",
  });
  assert.equal(unresolved.primaryLabel, "Cell #9999");
  assert.equal(unresolved.secondaryLabel, "Locality unavailable");
  assert.equal(unresolved.hasLocality, false);

  // Confirm active frontend components/pages do not import jaipur_gazetteer.json
  const root = process.cwd();
  for (const rel of [
    "app/page.tsx",
    "components/RankedHotspots.tsx",
    "components/MapPane.tsx",
    "components/DetailPane.tsx",
    "utils/metrics.ts",
  ]) {
    const content = fs.readFileSync(path.join(root, rel), "utf8");
    assert.equal(content.includes("jaipur_gazetteer"), false, `${rel} must not reference jaipur_gazetteer`);
  }
});

test("Web Mercator projection aligns slippy tiles, 300 m cells, scale bar, and intermediate ramps", () => {
  const bounds = [75.6498, 26.74965, 75.954, 27.05199];
  const mb = metrics.getMercatorBounds(bounds);
  const fitScale = metrics.getFitWorldPxPerUnit(800, 400, bounds);
  const zoom4 = fitScale * 4;

  // Test Vidyadhar Nagar Cell #4220 coordinate alignment against exact tile pixel coordinates
  const lon = 75.762805;
  const lat = 26.956638;
  const screenPt = metrics.projectMercatorToScreen(lon, lat, mb.cx, mb.cy, zoom4, 800, 400);
  const cov = metrics.computeTileCoverage(mb.cx, mb.cy, zoom4, 800, 400);
  const n = Math.pow(2, cov.z);
  const mx = metrics.lonToMercX(lon);
  const my = metrics.latToMercY(lat);
  const tx = Math.floor(mx * n);
  const ty = Math.floor(my * n);
  const matchingTile = cov.tiles.find((t) => t.x === tx && t.y === ty);
  assert.ok(matchingTile, "Target coordinate tile must be present in tile coverage");

  const expectedX = matchingTile.left + (mx * n - tx) * matchingTile.size;
  const expectedY = matchingTile.top + (my * n - ty) * matchingTile.size;
  assert.ok(Math.abs(screenPt.x - expectedX) < 1e-6);
  assert.ok(Math.abs(screenPt.y - expectedY) < 1e-6);

  // Metric scale bar shrinks ground distance cleanly when zooming in
  const sb1 = metrics.computeScaleBar(fitScale, 26.9);
  const sb8 = metrics.computeScaleBar(fitScale * 8, 26.9);
  assert.ok(sb1.meters > sb8.meters);
  assert.match(sb1.label, /km$/);
  assert.match(sb8.label, /m$/);

  // Intermediate heat colors distinguish steps within cream -> amber -> orange -> burnt-orange
  assert.equal(metrics.getLayerColor("heat", -0.4), "#DDE6EE");
  assert.equal(metrics.getLayerColor("heat", 0.2), "#F5E9C8");
  assert.equal(metrics.getLayerColor("heat", 0.7), "#F6DC9D");
  assert.equal(metrics.getLayerColor("heat", 1.2), "#F8C95C");
  assert.equal(metrics.getLayerColor("heat", 2.5), "#EE8F2A");
  assert.equal(metrics.getLayerColor("heat", 3.5), "#C4521A");
  assert.equal(metrics.getLayerColor("heat", 4.1), "#7A2410");

  // Verify MapPane uses Esri + OSM attribution, avoids CARTO API-keyed URLs, and removes dashed bounding box
  const mapSource = fs.readFileSync(path.join(process.cwd(), "components", "MapPane.tsx"), "utf8");
  assert.equal(mapSource.includes("OpenStreetMap contributors"), true);
  assert.equal(mapSource.includes("Esri"), true);
  assert.equal(mapSource.includes("cartocdn.com"), false);
  assert.equal(mapSource.includes("strokeDasharray"), false);
  assert.equal(mapSource.includes("fit-full-study-area"), true);
});

test("Landscape City Focus frames wide Jaipur heatmap without distortion and stays responsive", () => {
  const bounds = [75.6498, 26.74965, 75.954, 27.05199];
  const wideCam = metrics.getCityFocusCamera(802, 400, bounds);
  assert.ok(wideCam.zoom >= 1.8 && wideCam.zoom <= 2.3, `Expected ~2x landscape city zoom, got ${wideCam.zoom}`);

  const fitScale = metrics.getFitWorldPxPerUnit(802, 400, bounds, 36, 22);
  const worldPx = fitScale * wideCam.zoom;
  const mb = metrics.getMercatorBounds(bounds);
  const gridPixelWidth = mb.spanX * worldPx;
  assert.ok(gridPixelWidth >= 560 && gridPixelWidth <= 790, `Expected grid width >=560px in 802px panel, got ${gridPixelWidth}`);

  // Equal X/Y Web Mercator scale check (a square 0.01 deg Mercator span remains aspect 1:1)
  const p0 = metrics.projectMercatorToScreen(75.76, 26.95, wideCam.centerX, wideCam.centerY, worldPx, 802, 400);
  const pX = metrics.projectMercatorToScreen(75.77, 26.95, wideCam.centerX, wideCam.centerY, worldPx, 802, 400);
  const dxMerc = metrics.lonToMercX(75.77) - metrics.lonToMercX(75.76);
  assert.ok(Math.abs((pX.x - p0.x) / dxMerc - worldPx) < 1e-6);

  // All key hotspot extremes (Lalarpura west, Bais Godam east, Vishwakarma north, Shyam Nagar south) fit inside 802x400
  for (const [lon, lat] of [
    [75.7111, 26.9109],
    [75.7987, 26.8969],
    [75.7903, 26.9944],
    [75.7533, 26.8944],
  ]) {
    const pt = metrics.projectMercatorToScreen(lon, lat, wideCam.centerX, wideCam.centerY, worldPx, 802, 400);
    assert.ok(pt.x > 40 && pt.x < 760 && pt.y > 40 && pt.y < 360, `Expected hotspot (${lon}, ${lat}) inside frame, got (${pt.x}, ${pt.y})`);
  }

  // Narrower 386x400 container automatically scales back cleanly without overflowing horizontally
  const narrowCam = metrics.getCityFocusCamera(386, 400, bounds);
  const narrowFit = metrics.getFitWorldPxPerUnit(386, 400, bounds, 36, 22);
  const narrowWest = metrics.projectMercatorToScreen(75.65, 26.93, narrowCam.centerX, narrowCam.centerY, narrowFit * narrowCam.zoom, 386, 400);
  const narrowEast = metrics.projectMercatorToScreen(75.954, 26.93, narrowCam.centerX, narrowCam.centerY, narrowFit * narrowCam.zoom, 386, 400);
  assert.ok(narrowWest.x >= 10 && narrowEast.x <= 376, `Expected narrow city focus to remain inside 386px width: ${narrowWest.x}..${narrowEast.x}`);
});

