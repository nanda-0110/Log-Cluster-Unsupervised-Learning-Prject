import type { ExperimentStatus } from "../../types/api";

const statusStyles: Record<ExperimentStatus, string> = {
  queued: "border-amber-800 bg-amber-950/50 text-amber-200",
  running: "border-sky-800 bg-sky-950/50 text-sky-200",
  completed: "border-emerald-800 bg-emerald-950/50 text-emerald-200",
  failed: "border-rose-800 bg-rose-950/50 text-rose-200",
};

export function StatusBadge({ status }: { status: ExperimentStatus }) {
  return (
    <span
      className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-medium capitalize ${statusStyles[status]}`}
    >
      {status}
    </span>
  );
}
