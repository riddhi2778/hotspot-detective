"use client";

import React from "react";
import {
  Activity,
  DollarSign,
  Cpu,
  Clock,
  Terminal,
  X,
  ShieldCheck,
  Server,
  Key,
} from "lucide-react";
import { TelemetryCall } from "./LiveTelemetry";

interface SettingsPanelProps {
  calls: TelemetryCall[];
  totalLogged: number;
  onClose: () => void;
}

export const SettingsPanel: React.FC<SettingsPanelProps> = ({
  calls,
  totalLogged,
  onClose,
}) => {
  const totalIn = calls.reduce((acc, c) => acc + (c.input_tokens || 0), 0);
  const totalOut = calls.reduce((acc, c) => acc + (c.output_tokens || 0), 0);
  const totalCost = calls.reduce((acc, c) => acc + (c.cost_usd || 0), 0);

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/50 backdrop-blur-sm z-40 transition-opacity"
        onClick={onClose}
      />

      {/* Slide-over Panel */}
      <aside className="fixed top-0 right-0 bottom-0 w-[420px] max-w-[90vw] bg-[#111827] border-l border-[#374151] z-50 flex flex-col shadow-2xl animate-in slide-in-from-right duration-200 overflow-hidden">
        {/* Header */}
        <div className="p-4 border-b border-[#374151] flex items-center justify-between bg-[#0e1422]">
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-violet-950 border border-violet-700 flex items-center justify-center">
              <Activity className="w-4 h-4 text-violet-400" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-white tracking-wide">
                Settings & Meta Telemetry
              </h2>
              <p className="text-[11px] text-gray-400">
                Model Configuration & Live API Audit Trail
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-gray-400 hover:text-white border border-slate-700 transition-colors"
            title="Close Panel"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* Section 1: Meta Model Configuration */}
          <div className="bg-[#1f2937] border border-[#374151] rounded-xl p-3.5 space-y-2.5">
            <div className="text-xs font-bold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
              <Server className="w-3.5 h-3.5 text-blue-400" />
              <span>Model Gateway & Runtime</span>
            </div>

            <div className="space-y-1.5 text-xs text-gray-300">
              <div className="flex items-center justify-between p-2 rounded bg-[#0f172a] border border-slate-800">
                <span className="text-gray-400">Investigator:</span>
                <span className="font-mono font-semibold text-purple-300 bg-purple-950/80 px-2 py-0.5 rounded border border-purple-800">
                  muse-spark-1.3
                </span>
              </div>

              <div className="flex items-center justify-between p-2 rounded bg-[#0f172a] border border-slate-800">
                <span className="text-gray-400">Peer Critic:</span>
                <span className="font-mono font-semibold text-pink-300 bg-pink-950/80 px-2 py-0.5 rounded border border-pink-800">
                  muse-wonder-1.0
                </span>
              </div>

              <div className="flex items-center justify-between p-2 rounded bg-[#0f172a] border border-slate-800">
                <span className="text-gray-400">API Endpoint:</span>
                <span className="font-mono text-[11px] text-slate-300">
                  https://api.meta.ai/v1
                </span>
              </div>

              <div className="flex items-center justify-between p-2 rounded bg-[#0f172a] border border-slate-800">
                <span className="text-gray-400 flex items-center gap-1">
                  <Key className="w-3 h-3 text-emerald-400" />
                  Auth Key:
                </span>
                <span className="font-semibold text-emerald-400 flex items-center gap-1 text-[11px]">
                  <ShieldCheck className="w-3.5 h-3.5" /> Active in .env
                </span>
              </div>
            </div>
          </div>

          {/* Section 2: Real-time Telemetry Counters */}
          <div className="space-y-2">
            <div className="text-xs font-bold text-gray-400 uppercase tracking-wider flex items-center justify-between">
              <span>Live Usage Telemetry</span>
              <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800">
                LOGS ACTIVE
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
                <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
                  <span>Calls Logged</span>
                  <Terminal className="w-3 h-3 text-blue-400" />
                </div>
                <div className="text-lg font-bold text-white mt-1">
                  {totalLogged || calls.length}
                </div>
              </div>

              <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
                <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
                  <span>Model Cost</span>
                  <DollarSign className="w-3 h-3 text-emerald-400" />
                </div>
                <div className="text-lg font-bold text-emerald-400 mt-1">
                  ${totalCost.toFixed(4)}
                </div>
              </div>

              <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
                <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
                  <span>Prompt Tokens</span>
                  <Cpu className="w-3 h-3 text-purple-400" />
                </div>
                <div className="text-sm font-bold text-purple-300 mt-1">
                  {totalIn.toLocaleString()}
                </div>
              </div>

              <div className="bg-[#1f2937] border border-[#374151] rounded-lg p-2.5">
                <div className="text-[10px] uppercase font-semibold text-gray-400 flex items-center justify-between">
                  <span>Output Tokens</span>
                  <Clock className="w-3 h-3 text-amber-400" />
                </div>
                <div className="text-sm font-bold text-amber-300 mt-1">
                  {totalOut.toLocaleString()}
                </div>
              </div>
            </div>
          </div>

          {/* Section 3: Recent Invocations Feed (logs/calls.jsonl) */}
          <div className="space-y-2">
            <div className="text-xs font-bold text-gray-400 uppercase tracking-wider">
              Recent Model Invocations
            </div>

            <div className="space-y-2">
              {calls.length === 0 ? (
                <div className="p-6 text-center text-xs text-gray-500 bg-[#1f2937] border border-[#374151] rounded-lg">
                  No model calls recorded yet.
                </div>
              ) : (
                calls.map((c, i) => {
                  const isSpark = c.model.includes("spark");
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
                          {c.model}
                        </span>
                        <span className="font-mono text-gray-400 text-[10px]">
                          {Math.round(c.latency_ms)}ms
                        </span>
                      </div>

                      <div className="flex items-center justify-between text-gray-300 text-[11px]">
                        <span className="truncate max-w-[180px] font-mono text-gray-400">
                          Role: {c.role}
                        </span>
                        <span className="font-semibold text-slate-200">
                          {c.total_tokens} toks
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
          </div>
        </div>
      </aside>
    </>
  );
};

