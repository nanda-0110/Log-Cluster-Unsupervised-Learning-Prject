# Frontend Design

## 1. Experience Direction

The product has two connected experiences with a shared near-black foundation,
restrained cyan/green accents, clear typography, and accessible focus states:

- The public website (`/`) presents the product, its implemented ML pipeline,
  features, technology stack, and links into the workspace. Its responsive
  navigation and anchor links are not wrapped in the analytics sidebar.
- The analytics workspace (`/dashboard` and child routes) uses a compact
  sidebar/topbar shell for API-backed experiment and representation workflows.
  Cards and data tables prioritize readability; green, cyan, amber, and rose
  indicate interactive, healthy, warning, and error states.

The implemented frontend uses React, TypeScript, Vite, Tailwind CSS, and React
Router. Small responsive SVG charts render real cluster counts and noise data;
no charting dependency is required. See [frontend integration](./frontend_integration.md)
for the implemented scope.

## 2. Public Website

The landing page at `/` includes responsive navigation, a product overview,
feature cards, the actual parsing-to-explainability workflow, the project's
technology stack, an about section, and a footer. Its central log-pattern
illustration is conceptual and carries no simulated performance figures.
Anchors scroll to page sections; the dashboard calls to action open `/dashboard`.

## 3. Analytics Workspace Layout

The responsive workspace navigation links Dashboard, Experiments, New
experiment, and Representations. The sidebar is hidden/replaced by compact
navigation at narrow widths. Unavailable product areas are not linked as
implemented pages.

### Page Layout

Workspace pages use a sidebar, compact top navigation, page title/actions,
filter controls where relevant, and scrollable main content. Experiment
details pair lifecycle/configuration panels with metrics, cluster summaries,
charts, and redacted explanation summaries.

## 4. Reusable Components

- `AppShell`, `Sidebar`, `TopBar`, `Breadcrumbs`
- `StatusBadge`, `MetricCard`
- Paginated experiment table and server-side filters
- `EmptyState`, `LoadingState`, `ErrorState`
- API-backed `ClusterDistributionChart` and `NoiseBreakdownChart` SVGs
- `LogPreview`, `NormalizedLog`, `PatternTemplate`
- Side-by-side comparison table for two compatible completed runs

The other components in the future-page descriptions below are design ideas,
not part of the current application.

## 5. State and API Communication

The current API layer uses native `fetch`, a centralized `VITE_API_BASE_URL`, typed Pydantic-compatible contracts, and page-local React state. It does not add a query cache, authentication, request IDs, or 401 refresh behavior; those require corresponding product/API requirements.

UI state remains local. The current dataset and experiment use route parameters and a bounded contextual store. Full cluster assignment arrays are never held globally by default.

## 6. Loading and Error States

The implemented screens provide loading, empty, retryable error, and safe API
error states. Experiment details poll queued/running status. Native SVG charts
use returned cluster/metric fields; the API does not expose a separate chart
aggregation endpoint, cancellation, or durable queue recovery.

## 7. Current Routes and Future Pages

Implemented routes are `/`, `/dashboard`, `/dashboard/experiments`,
`/dashboard/experiments/new`, `/dashboard/experiments/:id`, and
`/dashboard/representations`. The designs below describe future enhancements
and product areas, not currently available workflows.

### 1. Dashboard

- **Purpose:** summarize platform activity and direct users to analysis workflows.
- **Components:** KPI cards, active jobs, latest experiments, recent datasets, anomaly candidates.
- **Information:** dataset count, record count, running jobs, cluster count, latest report.
- **Interactions:** open datasets/experiments, filter history, start upload or experiment.
- **APIs:** datasets, experiments, jobs, reports.
- **Visualizations:** small activity timeline and cluster/experiment status distribution.

### 2. Dataset Explorer

- **Purpose:** manage and inspect uploaded log datasets.
- **Components:** searchable table, dataset detail drawer, record preview, status panel.
- **Information:** name, source checksum, size, record count, status, upload date.
- **Interactions:** search, sort, preview, validate, archive, open preprocessing.
- **APIs:** list/detail/preview/archive datasets and preprocess history.
- **Visualizations:** dataset size/count and processing status charts.

### 3. Upload Logs

- **Purpose:** register or upload HDFS v1 log files only.
- **Components:** drag-drop uploader, metadata form, validation checklist, upload progress.
- **Information:** filename, size, estimated records, encoding, checksum.
- **Interactions:** choose HDFS v1 file, add description, validate HDFS format, cancel, open dataset.
- **APIs:** upload or resumable upload-session endpoints.
- **Visualizations:** bounded upload progress only.

### 4. Clustering Studio

- **Purpose:** configure and launch unsupervised experiments.
- **Components:** parameter sections, sample controls, algorithm selector, preview card.
- **Information:** dataset, sample size, seed, masks, TF-IDF/n-gram, PCA representation/component count, cluster parameters, and available explained-variance metadata.
- **Interactions:** change parameters, run comparison, start/duplicate experiment.
- **APIs:** datasets, preprocessing, experiment creation, job status.
- **Visualizations:** parameter summary and optional 2D preview after completion.

### 5. Experiment Comparison

- **Purpose:** compare unsupervised experiment quality and configurations.
- **Components:** experiment selectors, metric table, parameter diff, cluster-count cards.
- **Information:** silhouette, Davies-Bouldin, Calinski-Harabasz, noise ratio, stability.
- **Interactions:** select experiments, sort metrics, open experiment.
- **APIs:** experiments and comparison endpoint.
- **Visualizations:** grouped bar charts and parallel parameter/metric comparison.

### 6. Pattern Explorer

- **Purpose:** discover recurring normalized templates.
- **Components:** pattern table, template highlighter, support filter, cluster filter.
- **Information:** normalized template, support, confidence, first/last seen, examples.
- **Interactions:** sort/filter, open cluster, inspect examples, export.
- **APIs:** patterns and cluster endpoints.
- **Visualizations:** support ranking and cluster distribution bars.

### 7. Cluster Details

- **Purpose:** investigate one cluster deeply.
- **Components:** summary header, feature ranking, representative table, provenance panel.
- **Information:** cluster size, top terms/n-grams, representative logs, temporal behavior.
- **Interactions:** search within cluster, select records, open anomaly, export.
- **APIs:** cluster detail/records, patterns, temporal data.
- **Visualizations:** top-term chart, cluster volume timeline, projection subplot.

### 8. Anomaly Explorer

- **Purpose:** inspect noise and rare patterns.
- **Components:** ranking table, record detail panel, threshold controls.
- **Information:** anomaly score/rarity, cluster, original and normalized text, and optional distance when the algorithm provides it.
- **Interactions:** set threshold, open record, compare to cluster, import external evaluation.
- **APIs:** anomaly ranking/detail and optional evaluation.
- **Visualizations:** ranked scatter/bar chart and rare-pattern distribution.

### 9. Temporal Analytics

- **Purpose:** identify time-based patterns and bursts.
- **Components:** resolution and date controls, time-series chart, burst table.
- **Information:** bins, cluster volumes, bursts, transitions.
- **Interactions:** select clusters, zoom, compare periods, drill into burst.
- **APIs:** temporal, burst, and transition endpoints.
- **Visualizations:** stacked/line area chart, heatmap, transition Sankey or matrix.

### 10. Semantic Search

- **Purpose:** find similar log records and patterns.
- **Components:** search box, filters, ranked result cards, result detail drawer.
- **Information:** rank, match score, cluster, normalized/original text.
- **Interactions:** search, filter cluster/time, open record, save query.
- **APIs:** experiment semantic search and history.
- **Visualizations:** ranked similarity bars and optional result cluster placement.

### 11. AI Insights

- **Purpose:** present grounded analytical summaries.
- **Components:** insight scope selector, generated summary, evidence panel, request status.
- **Information:** selected findings, confidence caveats, source references.
- **Interactions:** select clusters/period, regenerate, export.
- **APIs:** insights endpoint and experiment result APIs.
- **Visualizations:** supporting charts chosen from existing analytical views.

### 12. Experiment History

- **Purpose:** audit and revisit prior work.
- **Components:** filterable table, configuration drawer, status timeline.
- **Information:** experiment name, algorithm, dataset, metrics, status, creator, date.
- **Interactions:** open, duplicate, compare, archive.
- **APIs:** experiment list/detail and report/compare endpoints.
- **Visualizations:** metrics over time and algorithm distribution.

### 13. Reports

- **Purpose:** generate and distribute analytical reports.
- **Components:** report wizard, section selector, preview, export menu.
- **Information:** title, source experiment, sections, format, status.
- **Interactions:** configure, generate, preview, download, archive.
- **APIs:** report generation/detail/download.
- **Visualizations:** report preview embeds charts and tables.

### 14. Settings

- **Purpose:** manage account and application preferences.
- **Components:** profile form, password form, appearance preferences, API key placeholder.
- **Information:** user profile, role, theme, notification preferences.
- **Interactions:** save profile/password, select theme, manage session.
- **APIs:** current user/profile/password/auth endpoints.
- **Visualizations:** none; status indicators for saved settings.

## 7. Accessibility and Responsiveness

Use semantic HTML, keyboard navigation, visible focus states, WCAG-aware contrast, icon labels, and chart text alternatives. Desktop is the primary layout. At medium widths the sidebar collapses, at small widths navigation becomes a drawer, tables become horizontally scrollable or switch to cards, and charts use bounded responsive heights.
