"use client";

import React, { useState } from "react";
import { ChevronRight, ChevronLeft } from "lucide-react";
import { TelemetryCall } from "./LiveTelemetry";
import { TelemetrySummary, formatTelemetryModeBadge } from "../utils/metrics";

interface ModelCallsRailProps {
  calls: TelemetryCall[];
  telemetrySummary: TelemetrySummary;
  onViewAllSettings: () => void;
  isStreaming?: boolean;
  modeLabel?: string;
}

export const ModelCallsRail: React.FC<ModelCallsRailProps> = ({
  calls,
  telemetrySummary,
  onViewAllSettings,
  isStreaming = false,
  modeLabel,
}) => {
  const [isCollapsed, setIsCollapsed] = useState<boolean>(false);

  const isUnavailable = telemetrySummary.state === "unavailable";
  const displayCalls = calls;
  const totalCallsCount = telemetrySummary.totalLogged;
  const liveCallsCount = telemetrySummary.liveApiCalls;
  const offlineCallsCount =
    telemetrySummary.offlineEmulatorCalls + telemetrySummary.simulatedFallbackCalls;

  if (isCollapsed) {
    return (
      <div className="w-[36px] bg-white border-l border-[#E4E2DC] flex flex-col items-center py-3 select-none">
        <button
          type="button"
          onClick={() => setIsCollapsed(false)}
          className="p-1 hover:bg-[#F1EFEA] rounded text-[#5B6068] transition-colors"
          title="Expand Model Calls Rail"
        >
          <ChevronLeft className="w-4 h-4" />
        </button>
        <span className="text-[12px] font-semibold text-[#8A8F98] transform -rotate-90 mt-16 whitespace-nowrap">
          Model calls ({totalCallsCount})
        </span>
      </div>
    );
  }

  return (
    <aside className="w-[280px] bg-white border-l border-[#E4E2DC] flex flex-col h-full shrink-0 select-none">
      {/* Header */}
      <div className="p-3 border-b border-[#E4E2DC] flex items-center justify-between">
        <div>
          <div className="text-[14px] font-semibold text-[#16181D]">
            Model calls
          </div>
          <div className={`text-[12px] ${isUnavailable ? "text-[#991B1B]" : "text-[#8A8F98]"}`}>
            {isUnavailable
              ? "Telemetry unavailable"
              : isStreaming
              ? "Agent run in progress…"
              : modeLabel || "Telemetry audit log"}
          </div>
        </div>

        <button
          type="button"
          onClick={() => setIsCollapsed(true)}
          className="p-1 hover:bg-[#F1EFEA] rounded text-[#8A8F98] hover:text-[#16181D] transition-colors"
          title="Collapse rail"
        >
          <ChevronRight className="w-4 h-4" />
        </button>
      </div>

      {/* List */}
      <div className="flex-1 overflow-y-auto divide-y divide-[#E4E2DC]/50 p-1">
        {isUnavailable ? (
          <div className="p-4 text-center text-[12px] text-[#991B1B] space-y-1">
            <div className="font-medium">Telemetry unavailable</div>
            <div className="text-[11px] text-[#5B6068]">
              {telemetrySummary.errorMessage || "Unable to fetch backend /calls endpoint."}
            </div>
          </div>
        ) : displayCalls.length === 0 ? (
          <div className="p-4 text-center text-[12px] text-[#8A8F98]">
            No model invocations logged yet.
          </div>
        ) : (
          displayCalls.map((c, idx) => {
            const modelName = c.model?.includes("wonder") ? "Muse Wonder" : "Muse Spark 1.3";
            const isLiveCall = c.execution_mode === "live_api" && c.is_live_api === true;
            const modeBadge = formatTelemetryModeBadge(c.execution_mode, c.is_live_api);
            const latencyLabel = isLiveCall ? `${(c.latency_ms / 1000).toFixed(1)} s` : "offline";
            const tokenUnit = isLiveCall && c.token_source === "api_usage" ? "API tok" : "est. tok";

            return (
              <div
                key={c.call_id || idx}
                className="p-2.5 hover:bg-[#F1EFEA]/60 rounded transition-colors text-[12px]"
              >
                <div className="flex items-center justify-between font-medium gap-1">
                  <span className="text-[#16181D] truncate">{modelName}</span>
                  <span
                    className={`font-mono text-[10px] px-1.5 py-0.5 rounded border shrink-0 ${
                      isLiveCall
                        ? "bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]"
                        : c.execution_mode === "simulated_fallback"
                        ? "bg-[#FFF7ED] border-[#FDBA74] text-[#9A3412]"
                        : "bg-[#F7F6F3] border-[#E4E2DC] text-[#5B6068]"
                    }`}
                  >
                    {modeBadge}
                  </span>
                </div>
                <div className="flex items-center justify-between text-[#5B6068] mt-0.5">
                  <span className="truncate pr-1">{c.role}</span>
                  <span className="font-mono text-[#8A8F98] shrink-0">
                    {(c.total_tokens || 0).toLocaleString()} {tokenUnit} · {latencyLabel}
                  </span>
                </div>
                {c.fallback_reason && (
                  <div className="text-[10px] text-[#9A3412] truncate mt-0.5" title={c.fallback_reason}>
                    Fallback: {c.fallback_reason}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Totals Footer */}
      <div className="p-3 border-t border-[#E4E2DC] bg-[#FAF9F6] space-y-2 text-[12px]">
        {isUnavailable ? (
          <div className="text-[11px] text-[#991B1B] font-medium">
            Totals unavailable while /calls is unreachable.
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between font-medium text-[#16181D]">
              <span>Total: {totalCallsCount} logged</span>
              <span className="font-mono text-[11px] text-[#5B6068]">
                ${telemetrySummary.liveCostUsd.toFixed(4)} live
              </span>
            </div>
            <div className="flex items-center justify-between text-[#8A8F98] font-mono text-[11px]">
              <span>{liveCallsCount} live · {offlineCallsCount} offline</span>
              <span>
                {telemetrySummary.actualApiTokens.toLocaleString()} API /{" "}
                {telemetrySummary.estimatedOfflineTokens.toLocaleString()} est.
              </span>
            </div>
          </>
        )}

        <div className="pt-1 border-t border-[#E4E2DC]/60">
          <button
            type="button"
            onClick={onViewAllSettings}
            className="text-[12px] font-medium text-[#B54708] hover:underline cursor-pointer block"
          >
            {isUnavailable ? "View telemetry & settings" : `View all ${totalCallsCount}`}
          </button>
        </div>
      </div>
    </aside>
  );
};

