import type { ReactNode } from "react";

interface PageStateProps {
  title: string;
  description?: string;
  children?: ReactNode;
}

export function LoadingState({ title }: PageStateProps) {
  return (
    <div
      className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400"
      role="status"
      aria-live="polite"
    >
      <span className="mr-3 inline-block size-2 animate-pulse rounded-full bg-sky-400" />
      {title}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  children,
}: PageStateProps) {
  return (
    <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/30 p-8 text-center">
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      {description && (
        <p className="mx-auto mt-2 max-w-xl text-sm leading-6 text-slate-400">
          {description}
        </p>
      )}
      {children && <div className="mt-5">{children}</div>}
    </div>
  );
}

interface ErrorStateProps extends PageStateProps {
  onRetry?: () => void;
}

export function ErrorState({
  title,
  description,
  onRetry,
}: ErrorStateProps) {
  return (
    <div
      className="rounded-xl border border-rose-900/70 bg-rose-950/30 p-5"
      role="alert"
    >
      <h3 className="text-sm font-semibold text-rose-200">{title}</h3>
      {description && (
        <p className="mt-2 text-sm leading-6 text-rose-200/80">{description}</p>
      )}
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 rounded-lg border border-rose-800 px-3 py-2 text-sm font-medium text-rose-100 hover:bg-rose-900/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-300"
        >
          Try again
        </button>
      )}
    </div>
  );
}
