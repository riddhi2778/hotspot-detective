"use client";

import React, { useState } from "react";
import { ArrowLeft, Terminal, Server, Key, Database } from "lucide-react";
import { TelemetryCall } from "./LiveTelemetry";
import { TelemetrySummary, formatTelemetryModeBadge } from "../utils/metrics";

interface SettingsDashboardProps {
  calls: TelemetryCall[];
  telemetrySummary: TelemetrySummary;
  hasLiveApiKey?: boolean;
  totalCells?: number;
  datasetVersion?: string;
  dateRangeLabel?: string;
  onBackToDiagnostics: () => void;
}

export const SettingsDashboard: React.FC<SettingsDashboardProps> = ({
  calls,
  telemetrySummary,
  hasLiveApiKey = false,
  totalCells,
  datasetVersion,
  dateRangeLabel,
  onBackToDiagnostics,
}) => {
  const [filterRole, setFilterRole] = useState<string>("all");

  const isUnavailable = telemetrySummary.state === "unavailable";
  const totalCalls = telemetrySummary.totalLogged;
  const liveCallsCount = telemetrySummary.liveApiCalls;
  const emulatorCount = telemetrySummary.offlineEmulatorCalls;
  const fallbackCount = telemetrySummary.simulatedFallbackCalls;

  const filteredCalls = filterRole === "all"
    ? calls
    : calls.filter((c) => c.role?.toLowerCase().includes(filterRole.toLowerCase()));

  return (
    <div className="flex-1 flex flex-col overflow-y-auto bg-[#F7F6F3] text-[#16181D] select-none">
      {/* Top Banner / Breadcrumb */}
      <div className="border-b border-[#E4E2DC] bg-white px-6 py-3.5">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <button
              onClick={onBackToDiagnostics}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-[4px] bg-[#F7F6F3] hover:bg-[#F1EFEA] text-[#16181D] border border-[#E4E2DC] text-[12px] font-medium transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5 text-[#5B6068]" />
              <span>Back to diagnostics</span>
            </button>
            <div className="h-4 w-px bg-[#E4E2DC] hidden sm:block" />
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-[14px] font-semibold text-[#16181D]">
                  Meta AI Architecture & Telemetry
                </h1>
                <span
                  className={`text-[11px] font-mono px-2 py-0.5 rounded-[4px] border ${
                    isUnavailable
                      ? "text-[#991B1B] bg-[#FEF2F2] border-[#FECACA]"
                      : liveCallsCount > 0
                      ? "text-[#065F46] bg-[#ECFDF5] border-[#A7F3D0]"
                      : "text-[#5B6068] bg-[#F7F6F3] border-[#E4E2DC]"
                  }`}
                >
                  {isUnavailable
                    ? "Telemetry unavailable"
                    : liveCallsCount > 0
                    ? "Live API + audit telemetry"
                    : "Offline emulator / replay telemetry"}
                </span>
              </div>
              <p className="text-[12px] text-[#5B6068] mt-0.5">
                Runtime model telemetry, token consumption accounting, and system audit trail
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 text-[12px] text-[#5B6068]">
            <span className="bg-[#F7F6F3] border border-[#E4E2DC] px-2.5 py-1 rounded-[4px] font-mono text-[11px]">
              API: https://api.meta.ai/v1
            </span>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto w-full p-6 space-y-6">
        {isUnavailable && (
          <div className="bg-[#FEF2F2] border border-[#FECACA] rounded-[6px] p-3.5 text-[12px] text-[#991B1B]">
            <div className="font-semibold">Backend telemetry unavailable</div>
            <div className="text-[#5B6068] mt-0.5">
              {telemetrySummary.errorMessage ||
                "Unable to load GET /calls from backend. Call counts, API token totals, and costs are withheld instead of estimated."}
            </div>
          </div>
        )}

        {/* Row 1: KPI Telemetry Counters */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Calls logged (all history)
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              {isUnavailable ? "—" : totalCalls}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1 font-mono">
              {isUnavailable
                ? "Endpoint unreachable"
                : `${liveCallsCount} live · ${emulatorCount} emulator · ${fallbackCount} fallback`}
            </p>
          </div>

          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Actual Live API cost
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              {isUnavailable ? "—" : `$${telemetrySummary.liveCostUsd.toFixed(4)}`}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1">
              {isUnavailable
                ? "Telemetry unavailable"
                : liveCallsCount > 0
                ? "Billed live Meta API calls only"
                : "0 live calls logged ($0 billed)"}
            </p>
          </div>

          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Actual API tokens
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              {isUnavailable ? "—" : telemetrySummary.actualApiTokens.toLocaleString()}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1 font-mono">
              {isUnavailable
                ? "Telemetry unavailable"
                : `${telemetrySummary.actualApiInputTokens.toLocaleString()} in · ${telemetrySummary.actualApiOutputTokens.toLocaleString()} out`}
            </p>
          </div>

          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Estimated offline tokens
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              {isUnavailable ? "—" : telemetrySummary.estimatedOfflineTokens.toLocaleString()}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1">
              {isUnavailable ? "Telemetry unavailable" : "Emulator / fallback estimates"}
            </p>
          </div>
        </div>

        {/* Row 2: Split Columns */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left Column: System Architecture & Meta Models */}
          <div className="lg:col-span-5 space-y-4">
            {/* Model Architecture Card */}
            <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4 space-y-3">
              <div className="flex items-center gap-2 pb-2 border-b border-[#E4E2DC]">
                <Server className="w-4 h-4 text-[#5B6068]" />
                <h3 className="text-[14px] font-semibold text-[#16181D]">
                  Meta model gateway
                </h3>
              </div>

              <div className="space-y-2 text-[12px]">
                {/* Investigator Model */}
                <div className="p-3 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC] space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-[#16181D]">Lead investigator:</span>
                    <span className="font-mono font-medium text-[#16181D] bg-white px-2 py-0.5 rounded-[4px] border border-[#E4E2DC]">
                      muse-spark-1.3
                    </span>
                  </div>
                  <p className="text-[12px] text-[#5B6068]">
                    Drives investigation loop, proposes observational feature hypotheses, invokes matched-area tools, and constructs evidence-checked work cards.
                  </p>
                  <div className="flex items-center gap-2 text-[11px] text-[#8A8F98] font-mono">
                    <span>Temp: 0.2</span>
                    <span>·</span>
                    <span>Tools: hypothesis, matched_areas, submit</span>
                  </div>
                </div>

                {/* Critic Model */}
                <div className="p-3 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC] space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-[#16181D]">Critic / audit check:</span>
                    <span className="font-mono font-medium text-[#16181D] bg-white px-2 py-0.5 rounded-[4px] border border-[#E4E2DC]">
                      muse-wonder-1.0
                    </span>
                  </div>
                  <p className="text-[12px] text-[#5B6068]">
                    Model-based second opinion checking whether proposed claims cite statistical receipts. Offline runs use a local emulator — not an independent peer reviewer.
                  </p>
                  <div className="flex items-center gap-2 text-[11px] text-[#8A8F98] font-mono">
                    <span>Temp: 0.1</span>
                    <span>·</span>
                    <span>Role: model audit check (emulator offline)</span>
                  </div>
                </div>

                {/* API Auth & Security */}
                <div className="p-3 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC] space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-[#16181D] flex items-center gap-1.5">
                      <Key className="w-3.5 h-3.5 text-[#5B6068]" />
                      Authentication:
                    </span>
                    <span className="font-mono text-[11px] text-[#5B6068]">
                      {hasLiveApiKey
                        ? "MODEL_API_KEY configured (not proof of live call)"
                        : "Not configured (offline emulator only)"}
                    </span>
                  </div>
                  <p className="text-[12px] text-[#5B6068]">
                    Meta Model API key resides exclusively on the backend server; zero client exposure.
                  </p>
                </div>
              </div>
            </div>

            {/* Local Geospatial Compute Engine */}
            <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4 space-y-3">
              <div className="flex items-center gap-2 pb-2 border-b border-[#E4E2DC]">
                <Database className="w-4 h-4 text-[#5B6068]" />
                <h3 className="text-[14px] font-semibold text-[#16181D]">
                  Local geospatial compute engine
                </h3>
              </div>

              <div className="space-y-1.5 text-[12px]">
                <div className="flex items-center justify-between p-2 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC]">
                  <span className="text-[#5B6068]">Jaipur cells indexed:</span>
                  <span className="font-mono text-[#16181D] font-medium">
                    {(totalCells ?? 0) > 0 ? `${totalCells!.toLocaleString()} cells` : "Pending"}
                  </span>
                </div>
                <div className="flex items-center justify-between p-2 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC]">
                  <span className="text-[#5B6068]">Dataset version:</span>
                  <span className="font-mono text-[#16181D] font-medium">{datasetVersion || "N/A"}</span>
                </div>
                <div className="flex items-center justify-between p-2 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC]">
                  <span className="text-[#5B6068]">Thermal data source:</span>
                  <span className="font-mono text-[#16181D] font-medium">
                    Landsat 8/9 C2 L2 ({dateRangeLabel || "observed window"})
                  </span>
                </div>
                <div className="flex items-center justify-between p-2 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC]">
                  <span className="text-[#5B6068]">Statistical engine:</span>
                  <span className="font-mono text-[#16181D] font-medium">Spatial Ridge + 1,000-iter permutation + SMD</span>
                </div>
              </div>
            </div>

            {/* Audit Verification */}
            <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4 space-y-2">
              <div className="flex items-center gap-2 pb-2 border-b border-[#E4E2DC]">
                <Terminal className="w-4 h-4 text-[#5B6068]" />
                <h3 className="text-[14px] font-semibold text-[#16181D]">
                  Audit verification
                </h3>
              </div>
              <p className="text-[12px] text-[#5B6068]">
                Every logged call records timestamps, execution mode, dataset version, token accounting source (API vs. estimated offline), latency, fallback reasons, and tool names (full response payloads are not logged).
              </p>
              <div className="p-2.5 rounded-[4px] bg-[#FAF9F6] border border-[#E4E2DC] font-mono text-[11px] text-[#16181D]">
                <div className="text-[#8A8F98]"># PowerShell verification command:</div>
                <div className="text-[#16181D] font-semibold mt-0.5">Get-Content logs\calls.jsonl -Tail 5</div>
              </div>
            </div>
          </div>

          {/* Right Column: Live Model Invocations Stream */}
          <div className="lg:col-span-7 bg-white border border-[#E4E2DC] rounded-[6px] p-4 flex flex-col h-[740px]">
            <div className="flex items-center justify-between pb-2 border-b border-[#E4E2DC] mb-3 shrink-0">
              <div className="flex items-center gap-3">
                <h3 className="text-[14px] font-semibold text-[#16181D]">
                  Model invocations stream
                </h3>
                <div className="flex items-center gap-1 text-[11px]">
                  <button
                    onClick={() => setFilterRole("all")}
                    className={`px-2 py-0.5 rounded-[3px] border ${
                      filterRole === "all" ? "bg-[#16181D] text-white border-[#16181D]" : "bg-[#F7F6F3] text-[#5B6068] border-[#E4E2DC]"
                    }`}
                  >
                    All
                  </button>
                  <button
                    onClick={() => setFilterRole("cause")}
                    className={`px-2 py-0.5 rounded-[3px] border ${
                      filterRole === "cause" ? "bg-[#16181D] text-white border-[#16181D]" : "bg-[#F7F6F3] text-[#5B6068] border-[#E4E2DC]"
                    }`}
                  >
                    Causes
                  </button>
                  <button
                    onClick={() => setFilterRole("critic")}
                    className={`px-2 py-0.5 rounded-[3px] border ${
                      filterRole === "critic" ? "bg-[#16181D] text-white border-[#16181D]" : "bg-[#F7F6F3] text-[#5B6068] border-[#E4E2DC]"
                    }`}
                  >
                    Critic
                  </button>
                </div>
              </div>
              <span className="text-[11px] font-mono text-[#5B6068] bg-[#F7F6F3] px-2 py-0.5 rounded-[4px] border border-[#E4E2DC]">
                {isUnavailable ? "Unavailable" : `Showing latest ${filteredCalls.length} of ${totalCalls}`}
              </span>
            </div>

            <div className="flex-1 overflow-y-auto space-y-2 pr-1">
              {isUnavailable ? (
                <div className="h-full flex flex-col items-center justify-center p-8 text-center text-[#991B1B] space-y-2">
                  <Terminal className="w-6 h-6 text-[#991B1B]" />
                  <p className="text-[12px] font-medium">Telemetry unavailable — unable to fetch GET /calls.</p>
                </div>
              ) : filteredCalls.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center p-8 text-center text-[#8A8F98] space-y-2">
                  <Terminal className="w-6 h-6 text-[#8A8F98]" />
                  <p className="text-[12px]">No model calls match this filter.</p>
                </div>
              ) : (
                filteredCalls.map((c, i) => {
                  const isLiveCall = c.execution_mode === "live_api" && c.is_live_api === true;
                  const modeBadge = formatTelemetryModeBadge(c.execution_mode, c.is_live_api);
                  const isActualUsage = isLiveCall && c.token_source === "api_usage";

                  return (
                    <div
                      key={c.call_id || i}
                      className="p-3 rounded-[4px] bg-[#FAF9F6] border border-[#E4E2DC] hover:border-[#8A8F98] transition-colors space-y-1.5 text-[12px]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono text-[11px] font-medium text-[#16181D] bg-white px-2 py-0.5 rounded-[3px] border border-[#E4E2DC]">
                            {c.model}
                          </span>
                          <span
                            className={`font-mono text-[10px] px-1.5 py-0.5 rounded-[3px] border ${
                              isLiveCall
                                ? "text-[#065F46] bg-[#ECFDF5] border-[#A7F3D0]"
                                : c.execution_mode === "simulated_fallback"
                                ? "text-[#9A3412] bg-[#FFF7ED] border-[#FDBA74]"
                                : "text-[#5B6068] bg-[#F7F6F3] border-[#E4E2DC]"
                            }`}
                          >
                            {modeBadge}
                          </span>
                          <span className="text-[#5B6068]">
                            Role: <span className="text-[#16181D] font-medium">{c.role}</span>
                          </span>
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px] text-[#8A8F98] shrink-0">
                          <span>
                            {isLiveCall
                              ? `${Math.round(c.latency_ms)} ms (live)`
                              : `Offline (${Math.round(c.latency_ms)} ms local)`}
                          </span>
                          <span className="text-[#16181D] font-medium">
                            {isLiveCall ? `$${(c.cost_usd || 0).toFixed(4)}` : "$0.0000 (offline)"}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center justify-between text-[11px] text-[#5B6068] bg-white p-2 rounded-[3px] border border-[#E4E2DC] font-mono flex-wrap gap-2">
                        <span className="text-[#8A8F98]">
                          {isActualUsage ? "Actual API tokens:" : "Estimated offline:"}
                        </span>
                        <span>
                          Prompt: <strong className="text-[#16181D]">{c.input_tokens}</strong> tok
                        </span>
                        <span>
                          Output: <strong className="text-[#16181D]">{c.output_tokens}</strong> tok
                        </span>
                        <span>
                          Total: <strong className="text-[#16181D]">{c.total_tokens}</strong> tok
                        </span>
                        {c.dataset_version && (
                          <span className="text-[#8A8F98]">ds: {c.dataset_version}</span>
                        )}
                      </div>

                      {c.fallback_reason && (
                        <div className="text-[11px] text-[#9A3412] bg-[#FFF7ED] border border-[#FDBA74] px-2 py-1 rounded-[3px]">
                          Fallback reason: {c.fallback_reason}
                        </div>
                      )}

                      {c.tool_names && c.tool_names.length > 0 && (
                        <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
                          <span className="text-[11px] text-[#8A8F98]">
                            Tools:
                          </span>
                          {c.tool_names.map((t, idx) => (
                            <span
                              key={idx}
                              className="font-mono text-[10px] text-[#5B6068] bg-white px-1.5 py-0.2 rounded-[3px] border border-[#E4E2DC]"
                            >
                              {t}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
