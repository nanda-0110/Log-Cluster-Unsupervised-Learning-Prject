import { NavLink } from "react-router-dom";

const mobileLinkClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-2 py-1 text-xs font-medium ${
    isActive ? "bg-emerald-400/10 text-emerald-300" : "text-slate-400"
  }`;

export function TopBar() {
  return (
    <header className="sticky top-0 z-10 border-b border-slate-800 bg-slate-950/95 px-5 backdrop-blur md:px-8">
      <div className="flex min-h-16 items-center justify-between">
        <div>
          <p className="text-xs text-slate-500">ANALYTICS WORKSPACE</p>
          <h1 className="text-sm font-medium text-slate-200">
            HDFS v1 · Pattern discovery
          </h1>
        </div>
        <div className="flex items-center gap-3">
          <span className="hidden text-xs text-slate-500 sm:inline">
            Local single-user mode
          </span>
          <NavLink
            to="/"
            className="hidden border border-slate-700 px-3 py-2 text-xs font-medium text-slate-300 hover:border-cyan-200/40 hover:text-cyan-100 sm:inline-flex"
          >
            Public site
          </NavLink>
        </div>
      </div>
      <nav
        aria-label="Workspace navigation"
        className="flex gap-2 overflow-x-auto pb-3 md:hidden"
      >
        <NavLink to="/dashboard" end className={mobileLinkClass}>
          Dashboard
        </NavLink>
        <NavLink to="/dashboard/experiments" className={mobileLinkClass}>
          Experiments
        </NavLink>
        <NavLink to="/dashboard/experiments/new" className={mobileLinkClass}>
          New experiment
        </NavLink>
        <NavLink to="/dashboard/representations" className={mobileLinkClass}>
          Representations
        </NavLink>
        <NavLink to="/dashboard/privacy" className={mobileLinkClass}>
          Privacy Guardian
        </NavLink>
        <NavLink to="/dashboard/log-intelligence" className={mobileLinkClass}>
          Log Intelligence
        </NavLink>
        <NavLink to="/" className={mobileLinkClass}>
          Public site
        </NavLink>
      </nav>
    </header>
  );
}
