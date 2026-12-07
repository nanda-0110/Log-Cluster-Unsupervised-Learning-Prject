import type { ClusterItem, ClusterVisualizationResponse } from "../../types/api";

interface ClusterVisualizationChartProps {
  clusters: ClusterItem[];
  data: ClusterVisualizationResponse;
  selectedClusterId: number | null;
  onClusterChange: (clusterId: number | null) => void;
}

function clusterColor(clusterId: number): string {
  if (clusterId === -1) {
    return "#64748b";
  }
  return `hsl(${(Math.abs(clusterId) * 67) % 360} 72% 58%)`;
}

export function ClusterVisualizationChart({
  clusters,
  data,
  selectedClusterId,
  onClusterChange,
}: ClusterVisualizationChartProps) {
  const points = data.points;
  const xMin = Math.min(...points.map((point) => point.x));
  const xMax = Math.max(...points.map((point) => point.x));
  const yMin = Math.min(...points.map((point) => point.y));
  const yMax = Math.max(...points.map((point) => point.y));
  const xSpan = xMax - xMin || 1;
  const ySpan = yMax - yMin || 1;

  return (
    <figure className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/40 p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h3 className="text-lg font-semibold text-white">2D Cluster Visualization</h3>
          <p className="mt-1 text-sm text-slate-400">
            Separate 2D projection of fitted rows; cluster assignments are unchanged.
          </p>
        </div>
        <label className="space-y-1.5 text-sm text-slate-300">
          Filter clusters
          <select
            aria-label="Filter clusters in visualization"
            value={selectedClusterId ?? "all"}
            onChange={(event) =>
              onClusterChange(
                event.target.value === "all" ? null : Number(event.target.value),
              )
            }
            className="block rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          >
            <option value="all">All clusters</option>
            {clusters.map((cluster) => (
              <option key={cluster.cluster_id} value={cluster.cluster_id}>
                {cluster.noise ? "Noise (-1)" : `Cluster ${cluster.cluster_id}`}
              </option>
            ))}
          </select>
        </label>
      </div>

      {points.length === 0 ? (
        <p className="rounded-lg border border-dashed border-slate-700 p-6 text-sm text-slate-400">
          No records are available for this cluster filter.
        </p>
      ) : (
        <svg
          role="img"
          aria-label="Cluster visualization"
          viewBox="0 0 820 480"
          className="h-auto w-full rounded-lg bg-slate-950"
        >
          <line x1="52" y1="425" x2="790" y2="425" stroke="#334155" />
          <line x1="52" y1="25" x2="52" y2="425" stroke="#334155" />
          {points.map((point) => {
            const cx = 60 + ((point.x - xMin) / xSpan) * 720;
            const cy = 35 + (1 - (point.y - yMin) / ySpan) * 370;
            return (
              <circle
                key={`${point.record_id}-${point.cluster_id}`}
                cx={cx}
                cy={cy}
                r="3.5"
                aria-label={`Record ID: ${point.record_id}; Cluster ID: ${point.cluster_id}`}
                fill={clusterColor(point.cluster_id)}
                fillOpacity="0.82"
                stroke={point.cluster_id === -1 ? "#94a3b8" : "none"}
                strokeWidth="0.7"
              >
                <title>
                  {`Record ID: ${point.record_id}; Cluster ID: ${point.cluster_id}`}
                </title>
              </circle>
            );
          })}
          <text x="410" y="463" fill="#94a3b8" textAnchor="middle" fontSize="12">
            Dimension 1 (explained variance{" "}
            {(data.explained_variance_ratio[0] * 100).toFixed(2)}%)
          </text>
          <text
            x="17"
            y="225"
            fill="#94a3b8"
            textAnchor="middle"
            fontSize="12"
            transform="rotate(-90 17 225)"
          >
            Dimension 2 (explained variance{" "}
            {(data.explained_variance_ratio[1] * 100).toFixed(2)}%)
          </text>
        </svg>
      )}
      <figcaption className="text-xs text-slate-500">
        Showing {data.displayed_count.toLocaleString()} of{" "}
        {data.sample_count.toLocaleString()} fitted rows
        {selectedClusterId === -1 ? " · noise is shown in grey" : ""}
      </figcaption>
      <div
        aria-label="Cluster colour legend"
        className="flex flex-wrap gap-x-4 gap-y-2 text-xs"
      >
        {clusters.map((cluster) => (
          <span
            key={cluster.cluster_id}
            className="inline-flex items-center gap-2 text-slate-300"
          >
            <span
              aria-hidden="true"
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: clusterColor(cluster.cluster_id) }}
            />
            {cluster.noise ? "Noise (-1)" : `Cluster ${cluster.cluster_id}`}
          </span>
        ))}
      </div>
    </figure>
  );
}
