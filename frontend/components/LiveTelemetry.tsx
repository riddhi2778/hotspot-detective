"use client";

import React from "react";
import { Activity, DollarSign, Cpu, Clock, Terminal } from "lucide-react";
import { formatTelemetryModeBadge } from "../utils/metrics";

export interface TelemetryCall {
  timestamp: string;
  call_id?: string;
  model: string;
  role: string;
  execution_mode?: string;
  is_live_api?: boolean;
  fallback_reason?: string | null;
  dataset_version?: string | null;
  token_source?: string;
  actual_api_input_tokens?: number;
  actual_api_output_tokens?: number;
  actual_api_total_tokens?: number;
  estimated_tokens?: number;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: number;
  tool_names: string[];
}

interface LiveTelemetryProps {
  calls: TelemetryCall[];
  totalLogged: number;
}

/**
 * @deprecated Unused legacy telemetry sidebar preserved only for `TelemetryCall` type exports.
 * Active dashboard UI uses `ModelCallsRail` and `SettingsDashboard`.
 */
export const LiveTelemetry: React.FC<LiveTelemetryProps> = ({
  calls,
  totalLogged,
}) => {
  const actualApiIn = calls.reduce(
    (acc, c) => acc + (c.is_live_api && c.token_source === "api_usage" ? c.actual_api_input_tokens ?? c.input_tokens ?? 0 : 0),
    0
  );
  const actualApiOut = calls.reduce(
    (acc, c) => acc + (c.is_live_api && c.token_source === "api_usage" ? c.actual_api_output_tokens ?? c.output_tokens ?? 0 : 0),
    0
  );
  const actualLiveCost = calls.reduce(
    (acc, c) => acc + (c.is_live_api === true ? c.cost_usd || 0 : 0),
    0
  );

  return (
    <aside className="w-[340px] bg-[#111827] border-l border-[#374151] flex flex-col h-full shrink-0 overflow-hidden">
      {/* Header */}
      <div className="p-3.5 border-b border-[#374151] flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-emerald-400" />
          <h2 className="text-xs font-bold text-gray-300 uppercase tracking-wider">
            Telemetry Audit (Deprecated)
          </h2>
        </div>
        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-slate-900 text-slate-300 border border-slate-700">
          DEPRECATED
        </span>
      </div>

      {/* Metrics Counters Grid */}
      <div className="p-3 border-b border-[#374151] grid grid-cols-2 gap-2 bg-[#0c1220]">
        <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
          <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
            <span>Calls Logged</span>
            <Terminal className="w-3 h-3 text-blue-400" />
          </div>
          <div className="text-base font-bold text-white mt-1">
            {totalLogged || calls.length}
          </div>
        </div>

        <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
          <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
            <span>Live API Cost</span>
            <DollarSign className="w-3 h-3 text-emerald-400" />
          </div>
          <div className="text-base font-bold text-emerald-400 mt-1">
            ${actualLiveCost.toFixed(4)}
          </div>
        </div>

        <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
          <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
            <span>API In Tokens</span>
            <Cpu className="w-3 h-3 text-purple-400" />
          </div>
          <div className="text-sm font-bold text-purple-300 mt-1">
            {actualApiIn.toLocaleString()}
          </div>
        </div>

        <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
          <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
            <span>API Out Tokens</span>
            <Clock className="w-3 h-3 text-amber-400" />
          </div>
          <div className="text-sm font-bold text-amber-300 mt-1">
            {actualApiOut.toLocaleString()}
          </div>
        </div>
      </div>

      {/* Recent Calls Feed */}
      <div className="flex-1 overflow-y-auto p-2.5 space-y-2">
        <div className="text-[11px] font-semibold text-gray-400 px-1 uppercase tracking-wider">
          Recent Invocations
        </div>
        {calls.length === 0 ? (
          <div className="p-6 text-center text-xs text-gray-500">
            No model calls recorded yet.
          </div>
        ) : (
          calls.map((c, i) => {
            const isSpark = c.model.includes("spark");
            const modeBadge = formatTelemetryModeBadge(c.execution_mode, c.is_live_api);
            const isLiveCall = c.execution_mode === "live_api" && c.is_live_api === true;
            return (
              <div
                key={c.call_id || i}
                className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5 text-xs space-y-1.5"
              >
                <div className="flex items-center justify-between">
                  <span
                    className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${
                      isSpark
                        ? "bg-purple-950 text-purple-300 border border-purple-800"
                        : "bg-pink-950 text-pink-300 border border-pink-800"
                    }`}
                  >
                    {c.model} · {modeBadge}
                  </span>
                  <span className="font-mono text-gray-400 text-[10px]">
                    {isLiveCall ? `${Math.round(c.latency_ms)}ms` : "offline"}
                  </span>
                </div>

                <div className="flex items-center justify-between text-gray-300 text-[11px]">
                  <span className="truncate max-w-[150px] font-mono text-gray-400">
                    Role: {c.role}
                  </span>
                  <span className="font-semibold text-slate-200">
                    {c.total_tokens} {isLiveCall ? "API toks" : "est. toks"}
                  </span>
                </div>

                {c.tool_names && c.tool_names.length > 0 && (
                  <div className="text-[10px] text-blue-300 bg-blue-950/40 px-1.5 py-0.5 rounded border border-blue-900 truncate">
                    Tools: {c.tool_names.join(", ")}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
};

