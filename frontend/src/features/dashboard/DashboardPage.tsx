import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../../components/ui/PageState";
import { MetricCard } from "../../components/ui/MetricCard";
import { StatusBadge } from "../../components/ui/StatusBadge";
import {
  getExperimentMetrics,
  listExperiments,
  listRepresentations,
} from "../../services/api/experiments";
import type {
  Experiment,
  ExperimentListResponse,
  ExperimentMetrics,
  Representation,
} from "../../types/api";
import {
  algorithmLabels,
  formatTimestamp,
  representationDisplayLabel,
} from "../experiments/format";

interface DashboardData {
  experiments: ExperimentListResponse;
  representations: Representation[];
  completed: number;
  running: number;
  failed: number;
  latestCompleted: Experiment | null;
  latestMetrics: ExperimentMetrics | null;
  latestMetricsError: string | null;
}

function messageFrom(error: unknown): string {
  return error instanceof Error ? error.message : "The dashboard could not be loaded.";
}

export function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [requestNumber, setRequestNumber] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.all([
      listExperiments({ limit: 5 }),
      listExperiments({ status: "completed", limit: 1 }),
      listExperiments({ status: "running", limit: 1 }),
      listExperiments({ status: "failed", limit: 1 }),
      listRepresentations(),
    ])
      .then(async ([experiments, completed, running, failed, representations]) => {
        let latestMetrics: ExperimentMetrics | null = null;
        let latestMetricsError: string | null = null;
        const latestCompleted = completed.items[0] ?? null;
        if (latestCompleted) {
          try {
            latestMetrics = await getExperimentMetrics(latestCompleted.id);
          } catch (metricsError: unknown) {
            latestMetricsError = messageFrom(metricsError);
          }
        }
        if (active) {
          setData({
            experiments,
            representations,
            completed: completed.total,
            running: running.total,
            failed: failed.total,
            latestCompleted,
            latestMetrics,
            latestMetricsError,
          });
          setError(null);
          setLoading(false);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(messageFrom(requestError));
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [requestNumber]);

  const retry = () => {
    setError(null);
    setLoading(true);
    setRequestNumber((current) => current + 1);
  };

  if (loading) {
    return <LoadingState title="Loading dashboard data…" />;
  }
  if (error) {
    return (
      <ErrorState
        title="Dashboard data is unavailable"
        description={error}
        onRetry={retry}
      />
    );
  }
  if (!data) {
    return <ErrorState title="Dashboard data is unavailable" />;
  }

  return (
    <section aria-labelledby="dashboard-title" className="space-y-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-emerald-300">Overview</p>
          <h2
            id="dashboard-title"
            className="mt-2 text-3xl font-semibold tracking-tight text-white"
          >
            Dashboard
          </h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            A live overview of persisted experiments and available approved
            representations.
          </p>
        </div>
        <Link
          to="/dashboard/experiments/new"
          className="inline-flex w-fit items-center rounded-lg bg-emerald-400 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-300"
        >
          Create experiment
        </Link>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Total experiments" value={data.experiments.total} />
        <MetricCard label="Completed" value={data.completed} />
        <MetricCard label="Running" value={data.running} />
        <MetricCard label="Failed" value={data.failed} />
      </div>

      <section
        aria-labelledby="latest-evaluation-title"
        className="border border-white/[0.08] bg-[#0b1017] p-5 sm:p-6"
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h3
              id="latest-evaluation-title"
              className="text-base font-semibold text-white"
            >
              Latest completed evaluation
            </h3>
            <p className="mt-1 text-sm text-slate-400">
              {data.latestCompleted ? (
                <Link
                  to={`/dashboard/experiments/${data.latestCompleted.id}`}
                  className="font-mono text-xs text-cyan-200 hover:text-white"
                >
                  {data.latestCompleted.id}
                </Link>
              ) : (
                "No completed experiment is available yet."
              )}
            </p>
          </div>
        </div>
        {data.latestMetrics ? (
          <div className="mt-5 grid gap-3 sm:grid-cols-3">
            <MetricCard
              label="Silhouette score"
              value={
                data.latestMetrics.silhouette_score === null
                  ? "—"
                  : data.latestMetrics.silhouette_score.toFixed(3)
              }
            />
            <MetricCard label="Clusters" value={data.latestMetrics.cluster_count} />
            <MetricCard
              label="Noise ratio"
              value={`${(data.latestMetrics.noise_ratio * 100).toFixed(2)}%`}
            />
          </div>
        ) : data.latestMetricsError ? (
          <p className="mt-4 text-sm text-amber-200" role="status">
            Evaluation details unavailable: {data.latestMetricsError}
          </p>
        ) : null}
      </section>

      <section aria-labelledby="recent-experiments-title" className="space-y-4">
        <div className="flex items-center justify-between gap-4">
          <div>
            <h3
              id="recent-experiments-title"
              className="text-lg font-semibold text-white"
            >
              Recent experiments
            </h3>
            <p className="mt-1 text-sm text-slate-400">
              Latest experiments recorded by the API.
            </p>
          </div>
          <Link
            to="/dashboard/experiments"
            className="text-sm font-medium text-emerald-300 hover:text-emerald-200"
          >
            View all
          </Link>
        </div>
        {data.experiments.items.length === 0 ? (
          <EmptyState
            title="No experiments yet"
            description="Create an experiment from an available representation to see results here."
          >
            <Link
              to="/dashboard/experiments/new"
              className="text-sm font-semibold text-emerald-300 hover:text-emerald-200"
            >
              Start an experiment
            </Link>
          </EmptyState>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-800">
            <table className="w-full min-w-[700px] divide-y divide-slate-800 text-left text-sm">
              <thead className="bg-slate-900/80 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-5 py-3">
                    Experiment
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Algorithm
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Representation
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Status
                  </th>
                  <th scope="col" className="px-5 py-3">
                    Created
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-900/30">
                {data.experiments.items.map((experiment: Experiment) => (
                  <tr key={experiment.id} className="text-slate-300">
                    <td className="px-5 py-4">
                      <Link
                        to={`/dashboard/experiments/${experiment.id}`}
                        className="font-medium text-white hover:text-emerald-300"
                      >
                        {experiment.id}
                      </Link>
                    </td>
                    <td className="px-5 py-4">
                      {algorithmLabels[experiment.algorithm]}
                    </td>
                    <td className="px-5 py-4">
                      {representationDisplayLabel(experiment.representation)}
                    </td>
                    <td className="px-5 py-4">
                      <StatusBadge status={experiment.status} />
                    </td>
                    <td className="px-5 py-4 text-slate-400">
                      {formatTimestamp(experiment.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="representations-title" className="space-y-4">
        <div>
          <h3 id="representations-title" className="text-lg font-semibold text-white">
            Available representations
          </h3>
          <p className="mt-1 text-sm text-slate-400">
            Persisted matrices currently discoverable by the backend.
          </p>
        </div>
        {data.representations.length === 0 ? (
          <EmptyState
            title="No representations available"
            description="The API did not discover any approved representations."
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {data.representations.map((representation) => (
              <article
                key={representation.representation_id}
                className="rounded-xl border border-slate-800 bg-slate-900/60 p-5"
              >
                <h4 className="font-semibold text-white">
                  {representationDisplayLabel(representation.representation_id)}
                </h4>
                <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
                  <div>
                    <dt className="text-slate-500">Reduced feature representation</dt>
                    <dd className="mt-1 text-slate-200">
                      {representation.feature_count.toLocaleString()} dimensions
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Component count</dt>
                    <dd className="mt-1 text-slate-200">
                      {representation.component_count}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Explained variance</dt>
                    <dd className="mt-1 text-slate-200">
                      {(representation.explained_variance_ratio * 100).toFixed(2)}%
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Processing duration</dt>
                    <dd className="mt-1 text-slate-200">
                      {representation.processing_duration_seconds.toFixed(2)} s
                    </dd>
                  </div>
                </dl>
              </article>
            ))}
          </div>
        )}
      </section>
    </section>
  );
}
