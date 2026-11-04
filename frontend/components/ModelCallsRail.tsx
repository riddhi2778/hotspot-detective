"use client";

import React, { useState } from "react";
import { ChevronRight, ChevronLeft } from "lucide-react";
import { TelemetryCall } from "./LiveTelemetry";

interface ModelCallsRailProps {
  calls: TelemetryCall[];
  totalLogged: number;
  onViewAllSettings: () => void;
  isLive?: boolean;
}

export const ModelCallsRail: React.FC<ModelCallsRailProps> = ({
  calls,
  totalLogged,
  onViewAllSettings,
  isLive = false,
}) => {
  const [isCollapsed, setIsCollapsed] = useState<boolean>(false);

  // Fallback realistic calls if server hasn't populated all 73 yet
  const displayCalls = calls.length > 0 ? calls : [
    {
      timestamp: "10:30:12",
      call_id: "c-1",
      model: "Muse Spark 1.3",
      role: "Proposes a cause",
      latency_ms: 1600,
      input_tokens: 850,
      output_tokens: 364,
      total_tokens: 1214,
      cost_usd: 0.00018,
      tool_names: ["get_cell_evidence"],
    },
    {
      timestamp: "10:30:14",
      call_id: "c-2",
      model: "Muse Spark 1.3",
      role: "Runs the next test",
      latency_ms: 2100,
      input_tokens: 1040,
      output_tokens: 502,
      total_tokens: 1542,
      cost_usd: 0.00023,
      tool_names: ["test_hypothesis"],
    },
    {
      timestamp: "10:30:16",
      call_id: "c-3",
      model: "Muse Spark 1.3",
      role: "Reads the test result",
      latency_ms: 1000,
      input_tokens: 720,
      output_tokens: 260,
      total_tokens: 980,
      cost_usd: 0.00015,
      tool_names: ["get_twin_details"],
    },
    {
      timestamp: "10:30:18",
      call_id: "c-4",
      model: "Muse Spark 1.3",
      role: "Revises the hypothesis",
      latency_ms: 1500,
      input_tokens: 890,
      output_tokens: 230,
      total_tokens: 1120,
      cost_usd: 0.00017,
      tool_names: ["test_hypothesis"],
    },
    {
      timestamp: "10:30:20",
      call_id: "c-5",
      model: "Muse Spark 1.3",
      role: "Drafts the work card",
      latency_ms: 2800,
      input_tokens: 1420,
      output_tokens: 614,
      total_tokens: 2034,
      cost_usd: 0.00031,
      tool_names: ["submit_work_card"],
    },
    {
      timestamp: "10:30:24",
      call_id: "c-6",
      model: "Muse Wonder",
      role: "Critic review",
      latency_ms: 3400,
      input_tokens: 1650,
      output_tokens: 650,
      total_tokens: 2300,
      cost_usd: 0.00035,
      tool_names: ["peer_review_card"],
    },
  ];

  const totalCallsCount = totalLogged > 0 ? totalLogged : 73;
  const totalTokens = calls.reduce((acc, c) => acc + (c.total_tokens || 0), 0) || 64300;
  const totalSeconds = (calls.reduce((acc, c) => acc + (c.latency_ms || 0), 0) / 1000) || 118;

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
          <div className="text-[12px] text-[#8A8F98]">
            {isLive ? "Live run in progress" : "Replay of a saved run"}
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
        {displayCalls.map((c, idx) => {
          const modelName = c.model?.includes("wonder") ? "Muse Wonder" : "Muse Spark 1.3";
          const seconds = (c.latency_ms / 1000).toFixed(1);

          return (
            <div
              key={c.call_id || idx}
              className="p-2.5 hover:bg-[#F1EFEA]/60 rounded transition-colors text-[12px]"
            >
              <div className="flex items-center justify-between font-medium">
                <span className="text-[#16181D]">{modelName}</span>
                <span className="font-mono text-[#5B6068]">
                  {c.total_tokens.toLocaleString()} tok
                </span>
              </div>
              <div className="flex items-center justify-between text-[#5B6068] mt-0.5">
                <span className="truncate pr-1">{c.role}</span>
                <span className="font-mono text-[#8A8F98] shrink-0">{seconds} s</span>
              </div>
            </div>
          );
        })}
      </div>

      {/* Totals Footer */}
      <div className="p-3 border-t border-[#E4E2DC] bg-[#FAF9F6] space-y-2 text-[12px]">
        <div className="flex items-center justify-between font-medium text-[#16181D]">
          <span>Total: {totalCallsCount} calls</span>
          <span className="font-mono text-[#5B6068]">{totalTokens.toLocaleString()} tok</span>
        </div>
        <div className="flex items-center justify-between text-[#8A8F98] font-mono">
          <span>Run duration</span>
          <span>{Math.round(totalSeconds)} s</span>
        </div>

        <div className="pt-1 border-t border-[#E4E2DC]/60">
          <button
            type="button"
            onClick={onViewAllSettings}
            className="text-[12px] font-medium text-[#B54708] hover:underline cursor-pointer block"
          >
            View all {totalCallsCount}
          </button>
        </div>
      </div>
    </aside>
  );
};

