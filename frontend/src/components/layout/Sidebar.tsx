import { NavLink } from "react-router-dom";

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `flex items-center rounded-lg px-3 py-2.5 text-sm font-medium transition ${
    isActive
      ? "bg-emerald-400/10 text-emerald-300"
      : "text-slate-400 hover:bg-slate-900 hover:text-slate-100"
  }`;

export function Sidebar() {
  return (
    <aside className="fixed inset-y-0 left-0 z-10 hidden w-64 border-r border-slate-800 bg-slate-950 md:block">
      <div className="flex h-16 items-center gap-3 border-b border-slate-800 px-6">
        <span className="size-2.5 rounded-full bg-emerald-400" aria-hidden="true" />
        <NavLink
          to="/"
          className="text-sm font-semibold tracking-wide text-white"
          aria-label="Log - Cluster home"
        >
          LOG <span className="text-slate-500">/</span> CLUSTER
        </NavLink>
      </div>
      <nav aria-label="Main navigation" className="space-y-1 p-4">
        <NavLink to="/dashboard" end className={linkClass}>
          Dashboard
        </NavLink>
        <NavLink to="/dashboard/experiments" className={linkClass}>
          Experiments
        </NavLink>
        <NavLink to="/dashboard/experiments/new" className={linkClass}>
          New experiment
        </NavLink>
        <NavLink to="/dashboard/representations" className={linkClass}>
          Representations
        </NavLink>
        <NavLink to="/dashboard/privacy" className={linkClass}>
          Privacy Guardian
        </NavLink>
        <NavLink to="/dashboard/log-intelligence" className={linkClass}>
          Log Intelligence
        </NavLink>
      </nav>
      <div className="absolute inset-x-0 bottom-0 border-t border-slate-800 px-6 py-4">
        <p className="text-xs text-slate-500">HDFS v1 workspace</p>
        <p className="mt-1 text-xs text-slate-600">Local single-user mode</p>
      </div>
    </aside>
  );
}
