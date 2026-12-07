import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <main className="flex min-h-screen items-center bg-[#080b10] px-5 text-slate-100">
      <div className="mx-auto w-full max-w-3xl border-l-2 border-cyan-200/60 py-4 pl-6 sm:pl-10">
        <p className="font-mono text-xs tracking-[0.2em] text-cyan-200">404 · NOT FOUND</p>
        <h1 className="mt-5 text-4xl font-semibold tracking-tight text-white sm:text-5xl">
          This page isn’t in the pattern.
        </h1>
        <p className="mt-4 max-w-xl text-sm leading-7 text-slate-400">
          The address may be outdated or the page may have moved. Return to the
          product site or open the analytics workspace.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link
            to="/"
            className="border border-white/15 px-4 py-3 text-sm font-medium text-slate-100 hover:border-white/30"
          >
            Go home
          </Link>
          <Link
            to="/dashboard"
            className="bg-cyan-200 px-4 py-3 text-sm font-semibold text-slate-950 hover:bg-cyan-100"
          >
            Open dashboard
          </Link>
        </div>
      </div>
    </main>
  );
}
