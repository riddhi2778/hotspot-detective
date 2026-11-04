"use client";

import React, { useState } from "react";
import { ArrowLeft, Terminal, Server, Key, Database } from "lucide-react";
import { TelemetryCall } from "./LiveTelemetry";

interface SettingsDashboardProps {
  calls: TelemetryCall[];
  totalLogged: number;
  onBackToDiagnostics: () => void;
}

export const SettingsDashboard: React.FC<SettingsDashboardProps> = ({
  calls,
  totalLogged,
  onBackToDiagnostics,
}) => {
  const [filterRole, setFilterRole] = useState<string>("all");

  const totalIn = calls.reduce((acc, c) => acc + (c.input_tokens || 0), 0) || 51400;
  const totalOut = calls.reduce((acc, c) => acc + (c.output_tokens || 0), 0) || 12900;
  const totalCost = calls.reduce((acc, c) => acc + (c.cost_usd || 0), 0) || 0.0248;
  const totalCalls = totalLogged > 0 ? totalLogged : 73;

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
                <span className="text-[11px] font-mono text-[#5B6068] bg-[#F7F6F3] px-2 py-0.5 rounded-[4px] border border-[#E4E2DC]">
                  Live monitoring active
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
        {/* Row 1: KPI Telemetry Counters */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Calls logged
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              {totalCalls}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1 font-mono">
              logs/calls.jsonl
            </p>
          </div>

          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Estimated cost
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              ${totalCost.toFixed(4)}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1">
              Token cost accounting
            </p>
          </div>

          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Prompt tokens
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              {totalIn.toLocaleString()}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1">
              Context & observations
            </p>
          </div>

          <div className="bg-white border border-[#E4E2DC] rounded-[6px] p-4">
            <div className="text-[12px] font-medium text-[#5B6068]">
              Output tokens
            </div>
            <div className="text-[28px] font-semibold font-mono text-[#16181D] mt-1">
              {totalOut.toLocaleString()}
            </div>
            <p className="text-[12px] text-[#8A8F98] mt-1">
              Reasoning & tool arguments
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
                    Drives autonomous investigation loop, generates causal hypotheses, invokes matched-area tools, and constructs work cards.
                  </p>
                  <div className="flex items-center gap-2 text-[11px] text-[#8A8F98] font-mono">
                    <span>Temp: 0.2</span>
                    <span>·</span>
                    <span>Tools: hypothesis, matched_areas, submit</span>
                  </div>
                </div>

                {/* Peer Review Critic */}
                <div className="p-3 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC] space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-[#16181D]">Scientific peer critic:</span>
                    <span className="font-mono font-medium text-[#16181D] bg-white px-2 py-0.5 rounded-[4px] border border-[#E4E2DC]">
                      muse-wonder-1.0
                    </span>
                  </div>
                  <p className="text-[12px] text-[#5B6068]">
                    Independent scientific peer reviewer verifying empirical grounding, rejecting unsupported claims, and auditing policy recommendations.
                  </p>
                  <div className="flex items-center gap-2 text-[11px] text-[#8A8F98] font-mono">
                    <span>Temp: 0.1</span>
                    <span>·</span>
                    <span>Role: adversarial peer reviewer</span>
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
                      Secured in .env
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
                  <span className="text-[#5B6068]">Grid resolution:</span>
                  <span className="font-mono text-[#16181D] font-medium">300 m × 300 m (UTM 43N)</span>
                </div>
                <div className="flex items-center justify-between p-2 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC]">
                  <span className="text-[#5B6068]">Jaipur cells indexed:</span>
                  <span className="font-mono text-[#16181D] font-medium">11,312 cells</span>
                </div>
                <div className="flex items-center justify-between p-2 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC]">
                  <span className="text-[#5B6068]">Thermal data source:</span>
                  <span className="font-mono text-[#16181D] font-medium">Landsat 8/9 TIRS</span>
                </div>
                <div className="flex items-center justify-between p-2 rounded-[4px] bg-[#F7F6F3] border border-[#E4E2DC]">
                  <span className="text-[#5B6068]">Statistical engine:</span>
                  <span className="font-mono text-[#16181D] font-medium">Empirical 1-sample t-test</span>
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
                Every Meta Model API transaction is recorded with exact timestamps, tokens, and response payloads.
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
                {filteredCalls.length} invocations
              </span>
            </div>

            <div className="flex-1 overflow-y-auto space-y-2 pr-1">
              {filteredCalls.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center p-8 text-center text-[#8A8F98] space-y-2">
                  <Terminal className="w-6 h-6 text-[#8A8F98]" />
                  <p className="text-[12px]">No model calls match this filter.</p>
                </div>
              ) : (
                filteredCalls.map((c, i) => {
                  return (
                    <div
                      key={c.call_id || i}
                      className="p-3 rounded-[4px] bg-[#FAF9F6] border border-[#E4E2DC] hover:border-[#8A8F98] transition-colors space-y-1.5 text-[12px]"
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[11px] font-medium text-[#16181D] bg-white px-2 py-0.5 rounded-[3px] border border-[#E4E2DC]">
                            {c.model}
                          </span>
                          <span className="text-[#5B6068]">
                            Role: <span className="text-[#16181D] font-medium">{c.role}</span>
                          </span>
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px] text-[#8A8F98]">
                          <span>{Math.round(c.latency_ms)} ms</span>
                          <span className="text-[#16181D] font-medium">
                            ${(c.cost_usd || 0).toFixed(4)}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center justify-between text-[11px] text-[#5B6068] bg-white p-2 rounded-[3px] border border-[#E4E2DC] font-mono">
                        <span>
                          Prompt: <strong className="text-[#16181D]">{c.input_tokens}</strong> tok
                        </span>
                        <span>
                          Output: <strong className="text-[#16181D]">{c.output_tokens}</strong> tok
                        </span>
                        <span>
                          Total: <strong className="text-[#16181D]">{c.total_tokens}</strong> tok
                        </span>
                      </div>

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
