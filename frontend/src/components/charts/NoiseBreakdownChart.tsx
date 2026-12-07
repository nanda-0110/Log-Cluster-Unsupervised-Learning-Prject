interface NoiseBreakdownChartProps {
  recordCount: number;
  noiseCount: number;
}

export function NoiseBreakdownChart({
  recordCount,
  noiseCount,
}: NoiseBreakdownChartProps) {
  const safeNoiseCount = Math.min(Math.max(noiseCount, 0), recordCount);
  const assignedCount = Math.max(0, recordCount - safeNoiseCount);
  const barWidth = 480;
  const noiseWidth =
    recordCount > 0 ? (safeNoiseCount / recordCount) * barWidth : 0;
  const assignedWidth = barWidth - noiseWidth;

  return (
    <figure className="border border-white/[0.08] bg-[#0b1017] p-4 sm:p-5">
      <figcaption className="text-sm font-medium text-slate-200">
        Noise vs. assigned records
      </figcaption>
      {recordCount <= 0 ? (
        <p className="mt-8 py-6 text-center text-sm text-slate-500">
          No sampled records were reported.
        </p>
      ) : (
        <>
          <svg
            role="img"
            aria-label={`Out of ${recordCount} sampled records, ${assignedCount} were assigned to clusters and ${safeNoiseCount} were noise`}
            viewBox="0 0 520 112"
            className="mt-5 h-auto w-full"
          >
            <title>Noise vs. assigned records</title>
            <text x="20" y="16" fill="#94a3b8" fontSize="10">
              Share of sampled records
            </text>
            <rect x="20" y="30" width={barWidth} height="22" fill="#22d3ee">
              <title>{assignedCount.toLocaleString()} assigned records</title>
            </rect>
            <rect
              x={20 + assignedWidth}
              y="30"
              width={noiseWidth}
              height="22"
              fill="#fbbf24"
            >
              <title>{safeNoiseCount.toLocaleString()} noise records</title>
            </rect>
            <text x="20" y="78" fill="#a5f3fc" fontSize="11">
              Assigned · {assignedCount.toLocaleString()}
            </text>
            <text x="500" y="78" fill="#fcd34d" fontSize="11" textAnchor="end">
              Noise · {safeNoiseCount.toLocaleString()}
            </text>
            <text x="20" y="98" fill="#64748b" fontSize="10">
              Total sampled · {recordCount.toLocaleString()}
            </text>
          </svg>
          <div className="mt-2 flex gap-5 text-xs text-slate-500">
            <span className="inline-flex items-center gap-2">
              <span className="size-2 rounded-full bg-cyan-300" aria-hidden="true" />
              Assigned
            </span>
            <span className="inline-flex items-center gap-2">
              <span className="size-2 rounded-full bg-amber-300" aria-hidden="true" />
              Noise
            </span>
          </div>
        </>
      )}
    </figure>
  );
}
