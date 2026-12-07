import { useState } from "react";
import { Link } from "react-router-dom";

const navigationItems = [
  { label: "Home", id: "home" },
  { label: "Features", id: "features" },
  { label: "How it works", id: "how-it-works" },
  { label: "Technology", id: "technology" },
  { label: "About", id: "about" },
];

const features = [
  {
    number: "01",
    title: "Log pattern discovery",
    description:
      "Group structurally similar events from the approved HDFS v1 source without using anomaly labels.",
    accent: "text-cyan-300",
  },
  {
    number: "02",
    title: "TF-IDF feature engineering",
    description:
      "Represent normalized log messages as sparse term-weight features before dimensionality reduction.",
    accent: "text-blue-300",
  },
  {
    number: "03",
    title: "Dimensionality reduction",
    description:
      "Use the approved reduced feature representation to create bounded inputs for downstream clustering.",
    accent: "text-violet-300",
  },
  {
    number: "04",
    title: "Multiple clustering algorithms",
    description:
      "Run supported K-Means, MiniBatch K-Means, DBSCAN, Agglomerative, or HDBSCAN experiments.",
    accent: "text-emerald-300",
  },
  {
    number: "05",
    title: "Cluster evaluation",
    description:
      "Review available silhouette, Davies–Bouldin, Calinski–Harabasz, cluster-size, and noise metrics.",
    accent: "text-amber-300",
  },
  {
    number: "06",
    title: "Explainable results",
    description:
      "Inspect cluster profiles, meaningful terms, and masked summaries without exposing raw identities.",
    accent: "text-sky-300",
  },
];

const pipeline = [
  "Raw HDFS logs",
  "Parsing & preprocessing",
  "Feature engineering",
  "TF-IDF",
  "Reduced features",
  "Clustering",
  "Evaluation",
  "Explainability",
];

const technologies = [
  "Python",
  "FastAPI",
  "Scikit-learn",
  "NumPy",
  "SciPy",
  "SQLite",
  "SQLAlchemy",
  "React",
  "TypeScript",
  "Vite",
];

function ProductMark() {
  return (
    <span className="flex items-center gap-2.5">
      <span className="relative grid size-8 place-items-center rounded-lg border border-cyan-300/30 bg-cyan-300/10">
        <span className="size-2 rounded-full bg-cyan-200" />
        <span className="absolute left-1.5 top-1.5 size-1 rounded-full bg-emerald-300" />
        <span className="absolute bottom-1.5 right-1.5 size-1 rounded-full bg-blue-300" />
      </span>
      <span className="text-sm font-semibold tracking-[0.12em] text-white">
        LOG <span className="text-slate-600">/</span> CLUSTER
      </span>
    </span>
  );
}

export function LandingPage() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [activeSection, setActiveSection] = useState("home");

  const selectSection = (section: string) => {
    setActiveSection(section);
    setMobileOpen(false);
  };

  const navClass = (section: string) =>
    `text-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cyan-300 ${
      activeSection === section ? "text-white" : "text-slate-400 hover:text-white"
    }`;

  return (
    <div className="min-h-screen overflow-hidden bg-[#080b10] text-slate-100">
      <header className="sticky top-0 z-30 border-b border-white/[0.07] bg-[#080b10]/90 backdrop-blur-xl">
        <div className="mx-auto flex h-[4.5rem] max-w-7xl items-center justify-between px-5 sm:px-8">
          <a
            href="#home"
            aria-label="Log - Cluster home"
            onClick={() => selectSection("home")}
          >
            <ProductMark />
          </a>

          <nav
            aria-label="Primary navigation"
            className="hidden items-center gap-7 md:flex"
          >
            {navigationItems.map((item) => (
              <a
                key={item.id}
                href={`#${item.id}`}
                aria-current={activeSection === item.id ? "location" : undefined}
                className={navClass(item.id)}
                onClick={() => selectSection(item.id)}
              >
                {item.label}
              </a>
            ))}
          </nav>

          <div className="flex items-center gap-3">
            <Link
              to="/dashboard"
              className="hidden items-center gap-2 border border-cyan-200/30 bg-cyan-200 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-200 sm:inline-flex"
            >
              Open Dashboard
              <ArrowIcon />
            </Link>
            <button
              type="button"
              aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
              aria-expanded={mobileOpen}
              aria-controls="mobile-navigation"
              onClick={() => setMobileOpen((open) => !open)}
              className="grid size-10 place-items-center border border-white/10 text-slate-200 hover:border-white/25 md:hidden"
            >
              <MenuIcon open={mobileOpen} />
            </button>
          </div>
        </div>

        {mobileOpen && (
          <nav
            id="mobile-navigation"
            aria-label="Mobile navigation"
            className="border-t border-white/[0.07] px-5 py-4 md:hidden"
          >
            <div className="mx-auto flex max-w-7xl flex-col gap-1">
              {navigationItems.map((item) => (
                <a
                  key={item.id}
                  href={`#${item.id}`}
                  aria-current={activeSection === item.id ? "location" : undefined}
                  className={`px-3 py-3 ${navClass(item.id)}`}
                  onClick={() => selectSection(item.id)}
                >
                  {item.label}
                </a>
              ))}
              <Link
                to="/dashboard"
                onClick={() => setMobileOpen(false)}
                className="mt-2 inline-flex items-center justify-center gap-2 bg-cyan-200 px-4 py-3 text-sm font-semibold text-slate-950"
              >
                Open Dashboard
                <ArrowIcon />
              </Link>
            </div>
          </nav>
        )}
      </header>

      <main>
        <section
          id="home"
          aria-labelledby="hero-title"
          className="relative isolate scroll-mt-24"
        >
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 -z-10"
            style={{
              background:
                "radial-gradient(ellipse at 75% 15%, rgba(14,116,144,.18), transparent 38%), radial-gradient(ellipse at 10% 70%, rgba(30,64,175,.12), transparent 40%)",
            }}
          />
          <div className="mx-auto grid min-h-[660px] max-w-7xl items-center gap-14 px-5 py-20 sm:px-8 lg:grid-cols-[1.05fr_.95fr] lg:py-28">
            <div className="max-w-2xl">
              <p className="inline-flex items-center gap-2 border border-cyan-200/15 bg-cyan-200/[0.06] px-3 py-1.5 text-xs font-medium tracking-wide text-cyan-100">
                <span className="size-1.5 rounded-full bg-emerald-300" />
                UNSUPERVISED LOG INTELLIGENCE
              </p>
              <h1
                id="hero-title"
                className="mt-7 max-w-2xl text-5xl font-semibold leading-[1.06] tracking-[-0.045em] text-white sm:text-6xl lg:text-7xl"
              >
                Turn raw logs into{" "}
                <span className="text-cyan-200">meaningful intelligence.</span>
              </h1>
              <p className="mt-6 max-w-xl text-base leading-7 text-slate-400 sm:text-lg sm:leading-8">
                Discover hidden patterns in large-scale system logs using unsupervised
                machine learning, clustering, and explainable analytics.
              </p>
              <div className="mt-9 flex flex-col gap-3 sm:flex-row">
                <Link
                  to="/dashboard"
                  className="inline-flex items-center justify-center gap-2 bg-cyan-200 px-5 py-3.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-200"
                >
                  Explore Dashboard
                  <ArrowIcon />
                </Link>
                <a
                  href="#features"
                  onClick={() => selectSection("features")}
                  className="inline-flex items-center justify-center border border-white/15 px-5 py-3.5 text-sm font-medium text-slate-200 transition hover:border-white/30 hover:bg-white/[0.03] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-200"
                >
                  Explore Features
                </a>
              </div>
              <p className="mt-8 text-xs leading-5 text-slate-500">
                Built around the approved HDFS v1 dataset. No anomaly labels are used to
                train or shape unsupervised clusters.
              </p>
            </div>

            <DiscoveryIllustration />
          </div>
        </section>

        <section
          id="overview"
          aria-labelledby="overview-title"
          className="scroll-mt-24 border-y border-white/[0.07] bg-white/[0.018]"
        >
          <div className="mx-auto grid max-w-7xl gap-12 px-5 py-20 sm:px-8 lg:grid-cols-[.8fr_1.2fr] lg:py-24">
            <div>
              <p className="text-xs font-semibold tracking-[0.18em] text-cyan-200">
                PRODUCT OVERVIEW
              </p>
              <h2
                id="overview-title"
                className="mt-4 max-w-md text-3xl font-semibold tracking-tight text-white sm:text-4xl"
              >
                From noisy event streams to explainable groups.
              </h2>
              <p className="mt-5 max-w-lg text-sm leading-7 text-slate-400">
                Log - Cluster provides a bounded workflow for parsing and normalizing
                HDFS events, building TF-IDF and reduced feature representations, and
                exploring clusters with their evaluation and explanation summaries.
              </p>
              <Link
                to="/dashboard"
                className="mt-7 inline-flex items-center gap-2 text-sm font-semibold text-cyan-200 hover:text-white"
              >
                View the analytics workspace
                <ArrowIcon />
              </Link>
            </div>
            <div className="grid gap-px border border-white/[0.08] bg-white/[0.08] sm:grid-cols-2">
              {[
                [
                  "01",
                  "Prepare",
                  "Parse and normalize messages into consistent event features.",
                ],
                [
                  "02",
                  "Represent",
                  "Create sparse TF-IDF features and persisted reduced representations.",
                ],
                [
                  "03",
                  "Discover",
                  "Cluster bounded samples with supported unsupervised methods.",
                ],
                [
                  "04",
                  "Understand",
                  "Review measured quality, noise, and masked explanations.",
                ],
              ].map(([number, title, description]) => (
                <article key={number} className="bg-[#0b1017] p-6 sm:p-7">
                  <p className="font-mono text-xs text-cyan-200/75">{number}</p>
                  <h3 className="mt-5 text-lg font-medium text-white">{title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-400">{description}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section
          id="features"
          aria-labelledby="features-title"
          className="scroll-mt-24"
        >
          <div className="mx-auto max-w-7xl px-5 py-20 sm:px-8 lg:py-24">
            <SectionHeading
              eyebrow="CAPABILITIES"
              title="A complete path from parsing to interpretation."
              description="Each stage is grounded in the existing ML engine and the backend's bounded experiment API."
              id="features-title"
            />
            <div className="mt-12 grid gap-x-10 gap-y-0 md:grid-cols-2 xl:grid-cols-3">
              {features.map((feature) => (
                <article key={feature.number} className="border-t border-white/10 py-7">
                  <p className={`font-mono text-xs ${feature.accent}`}>
                    {feature.number}
                  </p>
                  <h3 className="mt-4 text-lg font-medium text-white">
                    {feature.title}
                  </h3>
                  <p className="mt-2 max-w-sm text-sm leading-6 text-slate-400">
                    {feature.description}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section
          id="how-it-works"
          aria-labelledby="workflow-title"
          className="scroll-mt-24 border-y border-white/[0.07] bg-[#0b1017]"
        >
          <div className="mx-auto max-w-7xl px-5 py-20 sm:px-8 lg:py-24">
            <SectionHeading
              eyebrow="THE WORKFLOW"
              title="A transparent, end-to-end ML pipeline."
              description="The platform follows the implemented HDFS v1 processing and analysis sequence."
              id="workflow-title"
            />
            <ol className="mt-12 grid border-l border-cyan-200/30 sm:grid-cols-2 sm:border-l-0 lg:grid-cols-4">
              {pipeline.map((step, index) => (
                <li
                  key={step}
                  className="relative border-b border-white/[0.07] py-5 pl-7 sm:border-l sm:pl-6 lg:py-7"
                >
                  <span
                    aria-hidden="true"
                    className="absolute -left-[5px] top-7 size-2 rounded-full bg-cyan-200 sm:left-[-5px]"
                  />
                  <p className="font-mono text-[11px] tracking-wide text-slate-500">
                    STAGE {String(index + 1).padStart(2, "0")}
                  </p>
                  <h3 className="mt-2 text-sm font-medium text-slate-100">{step}</h3>
                  {index < pipeline.length - 1 && (
                    <span
                      aria-hidden="true"
                      className="absolute right-5 top-7 hidden text-cyan-200/50 lg:block"
                    >
                      →
                    </span>
                  )}
                </li>
              ))}
            </ol>
            <p className="mt-5 text-xs leading-5 text-slate-500">
              Anomaly labels are not inputs to unsupervised training or feature
              engineering.
            </p>
          </div>
        </section>

        <section
          id="technology"
          aria-labelledby="technology-title"
          className="scroll-mt-24"
        >
          <div className="mx-auto grid max-w-7xl gap-10 px-5 py-20 sm:px-8 lg:grid-cols-[.75fr_1.25fr] lg:py-24">
            <div>
              <p className="text-xs font-semibold tracking-[0.18em] text-cyan-200">
                TECHNOLOGY
              </p>
              <h2
                id="technology-title"
                className="mt-4 text-3xl font-semibold tracking-tight text-white sm:text-4xl"
              >
                A practical, inspectable stack.
              </h2>
              <p className="mt-4 max-w-md text-sm leading-7 text-slate-400">
                Existing Python ML services and a typed web client, connected through
                the project's FastAPI contracts.
              </p>
            </div>
            <ul className="grid grid-cols-2 border-l border-t border-white/10 sm:grid-cols-3 lg:grid-cols-5">
              {technologies.map((technology, index) => (
                <li
                  key={technology}
                  className="flex min-h-20 items-center gap-3 border-b border-r border-white/10 px-4 py-4 text-sm text-slate-200"
                >
                  <span className="font-mono text-[10px] text-slate-600">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  {technology}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section
          id="about"
          aria-labelledby="about-title"
          className="scroll-mt-24 border-t border-white/[0.07] bg-white/[0.018]"
        >
          <div className="mx-auto flex max-w-7xl flex-col gap-8 px-5 py-20 sm:px-8 md:flex-row md:items-end md:justify-between lg:py-24">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold tracking-[0.18em] text-cyan-200">
                ABOUT THE PROJECT
              </p>
              <h2
                id="about-title"
                className="mt-4 text-3xl font-semibold tracking-tight text-white sm:text-4xl"
              >
                Built to make log analysis more discoverable.
              </h2>
              <p className="mt-4 text-sm leading-7 text-slate-400">
                Log - Cluster is an unsupervised log pattern discovery and intelligence
                platform. Its current input scope is the LogHub HDFS v1 dataset, with
                local metadata storage and separate filesystem artifacts for ML outputs.
              </p>
            </div>
            <Link
              to="/dashboard"
              className="inline-flex w-fit shrink-0 items-center gap-2 border border-white/15 px-5 py-3 text-sm font-medium text-white transition hover:border-cyan-200/50 hover:text-cyan-100"
            >
              Open analytics workspace
              <ArrowIcon />
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-white/[0.08] bg-[#06080c]">
        <div className="mx-auto grid max-w-7xl gap-10 px-5 py-12 sm:px-8 md:grid-cols-[1fr_auto_auto]">
          <div className="max-w-sm">
            <a href="#home" onClick={() => selectSection("home")}>
              <ProductMark />
            </a>
            <p className="mt-4 text-sm leading-6 text-slate-500">
              Unsupervised log pattern discovery and explainable analytics for HDFS v1.
            </p>
          </div>
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Explore
            </h2>
            <ul className="mt-4 space-y-3 text-sm text-slate-500">
              {navigationItems.map((item) => (
                <li key={item.id}>
                  <a
                    href={`#${item.id}`}
                    className="hover:text-white"
                    onClick={() => selectSection(item.id)}
                  >
                    {item.label}
                  </a>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Workspace
            </h2>
            <Link
              to="/dashboard"
              className="mt-4 inline-flex items-center gap-2 text-sm text-slate-500 hover:text-cyan-100"
            >
              Open Dashboard
              <ArrowIcon />
            </Link>
            <p className="mt-5 max-w-[190px] text-xs leading-5 text-slate-600">
              Python · FastAPI · Scikit-learn · React · TypeScript
            </p>
          </div>
        </div>
        <div className="border-t border-white/[0.06]">
          <p className="mx-auto max-w-7xl px-5 py-4 text-xs text-slate-600 sm:px-8">
            © 2026 Log - Cluster
          </p>
        </div>
      </footer>
    </div>
  );
}

function SectionHeading({
  eyebrow,
  title,
  description,
  id,
}: {
  eyebrow: string;
  title: string;
  description: string;
  id: string;
}) {
  return (
    <div className="max-w-2xl">
      <p className="text-xs font-semibold tracking-[0.18em] text-cyan-200">{eyebrow}</p>
      <h2
        id={id}
        className="mt-4 text-3xl font-semibold tracking-tight text-white sm:text-4xl"
      >
        {title}
      </h2>
      <p className="mt-4 text-sm leading-7 text-slate-400">{description}</p>
    </div>
  );
}

function DiscoveryIllustration() {
  return (
    <div
      role="img"
      aria-label="Illustration of log signals being grouped into patterns"
      className="relative mx-auto w-full max-w-[570px] border border-white/10 bg-[#0b1017] p-5 shadow-[0_30px_100px_rgba(0,0,0,.35)] sm:p-7"
    >
      <div className="flex items-center justify-between border-b border-white/[0.08] pb-4">
        <div>
          <p className="text-xs font-medium text-slate-200">Pattern discovery</p>
          <p className="mt-1 text-[11px] text-slate-500">Illustrative workflow</p>
        </div>
        <span className="inline-flex items-center gap-2 text-[10px] uppercase tracking-wider text-emerald-200">
          <span className="size-1.5 rounded-full bg-emerald-300" />
          Unsupervised
        </span>
      </div>

      <div className="mt-6 grid gap-4">
        <div className="border border-white/[0.08] bg-black/20 p-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium text-slate-400">SOURCE EVENTS</p>
            <span className="font-mono text-[10px] text-slate-600">HDFS v1</span>
          </div>
          <div className="mt-3 space-y-2 font-mono text-[11px]">
            <p className="text-slate-400">
              <span className="text-rose-300">ERROR</span> · block transfer failed ·
              node …
            </p>
            <p className="text-slate-500">
              <span className="text-amber-200">WARN</span> · retry requested · node …
            </p>
            <p className="text-slate-500">
              <span className="text-sky-200">INFO</span> · block transfer complete ·
              node …
            </p>
          </div>
        </div>

        <div className="grid items-center gap-3 sm:grid-cols-[1fr_auto_1fr]">
          <div className="border border-cyan-200/15 bg-cyan-200/[0.04] p-4">
            <p className="text-[10px] font-medium tracking-wider text-cyan-100/80">
              NORMALIZED FEATURES
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {["severity", "operation", "message terms", "reduced features"].map(
                (item) => (
                  <span
                    key={item}
                    className="border border-cyan-100/10 px-2 py-1 text-[10px] text-slate-300"
                  >
                    {item}
                  </span>
                ),
              )}
            </div>
          </div>
          <span aria-hidden="true" className="hidden text-cyan-200/60 sm:block">
            →
          </span>
          <div className="border border-emerald-200/15 bg-emerald-200/[0.035] p-4">
            <p className="text-[10px] font-medium tracking-wider text-emerald-100/80">
              DISCOVERED GROUPS
            </p>
            <div className="mt-3 flex items-center gap-2">
              <span className="size-7 rounded-full border border-cyan-200/30 bg-cyan-200/10" />
              <span className="size-9 rounded-full border border-emerald-200/30 bg-emerald-200/10" />
              <span className="size-6 rounded-full border border-violet-200/30 bg-violet-200/10" />
              <span className="ml-auto text-[10px] text-slate-500">patterns</span>
            </div>
          </div>
        </div>
      </div>
      <p className="mt-5 border-t border-white/[0.08] pt-4 text-[10px] leading-5 text-slate-600">
        Conceptual illustration only — actual groups and metrics come from completed API
        experiments.
      </p>
    </div>
  );
}

function ArrowIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      className="size-4 fill-none stroke-current"
    >
      <path d="M3 8h9M8 3l5 5-5 5" strokeWidth="1.5" />
    </svg>
  );
}

function MenuIcon({ open }: { open: boolean }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 20 20"
      className="size-5 fill-none stroke-current"
    >
      {open ? (
        <path d="m5 5 10 10M15 5 5 15" strokeWidth="1.5" />
      ) : (
        <path d="M3 5h14M3 10h14M3 15h14" strokeWidth="1.5" />
      )}
    </svg>
  );
}
