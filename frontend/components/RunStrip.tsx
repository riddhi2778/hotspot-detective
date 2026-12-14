"use client";

import React from "react";

interface RunStripProps {
  cellsCount?: number;
  callsCount?: number;
  liveCallsCount?: number;
  offlineEmulatorCalls?: number;
  simulatedFallbackCalls?: number;
  telemetryState?: "loading" | "ready" | "unavailable";
  datasetVersion?: string;
  modeLabel?: string;
}

export const RunStrip: React.FC<RunStripProps> = ({
  cellsCount = 0,
  callsCount = 0,
  liveCallsCount = 0,
  offlineEmulatorCalls = 0,
  simulatedFallbackCalls = 0,
  telemetryState = "ready",
  datasetVersion,
  modeLabel = "Saved Replay",
}) => {
  return (
    <div className="bg-[#FFFFFF] border-b border-[#E4E2DC] px-4 py-1.5 flex items-center justify-between text-[12px] text-[#5B6068] shrink-0">
      <div className="flex items-center gap-2">
        <span>{cellsCount} priority cells</span>
        <span className="text-[#8A8F98]">·</span>
        <span>
          {telemetryState === "unavailable" ? (
            <span className="text-[#991B1B]">Telemetry unavailable</span>
          ) : telemetryState === "loading" ? (
            "Loading telemetry…"
          ) : (
            `${callsCount} logged (${liveCallsCount} live API · ${offlineEmulatorCalls} emulator · ${simulatedFallbackCalls} fallback)`
          )}
        </span>
        <span className="text-[#8A8F98]">·</span>
        <span>{modeLabel}</span>
        <span className="text-[#8A8F98]">·</span>
        <span>daytime LST · observational associations</span>
      </div>
      <div className="text-[12px] text-[#8A8F98] font-mono">
        {datasetVersion ? `Dataset ${datasetVersion}` : "Jaipur Urban Heat Audit"}
      </div>
    </div>
  );
};

