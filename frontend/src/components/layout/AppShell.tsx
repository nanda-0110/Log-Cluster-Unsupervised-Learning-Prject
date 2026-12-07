import type { ReactNode } from "react";

import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

interface AppShellProps {
  children: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  return (
    <div className="min-h-screen bg-[#080b10] text-slate-100">
      <Sidebar />
      <div className="min-h-screen md:pl-64">
        <TopBar />
        <main className="mx-auto w-full max-w-7xl px-5 py-7 md:px-8 md:py-10">
          {children}
        </main>
      </div>
    </div>
  );
}
