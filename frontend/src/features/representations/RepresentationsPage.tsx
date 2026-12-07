import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../../components/ui/PageState";
import { listRepresentations } from "../../services/api/experiments";
import type { Representation } from "../../types/api";
import { representationDisplayLabel } from "../experiments/format";

function messageFrom(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Representations could not be loaded.";
}

function Checksum({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd
        className="mt-1 break-all font-mono text-[11px] leading-5 text-slate-300"
        title={value}
      >
        {value}
      </dd>
    </div>
  );
}

export function RepresentationsPage() {
  const [representations, setRepresentations] = useState<Representation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [requestNumber, setRequestNumber] = useState(0);

  useEffect(() => {
    let active = true;
    listRepresentations()
      .then((items) => {
        if (active) {
          setRepresentations(items);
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

  return (
    <section aria-labelledby="representations-title" className="space-y-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold tracking-[0.16em] text-cyan-200">
            DATA CATALOG
          </p>
          <h2
            id="representations-title"
            className="mt-3 text-3xl font-semibold tracking-tight text-white"
          >
            Representations
          </h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            Persisted inputs currently discovered by the backend and available for
            bounded experiments.
          </p>
        </div>
        <Link
          to="/dashboard/experiments/new"
          className="inline-flex w-fit items-center border border-cyan-200/30 bg-cyan-200 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-200"
        >
          Create experiment
        </Link>
      </div>

      {loading ? (
        <LoadingState title="Discovering representations…" />
      ) : error ? (
        <ErrorState
          title="Representation catalog is unavailable"
          description={error}
          onRetry={retry}
        />
      ) : !representations || representations.length === 0 ? (
        <EmptyState
          title="No representations available"
          description="The backend did not discover any approved representation artifacts."
        />
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-slate-500" aria-live="polite">
            {representations.length} discovered{" "}
            {representations.length === 1 ? "representation" : "representations"}
          </p>
          <div className="grid gap-4 xl:grid-cols-2">
            {representations.map((representation) => (
              <article
                key={representation.representation_id}
                className="border border-white/[0.09] bg-[#0b1017] p-5 sm:p-6"
              >
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="min-w-0">
                    <h3 className="break-all font-mono text-sm font-medium text-white">
                      {representationDisplayLabel(representation.representation_id)}
                    </h3>
                    <p className="mt-2 text-xs text-slate-500">
                      Component count: {representation.component_count.toLocaleString()}
                    </p>
                    <p className="mt-1 text-xs text-slate-400">
                      Representation type: Approved Reduced Feature Representation
                    </p>
                  </div>
                  <span className="inline-flex items-center gap-2 border border-emerald-300/15 bg-emerald-300/[0.06] px-2.5 py-1.5 text-[11px] text-emerald-200">
                    <span
                      className="size-1.5 rounded-full bg-emerald-300"
                      aria-hidden="true"
                    />
                    Discovered
                  </span>
                </div>

                <dl className="mt-6 grid grid-cols-2 gap-4 border-y border-white/[0.07] py-4 text-sm">
                  <div>
                    <dt className="text-xs text-slate-500">Shape</dt>
                    <dd className="mt-1 font-mono text-slate-200">
                      {representation.row_count.toLocaleString()} ×{" "}
                      {representation.feature_count.toLocaleString()}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-slate-500">Rows available</dt>
                    <dd className="mt-1 text-slate-200">
                      {representation.row_count.toLocaleString()}
                    </dd>
                  </div>
                </dl>

                <details className="group mt-4">
                  <summary className="cursor-pointer list-none text-xs font-medium text-cyan-200 marker:hidden hover:text-white focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cyan-200">
                    <span className="group-open:hidden">View artifact checksums</span>
                    <span className="hidden group-open:inline">
                      Hide artifact checksums
                    </span>
                  </summary>
                  <dl className="mt-4 grid gap-4 border-t border-white/[0.07] pt-4">
                    <Checksum
                      label="Matrix SHA-256"
                      value={representation.matrix_checksum}
                    />
                    <Checksum
                      label="Artifact manifest SHA-256"
                      value={representation.artifact_manifest_checksum}
                    />
                  </dl>
                </details>
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
