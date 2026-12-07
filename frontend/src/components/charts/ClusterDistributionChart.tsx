import type { ClusterItem } from "../../types/api";

interface ClusterDistributionChartProps {
  items: ClusterItem[];
  label?: string;
}

const chartWidth = 720;
const chartHeight = 290;
const margin = { top: 18, right: 18, bottom: 62, left: 58 };

export function ClusterDistributionChart({
  items,
  label = "Cluster size distribution",
}: ClusterDistributionChartProps) {
  const plotWidth = chartWidth - margin.left - margin.right;
  const plotHeight = chartHeight - margin.top - margin.bottom;
  const maximum = Math.max(1, ...items.map((item) => item.record_count));
  const slotWidth = items.length ? plotWidth / items.length : plotWidth;
  const barWidth = Math.min(34, slotWidth * 0.58);
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  return (
    <figure className="border border-white/[0.08] bg-[#0b1017] p-4 sm:p-5">
      <figcaption className="text-sm font-medium text-slate-200">{label}</figcaption>
      {items.length === 0 ? (
        <p className="mt-8 py-10 text-center text-sm text-slate-500">
          No cluster counts were returned for this page.
        </p>
      ) : (
        <div className="mt-4 overflow-x-auto">
          <svg
            role="img"
            aria-label={`${label}, showing record counts by cluster`}
            viewBox={`0 0 ${chartWidth} ${chartHeight}`}
            className="h-auto min-w-[620px] w-full"
          >
            <title>{label}</title>
            <text
              x="16"
              y={margin.top + plotHeight / 2}
              transform={`rotate(-90 16 ${margin.top + plotHeight / 2})`}
              fill="#94a3b8"
              fontSize="11"
              textAnchor="middle"
            >
              Records
            </text>
            {ticks.map((fraction) => {
              const y = margin.top + plotHeight * (1 - fraction);
              const value = Math.round(maximum * fraction);
              return (
                <g key={fraction}>
                  <line
                    x1={margin.left}
                    y1={y}
                    x2={chartWidth - margin.right}
                    y2={y}
                    stroke="#253041"
                    strokeDasharray={fraction === 0 ? undefined : "3 5"}
                  />
                  <text
                    x={margin.left - 10}
                    y={y + 4}
                    fill="#64748b"
                    fontSize="10"
                    textAnchor="end"
                  >
                    {value.toLocaleString()}
                  </text>
                </g>
              );
            })}
            {items.map((item, index) => {
              const height = (item.record_count / maximum) * plotHeight;
              const x =
                margin.left +
                index * slotWidth +
                (slotWidth - barWidth) / 2;
              const y = margin.top + plotHeight - height;
              const labelText = item.noise ? "Noise" : `Cluster ${item.cluster_id}`;
              return (
                <g key={`${item.cluster_id}-${item.noise}`}>
                  <rect
                    x={x}
                    y={y}
                    width={barWidth}
                    height={Math.max(height, 1)}
                    fill={item.noise ? "#fbbf24" : "#22d3ee"}
                    fillOpacity="0.84"
                  >
                    <title>
                      {labelText}: {item.record_count.toLocaleString()} records (
                      {item.percentage.toFixed(2)}%)
                    </title>
                  </rect>
                  <text
                    x={x + barWidth / 2}
                    y={margin.top + plotHeight + 20}
                    fill={item.noise ? "#fcd34d" : "#94a3b8"}
                    fontSize="10"
                    textAnchor="end"
                    transform={`rotate(-35 ${x + barWidth / 2} ${margin.top + plotHeight + 20})`}
                  >
                    {item.noise ? "Noise" : item.cluster_id}
                  </text>
                </g>
              );
            })}
            <text
              x={margin.left + plotWidth / 2}
              y={chartHeight - 8}
              fill="#94a3b8"
              fontSize="11"
              textAnchor="middle"
            >
              Cluster
            </text>
          </svg>
        </div>
      )}
    </figure>
  );
}
