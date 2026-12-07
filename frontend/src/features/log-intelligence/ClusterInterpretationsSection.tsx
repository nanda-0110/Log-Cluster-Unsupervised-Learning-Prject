import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { analyzeExperimentLogs } from "../../services/api/experiments";
import type { LogIntelligenceResponse } from "../../types/logIntelligence";

interface ClusterInterpretationData {
  experimentId: string;
  response: LogIntelligenceResponse;
}

function messageFrom(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Saved cluster interpretation data could not be loaded.";
}

export function ClusterInterpretationsSection({
  experimentId,
}: {
  experimentId: string;
}) {
  const [data, setData] = useState<ClusterInterpretationData | null>(null);
  const [errorEntry, setErrorEntry] = useState<{
    experimentId: string;
    message: string;
  } | null>(null);
  const [requestNumber, setRequestNumber] = useState(0);

  const currentData = data?.experimentId === experimentId ? data : null;
  const error = errorEntry?.experimentId === experimentId ? errorEntry.message : null;
  const loading = currentData === null && error === null;

  useEffect(() => {
    let active = true;
    analyzeExperimentLogs(experimentId)
      .then((response) => {
        if (active) {
          setData({ experimentId, response });
          setErrorEntry(null);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setErrorEntry({
            experimentId,
            message: messageFrom(requestError),
          });
        }
      });

    return () => {
      active = false;
    };
  }, [experimentId, requestNumber]);

  const clusterIntelligence = currentData?.response.cluster_intelligence;

  return (
    <section
      aria-labelledby="cluster-interpretations-title"
      className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/40 p-5"
    >
      <header>
        <h3
          id="cluster-interpretations-title"
          className="text-xl font-semibold text-white"
        >
          Cluster Intelligence
        </h3>
        <p className="mt-1 text-sm leading-6 text-slate-400">
          Explore the patterns saved with this experiment. Interpretations are based on
          representative evidence, are not confirmed root causes, and do not rerun
          clustering.
        </p>
        {clusterIntelligence?.status === "available" &&
          clusterIntelligence.fitted_sample_count !== null && (
            <p className="mt-2 text-xs text-slate-500">
              Counts and shares describe the fitted sample of{" "}
              {clusterIntelligence.fitted_sample_count.toLocaleString()} records, not
              the full source dataset. Representative messages are examples, not
              full-cluster contents.
            </p>
          )}
      </header>

      {clusterIntelligence?.status === "unavailable" && (
        <p
          className="rounded-lg border border-amber-300/20 bg-amber-300/5 p-3 text-sm text-amber-100"
          role="status"
        >
          Persisted experiment artifacts are unavailable or failed integrity
          verification. No cluster interpretations were returned.
        </p>
      )}

      {error && (
        <div
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-400/30 bg-rose-400/10 p-3 text-sm text-rose-200"
          role="alert"
        >
          <span>Cluster evidence could not be loaded: {error}</span>
          <button
            type="button"
            className="rounded border border-rose-300/40 px-3 py-1.5 text-xs font-medium hover:bg-rose-400/10"
            onClick={() => setRequestNumber((current) => current + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {loading && !currentData ? (
        <p className="text-sm text-slate-400" role="status">
          Loading persisted cluster evidence…
        </p>
      ) : currentData && !clusterIntelligence ? (
        <p
          className="rounded-lg border border-amber-300/20 bg-amber-300/5 p-4 text-sm text-amber-100"
          role="status"
        >
          The Log Intelligence API did not return cluster information for this
          experiment.
        </p>
      ) : clusterIntelligence?.status === "available" &&
        clusterIntelligence.clusters.length === 0 ? (
        <p className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-sm text-slate-400">
          No cluster summaries are available for this experiment.
        </p>
      ) : currentData && clusterIntelligence?.status === "available" ? (
        <>
          {clusterIntelligence.truncated && (
            <p className="text-xs text-amber-100" role="status">
              Showing {clusterIntelligence.clusters.length} of{" "}
              {clusterIntelligence.total_cluster_count} clusters.
            </p>
          )}
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {clusterIntelligence.clusters.map((cluster) => (
              <article
                key={cluster.cluster_id}
                className="rounded-lg border border-slate-800 bg-slate-950/70 p-4"
              >
                <div className="flex items-start justify-between gap-3">
                  <h4 className="font-semibold text-slate-100">
                    {cluster.cluster_id === -1
                      ? "Noise (cluster ID -1)"
                      : `Cluster ${cluster.cluster_id}`}
                  </h4>
                  <span className="shrink-0 rounded-full bg-emerald-400/10 px-2.5 py-1 text-xs text-emerald-200">
                    {cluster.record_count.toLocaleString()} record
                    {cluster.record_count === 1 ? "" : "s"}
                  </span>
                </div>
                <p className="mt-2 text-xs text-slate-500">
                  {cluster.share_of_fitted_sample.toFixed(2)}% of the fitted sample
                </p>
                <p className="mt-4 text-sm leading-6 text-slate-200">
                  {cluster.pattern_interpretation}
                </p>

                <details className="mt-4 rounded-lg border border-slate-800 bg-slate-900/70">
                  <summary className="cursor-pointer px-3 py-2.5 text-sm font-medium text-emerald-200">
                    View representative evidence
                  </summary>
                  <div className="space-y-3 border-t border-slate-800 px-3 py-3">
                    {cluster.representative_messages.length > 0 ? (
                      <div className="space-y-2">
                        <h5 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                          Representative messages
                        </h5>
                        {cluster.representative_messages.map(
                          ({ source_line_number, message }, index) => (
                            <blockquote
                              key={`${source_line_number ?? "unknown"}-${index}`}
                              className="rounded border-l-2 border-emerald-400/50 bg-slate-950/80 px-3 py-2 text-xs leading-5 text-slate-200"
                            >
                              <p className="mb-1 text-slate-500">
                                {source_line_number
                                  ? `Source line ${source_line_number}`
                                  : "Source line unavailable"}
                              </p>
                              <p className="break-words">{message}</p>
                            </blockquote>
                          ),
                        )}
                      </div>
                    ) : (
                      <p className="text-xs text-slate-400">
                        No representative messages are available.
                      </p>
                    )}

                    {cluster.profile_evidence.length > 0 && (
                      <div>
                        <h5 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                          Profile evidence
                        </h5>
                        <ul className="mt-1 list-inside list-disc space-y-1 text-xs text-slate-300">
                          {cluster.profile_evidence.map((detail) => (
                            <li key={detail}>{detail}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {cluster.frequent_tokens.length > 0 && (
                      <div>
                        <h5 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                          Frequent terms
                        </h5>
                        <p className="mt-1 break-words text-xs text-slate-300">
                          {cluster.frequent_tokens.join(" · ")}
                        </p>
                      </div>
                    )}

                    {cluster.source_line_numbers.length > 0 && (
                      <p className="text-xs text-slate-400">
                        Source lines: {cluster.source_line_numbers.join(", ")}
                      </p>
                    )}
                    {cluster.evidence_status === "unavailable" && (
                      <p className="text-xs text-amber-100" role="status">
                        Persisted explanation evidence is unavailable for this cluster.
                      </p>
                    )}
                  </div>
                </details>

                {cluster.evidence_status === "available" && (
                  <Link
                    className="mt-4 inline-block text-xs font-medium text-lime-300 underline decoration-lime-700 underline-offset-2 hover:text-lime-200"
                    to={`/dashboard/experiments/${experimentId}#${
                      cluster.cluster_id === -1
                        ? "noise-summary"
                        : `cluster-profile-${cluster.cluster_id}`
                    }`}
                    aria-label={`Inspect saved evidence for cluster ${cluster.cluster_id}`}
                  >
                    Inspect saved evidence
                  </Link>
                )}
              </article>
            ))}
          </div>
        </>
      ) : null}
    </section>
  );
}
