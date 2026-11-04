"use client";

import React from "react";

interface RunStripProps {
  cellsCount?: number;
  callsCount?: number;
}

export const RunStrip: React.FC<RunStripProps> = ({
  cellsCount = 25,
  callsCount = 73,
}) => {
  return (
    <div className="bg-[#FFFFFF] border-b border-[#E4E2DC] px-4 py-1.5 flex items-center justify-between text-[12px] text-[#5B6068] shrink-0">
      <div className="flex items-center gap-2">
        <span>{cellsCount} cells investigated</span>
        <span className="text-[#8A8F98]">·</span>
        <span>{callsCount} model calls</span>
        <span className="text-[#8A8F98]">·</span>
        <span>daytime heat only</span>
        <span className="text-[#8A8F98]">·</span>
        <span>associations, not proof</span>
      </div>
      <div className="text-[12px] text-[#8A8F98]">
        Jaipur Municipal Corporation · Urban Heat Island Audit
      </div>
    </div>
  );
};

