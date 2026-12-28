export type Severity = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO";
export type Verdict = "APPROVE" | "REQUEST_CHANGES" | "COMMENT";
export type Verification = "confirmed" | "rejected" | "uncertain" | "unverified";

export interface Label {
  name: string;
  color: string;
}

export interface Status {
  version: string;
  github: { login: string | null; error: string | null };
  llm: { provider: string; model: string };
  review_language: string;
}

export interface LanguageShare {
  name: string;
  color: string | null;
  bytes: number;
  share: number;
}

export interface RepoOverview {
  full_name: string;
  description: string | null;
  url: string;
  homepage: string | null;
  private: boolean;
  archived: boolean;
  created_at: string;
  pushed_at: string | null;
  disk_kb: number;
  stars: number;
  forks: number;
  watchers: number;
  license: string | null;
  default_branch: string | null;
  commits: number | null;
  languages: LanguageShare[];
  pulls: { open: number; merged: number; closed: number };
  issues: { open: number; closed: number };
  participation: { all: number[]; owner: number[] } | null;
  gitshield: { reviews: number; submitted: number; draft_issues: number };
}

export type CiState = "success" | "failure" | "pending" | "none";

export interface Risk {
  score: number;
  level: "low" | "medium" | "high";
  factors: { label: string; points: number }[];
}

export interface Dependency {
  package: string;
  from: string | null;
  to: string | null;
  change: "major" | "minor" | "patch" | "unknown";
  group: boolean;
  bot: boolean;
}

/** Risk, CI and dependency info the backend attaches to every open PR. */
export interface PrInsights {
  risk: Risk | null;
  ci: CiState;
  dependency: Dependency | null;
  /** Verdict of a cached CI diagnosis when CI is failing: who is to blame. */
  ci_blame?: CiBlame | null;
}

export interface BatchResult {
  number: number;
  status: "approved" | "skipped" | "failed";
  reason?: string;
  url?: string;
  review_id?: number;
}

export interface Repo {
  full_name: string;
  owner: string;
  name: string;
  description: string | null;
  url: string;
  private: boolean;
  archived: boolean;
  fork: boolean;
  pushed_at: string | null;
  stars: number;
  permission: string;
  language: { name: string; color: string } | null;
  default_branch: string | null;
  /** Checks on the latest commit of the default branch. */
  ci: CiState;
  last_commit: { message: string; date: string } | null;
  open_prs: number;
  open_issues: number;
  merged_prs: number;
  forks: number;
  languages: LanguageShare[];
  reviews: number;
  submitted_reviews: number;
  draft_issues: number;
  last_review_at: string | null;
}

export interface PullSummary extends PrInsights {
  number: number;
  title: string;
  url: string;
  state: string;
  draft: boolean;
  author: string;
  author_avatar: string;
  created_at: string;
  updated_at: string;
  head_ref: string;
  base_ref: string;
  head_sha: string;
  labels: Label[];
  review: {
    id: number;
    status: ReviewStatus;
    verdict: Verdict;
    open_comments: number;
    outdated: boolean;
    created_at: string;
  } | null;
}

export interface IssueComment {
  id: number;
  author: string;
  author_avatar: string | null;
  body: string;
  created_at: string;
  url: string;
}

export interface IssueDetail extends Issue {
  body: string;
  thread: IssueComment[];
}

export interface IssuePatch {
  title?: string;
  body?: string;
  state?: "open" | "closed";
  state_reason?: "completed" | "not_planned" | "reopened";
  labels?: string[];
  assignees?: string[];
}

export type MergeMethod = "squash" | "merge" | "rebase";

/** What the user may do in a repository, and the values its forms offer. */
export interface RepoOptions {
  can_push: boolean;
  can_triage: boolean;
  can_admin: boolean;
  archived: boolean;
  has_issues: boolean;
  merge_methods: MergeMethod[];
  delete_branch_on_merge: boolean;
  labels: Label[];
  assignees: string[];
}

/** A git clone on this computer. */
export interface LocalClone {
  folder: string;
  path: string;
  repo: string | null;
  branch: string | null;
  upstream: string | null;
  ahead: number;
  behind: number;
  changes: number;
  fetched_at: string | null;
  error: string | null;
}

/** Commits per project on its default branch, by anyone, for the last 12 weeks. */
export interface Pulse {
  /** First day of each 7-day window, oldest first; the last window ends today. */
  weeks: string[];
  repos: Record<string, number[]>;
  /** GitHub has no numbers for these (yet): unknown, not zero. */
  missing: string[];
}

export interface LocalStatus {
  enabled: boolean;
  root: string | null;
  clones: LocalClone[];
}

export interface Issue {
  number: number;
  title: string;
  url: string;
  state: string;
  author: string;
  comments: number;
  created_at: string;
  updated_at: string;
  labels: Label[];
  assignees: string[];
}

export interface DraftIssue {
  id: number;
  repo: string;
  review_id: number | null;
  comment_id: number | null;
  title: string;
  body: string;
  severity: Severity;
  status: "draft" | "opened" | "dismissed";
  github_issue_number: number | null;
  github_issue_url: string | null;
  created_at: string;
}

export type ReviewStatus = "running" | "ready" | "failed" | "submitted";
export type StepStatus = "pending" | "running" | "done" | "skipped" | "failed";

export interface ProgressStep {
  key: "fetch" | "scan" | "ai_review" | "verify" | "approve" | "submit";
  label: string;
  status: StepStatus;
  detail: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ReviewComment {
  id: number;
  review_id: number;
  source: "scanner" | "llm" | "carried";
  path: string;
  line: number | null;
  in_diff: boolean;
  severity: Severity;
  category: string;
  title: string;
  body: string;
  suggestion: string | null;
  rule_id: string | null;
  verification: Verification;
  verification_note: string;
  included: boolean;
  fix_pr_url?: string | null;
}

export interface FixPreview {
  path: string;
  start_line: number;
  end_line: number;
  original: string;
  replacement: string;
  explanation: string;
  diff: string;
  base_branch: string;
  head_sha: string;
  branch: string;
  can_push: boolean;
  reason: string | null;
  changed: boolean;
}

export interface Followup {
  id: number;
  prev_comment_id: number | null;
  path: string;
  old_line: number | null;
  new_line: number | null;
  severity: Severity;
  title: string;
  status: "fixed" | "still_open" | "unclear";
  note: string;
}

export interface Review {
  id: number;
  repo: string;
  pr_number: number;
  head_sha: string;
  status: ReviewStatus;
  error: string | null;
  summary: string;
  verdict: Verdict;
  recommended_verdict: Verdict | null;
  verifier_notes: string;
  provider: string;
  model: string;
  skipped_files: { path: string; reason: string }[];
  stats: Record<string, number>;
  github_review_url: string | null;
  created_at: string;
  submitted_at: string | null;
  progress: ProgressStep[];
  mode: "full" | "incremental";
  base_sha: string | null;
  followups: Followup[];
  comments: ReviewComment[];
}

export interface PullDetail extends PrInsights {
  number: number;
  title: string;
  body: string;
  url: string;
  state: string;
  merged: boolean;
  draft: boolean;
  /** null while GitHub is still computing it. */
  mergeable: boolean | null;
  mergeable_state: string | null;
  author: string;
  head_ref: string;
  base_ref: string;
  head_sha: string;
  additions: number;
  deletions: number;
  changed_files: number;
  files: { path: string; status: string; additions: number; deletions: number; patch: string | null }[];
  reviews: { id: number; status: ReviewStatus; verdict: Verdict; created_at: string; head_sha: string }[];
  latest_review: Review | null;
}

export type InboxKind = "approve" | "failed" | "outdated" | "new" | "running" | "drafts";

export interface InboxItem extends Partial<PrInsights> {
  kind: InboxKind;
  priority: number;
  repo: string;
  pr_number?: number;
  title: string;
  author?: string;
  author_avatar?: string;
  draft?: boolean;
  created_at?: string;
  updated_at: string;
  review_id?: number | null;
  verdict?: Verdict | null;
  open_comments?: number;
  error?: string | null;
  draft_count?: number;
  severities?: Severity[];
}

export interface Inbox {
  items: InboxItem[];
  counts: Partial<Record<InboxKind, number>>;
  actionable: number;
  errors: { repo: string; error: string }[];
  repos_checked: number;
  stale?: boolean;
}

export interface RepoSettings {
  repo: string;
  auto_review: boolean;
  include_drafts: boolean;
}

export type FlowStage = "opened" | "ci" | "review" | "approve" | "merged";
export type RecipeKey = "ci_retry" | "dependency_merge" | "local_update";
export type RecipeMode = "off" | "dry" | "on";
export type RecipeOutcome = "waiting" | "skipped" | "would" | "running" | "done" | "failed";

export interface FlowCard {
  repo: string;
  number: number;
  title: string;
  author: string;
  created_at: string;
  draft: boolean;
  review: InboxKind | "done";
  ci: "success" | "failure" | "pending" | "none";
  ci_blame: string | null;
  dependency: boolean;
  /** What a recipe last said about this exact commit. */
  recipe: { recipe: RecipeKey; mode: "dry" | "on"; outcome: RecipeOutcome; detail: string } | null;
}

export interface FlowMerged {
  repo: string;
  number: number;
  title: string;
  author: string;
  created_at: string;
  merged_at: string;
  automatic: boolean;
}

export interface FlowEvent {
  id: number;
  repo: string;
  recipe: RecipeKey;
  mode: "dry" | "on";
  outcome: RecipeOutcome;
  pr_number: number | null;
  title: string;
  detail: string;
  at: string;
}

export interface Flow {
  days: number;
  stages: Record<Exclude<FlowStage, "merged">, FlowCard[]> & { merged: FlowMerged[] };
  errors: { repo: string; error: string }[];
  stale: boolean;
  /** Repositories where a recipe can act. */
  repos: string[];
  recipes: Partial<Record<RecipeKey, Record<string, "dry" | "on">>>;
  auto_review: string[];
  events: FlowEvent[];
  local_enabled: boolean;
  runner: {
    enabled: boolean;
    interval_sec: number;
    busy: boolean;
    last_run_at: string | null;
    next_run_in_sec: number | null;
    errors: { repo: string; recipe: RecipeKey; error: string }[];
  };
}

export interface Automation {
  enabled: boolean;
  interval_sec: number;
  busy: boolean;
  current: string | null;
  last_run_at: string | null;
  next_run_in_sec: number | null;
  last_error: string | null;
  started_reviews: number;
  repos: string[];
}

export interface MemoryItem {
  id: number;
  repo: string;
  kind: "suppress" | "rule";
  text: string;
  rule_id: string | null;
  path: string | null;
  source_comment_id: number | null;
  active: boolean;
  hits: number;
  created_at: string;
}

export interface StalePull {
  repo: string;
  number: number;
  title: string;
  author: string;
  age_days: number;
  updated_at: string;
}

export interface Metrics {
  days: number;
  sla_days: number;
  repos_checked: number;
  /** Active repos left out because the account has more than the server reads at once. */
  repos_skipped: number;
  /** Repos with more merges in the window than the server pages through; their counts are a floor. */
  truncated: string[];
  errors: { repo: string; error: string }[];
  merge: {
    count: number;
    median_hours: number | null;
    p75_hours: number | null;
    /** The same measures for the period of equal length just before. */
    previous: { count: number; median_hours: number | null };
    by_repo: { repo: string; count: number; median_hours: number | null }[];
    weekly: { week: string; merged: number; median_hours: number | null }[];
  };
  open: {
    count: number;
    median_age_days: number | null;
    over_sla: StalePull[];
    buckets: { label: string; count: number }[];
  };
  gitshield: {
    reviews: number;
    submitted: number;
    failed: number;
    awaiting: number;
    median_ai_seconds: number | null;
    median_approval_minutes: number | null;
    weekly: { week: string; reviews: number }[];
  };
}

export type CiBlame = "pr" | "environment" | "base" | "outdated" | "flaky" | "unknown";

export interface CiJob {
  name: string;
  id: number;
  url: string | null;
  conclusion: string;
  is_actions: boolean;
  pattern?: string | null;
  blame: CiBlame;
  blame_label: string;
  title: string;
  explanation: string;
  suggestion: string;
  evidence?: string;
  excerpt?: string;
  base?: { conclusion: string | null; run_url?: string; at?: string; event?: string; error?: string };
  audit?: { packages: string[]; touched_by_pr: string[] };
}

export interface CiDiagnosis {
  head_sha: string;
  base: string;
  actor: string;
  total_checks: number;
  failed: number;
  passing: number;
  pending: number;
  jobs: CiJob[];
  verdict: { blame: CiBlame | "none"; text: string };
  ai: { summary: string; cause: string; blame: CiBlame; fix_steps: string[]; confidence: string } | null;
  cached_at?: string;
}

export interface Badge {
  id: string;
  name: string;
  description: string;
  icon: string;
  tier: "bronze" | "silver" | "gold";
  target: number;
  value: number;
  earned: boolean;
  earned_at: string | null;
  new: boolean;
}

/** Returned instead of the full object when the server runs with GITSHIELD_GAMIFICATION=off. */
export interface GamificationOff {
  enabled: false;
}

/** The full object carries no `enabled` key (treated as enabled). */
export interface Gamification {
  enabled?: true;
  level: number;
  title: string;
  xp: number;
  level_floor: number;
  next_level_xp: number;
  progress: number;
  streak: { current: number; best: number; today: number; goal: number; at_risk: boolean };
  heatmap: { date: string; count: number }[];
  stats: Record<string, number>;
  badges: Badge[];
  new_badges: Badge[];
}

export type GamificationResponse = GamificationOff | Gamification;

export interface ActivityDay {
  date: string;
  count: number;
}

/** The signed-in user's own contributions over the last year, across all repositories. */
export interface Activity {
  login: string;
  from: string | null;
  to: string | null;
  total: number;
  counts: { commits: number; prs: number; reviews: number; issues: number; restricted: number };
  active_days: number;
  best_day: ActivityDay | null;
  streak: { current: number; longest: number };
  days: ActivityDay[];
  weeks: { week: string; count: number }[];
  /** Monday first. */
  by_weekday: number[];
  repos: { repo: string; private: boolean; commits: number; prs: number; reviews: number; issues: number }[];
  repo_count: number;
  /** Contributions in the last `days` days (today included) and in the `days` before them. */
  recent: { days: number; current: number; previous: number };
  /** Week starts (Mondays) of the 12-week trend, oldest first; the last one may still be running. */
  trend_weeks: string[];
  /** The user's own commits per repository for each of `trend_weeks`. */
  repo_weeks: Record<string, number[]>;
}

/** Fired after every successful write so progress widgets (streak, badges) can refresh. */
export const ACTIVITY_EVENT = "gitshield:activity";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Narrows a gamification response to the full object (a missing `enabled` means enabled). */
export const isGamificationOn = (g: GamificationResponse): g is Gamification => g.enabled !== false;

const UNAUTHORIZED_MESSAGE =
  "Yetkisiz: GITSHIELD_API_TOKEN tanımlı; arayüzü bir kez /?token=<token> ile aç.";

/** Sends one API call. The HttpOnly `gitshield_token` cookie is attached by the same-origin request. */
async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const resp = await fetch(`/api${path}`, {
    method,
    credentials: "same-origin",
    headers: {
      // Required by the server for writes: blocks cross-site (CSRF) requests to the local API.
      "X-GitShield-Client": "web",
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (resp.status === 401) throw new ApiError(401, UNAUTHORIZED_MESSAGE);
  if (!resp.ok) {
    let message = resp.statusText;
    try {
      const data = await resp.json();
      message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(resp.status, message);
  }
  return resp;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const resp = await send(method, path, body);
  if (method !== "GET") window.dispatchEvent(new Event(ACTIVITY_EVENT));
  if (resp.status === 204) return undefined as T;
  return resp.json() as Promise<T>;
}

const repoPath = (fullName: string) => `/repos/${fullName}`;

export const api = {
  inbox: () => request<Inbox>("GET", "/inbox"),
  gamification: () => request<GamificationResponse>("GET", "/gamification"),
  markBadgesSeen: () => request<void>("POST", "/gamification/seen"),
  setDailyGoal: (goal: number) => request<GamificationResponse>("PUT", "/gamification/goal", { goal }),
  ciDiagnosis: (repo: string, n: number, opts: { refresh?: boolean; ai?: boolean } = {}) =>
    request<CiDiagnosis>("GET", `${repoPath(repo)}/pulls/${n}/ci-diagnosis?refresh=${!!opts.refresh}&ai=${!!opts.ai}`),
  rerunJob: (repo: string, jobId: number) =>
    request<{ rerun: number }>("POST", `${repoPath(repo)}/actions/jobs/${jobId}/rerun`),
  metrics: (days: number, slaDays: number) => request<Metrics>("GET", `/metrics?days=${days}&sla_days=${slaDays}`),
  notifications: () => request<{ channels: string[]; app_url: string }>("GET", "/notifications"),
  testNotification: () => request<{ results: Record<string, string> }>("POST", "/notifications/test"),
  fixPreview: (commentId: number) => request<FixPreview>("POST", `/comments/${commentId}/fix/preview`),
  createFix: (commentId: number, start: number, end: number, replacement: string) =>
    request<{ url: string; number: number; branch: string }>("POST", `/comments/${commentId}/fix`,
      { start_line: start, end_line: end, replacement }),
  memory: (repo: string) => request<MemoryItem[]>("GET", `${repoPath(repo)}/memory`),
  addRule: (repo: string, text: string) => request<MemoryItem>("POST", `${repoPath(repo)}/memory`, { text }),
  patchMemory: (id: number, patch: Partial<Pick<MemoryItem, "text" | "active">>) =>
    request<MemoryItem>("PATCH", `/memory/${id}`, patch),
  deleteMemory: (id: number) => send("DELETE", `/memory/${id}`).then(() => undefined),
  suppressComment: (id: number, scope: "file" | "repo") =>
    request<{ memory: MemoryItem; comment: ReviewComment }>("POST", `/comments/${id}/suppress`, { scope }),
  dependencyBatch: (repo: string, numbers: number[], allowMajor = false) =>
    request<{ results: BatchResult[] }>("POST", `${repoPath(repo)}/dependency-batch`,
      { numbers, allow_major: allowMajor }),
  flow: () => request<Flow>("GET", "/flow"),
  setRecipe: (repo: string, recipe: RecipeKey, mode: RecipeMode) =>
    request<{ repo: string; recipe: RecipeKey; mode: RecipeMode }>("PUT", `${repoPath(repo)}/recipes/${recipe}`, { mode }),
  automation: () => request<Automation>("GET", "/automation"),
  runAutomation: () => request<Automation>("POST", "/automation/run"),
  repoSettings: (repo: string) => request<RepoSettings>("GET", `${repoPath(repo)}/settings`),
  setRepoSettings: (repo: string, patch: Partial<Omit<RepoSettings, "repo">>) =>
    request<RepoSettings>("PUT", `${repoPath(repo)}/settings`, patch),
  activity: () => request<Activity>("GET", "/activity"),
  status: () => request<Status>("GET", "/status"),
  repos: (refresh = false) =>
    request<{ login: string; repos: Repo[]; stale?: boolean }>("GET", `/repos${refresh ? "?refresh=true" : ""}`),
  overview: (repo: string) => request<RepoOverview>("GET", `${repoPath(repo)}/overview`),
  pulls: (repo: string) => request<PullSummary[]>("GET", `${repoPath(repo)}/pulls`),
  issues: (repo: string, state: "open" | "closed" = "open") =>
    request<Issue[]>("GET", `${repoPath(repo)}/issues?state=${state}`),
  issue: (repo: string, n: number) => request<IssueDetail>("GET", `${repoPath(repo)}/issues/${n}`),
  createIssue: (repo: string, issue: { title: string; body: string; labels: string[]; assignees: string[] }) =>
    request<Issue>("POST", `${repoPath(repo)}/issues`, issue),
  patchIssue: (repo: string, n: number, patch: IssuePatch) =>
    request<Issue>("PATCH", `${repoPath(repo)}/issues/${n}`, patch),
  commentIssue: (repo: string, n: number, body: string) =>
    request<IssueComment>("POST", `${repoPath(repo)}/issues/${n}/comments`, { body }),
  repoOptions: (repo: string) => request<RepoOptions>("GET", `${repoPath(repo)}/options`),
  patchRepo: (repo: string, patch: { description?: string; homepage?: string; archived?: boolean }) =>
    request<{ description: string | null; homepage: string | null; archived: boolean }>("PATCH", repoPath(repo), patch),
  mergePull: (repo: string, n: number, body: { sha: string; method: MergeMethod; delete_branch: boolean }) =>
    request<{ merged: true; branch_deleted: boolean; branch_error: string | null }>(
      "POST", `${repoPath(repo)}/pulls/${n}/merge`, body),
  setPullState: (repo: string, n: number, state: "open" | "closed") =>
    request<{ state: string }>("POST", `${repoPath(repo)}/pulls/${n}/state`, { state }),
  pulse: () => request<Pulse>("GET", "/pulse"),
  local: () => request<LocalStatus>("GET", "/local"),
  fetchLocal: () => request<LocalStatus>("POST", "/local/fetch"),
  pullLocal: (folder: string) => request<LocalClone>("POST", `/local/${encodeURIComponent(folder)}/pull`),
  draftIssues: (repo: string) => request<DraftIssue[]>("GET", `${repoPath(repo)}/draft-issues?all=true`),
  pull: (repo: string, n: number) => request<PullDetail>("GET", `${repoPath(repo)}/pulls/${n}`),
  startReview: (repo: string, n: number, full = false) =>
    request<{ id: number; status: ReviewStatus }>("POST", `${repoPath(repo)}/pulls/${n}/reviews${full ? "?full=true" : ""}`),
  review: (id: number) => request<Review>("GET", `/reviews/${id}`),
  patchReview: (id: number, patch: Partial<Pick<Review, "summary" | "verdict">>) =>
    request<Review>("PATCH", `/reviews/${id}`, patch),
  patchComment: (id: number, patch: Partial<Pick<ReviewComment, "included" | "title" | "body">>) =>
    request<ReviewComment>("PATCH", `/comments/${id}`, patch),
  commentToIssue: (id: number) => request<DraftIssue>("POST", `/comments/${id}/draft-issue`),
  submitReview: (id: number, event?: Verdict) =>
    request<{ url: string | null; review: Review }>("POST", `/reviews/${id}/submit`, { event }),
  patchDraftIssue: (id: number, patch: Partial<Pick<DraftIssue, "title" | "body">>) =>
    request<DraftIssue>("PATCH", `/draft-issues/${id}`, patch),
  openDraftIssue: (id: number) => request<DraftIssue>("POST", `/draft-issues/${id}/open`),
  dismissDraftIssue: (id: number) => request<DraftIssue>("POST", `/draft-issues/${id}/dismiss`),
};
