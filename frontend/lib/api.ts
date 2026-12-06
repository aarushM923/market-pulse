// Typed client for the FastAPI backend. Every page loads its data through these functions.

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type Point = { date: string; value: number };

export type SeriesData = {
  id: string;
  title: string;
  units: string;
  transform: "level" | "yoy" | "diff";
  points: Point[];
  latest: Point | null;
};

export type ToneRow = {
  statement_id: number;
  meeting_date: string;
  is_scheduled: boolean;
  score: number;
  confidence: number | null;
  rate_decision: "hike" | "cut" | "hold" | "other" | null;
  reason: string | null;
  url: string;
  dict_score: number | null; // word-count baseline (SPEC 8.6)
};

export type StatementDetail = {
  id: number;
  meeting_date: string;
  is_scheduled: boolean;
  url: string;
  clean_text: string;
  score: number | null;
  confidence: number | null;
  rate_decision: string | null;
  reason: string | null;
  model: string | null;
  dict_score: number | null;
  dict_terms: Record<string, number> | null;
};

type Agreement = { agreement: number | null; agree: number; n: number };
type Prediction = {
  n: number;
  r_llm: number | null;
  r_dict: number | null;
  difference: number | null;
  ci_low: number | null;
  ci_high: number | null;
  llm_beats_dictionary: boolean | null;
};

export type ToneBaseline = {
  id: number;
  run_at: string;
  params: { dict_version: string; hawkish: string[]; dovish: string[] };
  metrics: {
    statements: number;
    coverage: { matched: number; share: number | null };
    spearman: { rho: number | null; p: number | null; n: number };
    decisions: { hike: number; cut: number; hold: number };
    sign_agreement: { dictionary: Agreement; llm: Agreement };
    prediction: { next_day: Prediction; same_day: Prediction };
  };
};

export type ToneQuality = {
  scored: number;
  sign_agreement: number;
  sign_agreement_n: number;
  anchors: Record<string, boolean>;
};

export type Metrics = {
  n: number;
  pearson_r: number | null;
  pearson_p: number | null;
  spearman_rho: number | null;
  spearman_p: number | null;
  hit_rate: number | null;
  hit_rate_p: number | null;
  hits: number;
  hit_n: number;
  slope_bps_per_unit: number | null;
  slope_ci_low: number | null;
  slope_ci_high: number | null;
  // Robustness tests (SPEC 8.2.1)
  nw_lag: number;
  nw_slope: number | null;
  nw_se: number | null;
  nw_t: number | null;
  nw_p: number | null;
  permutation_p: number | null;
};

export type HolmRow = {
  sample: string;
  window: "next_day" | "same_day";
  pearson_p: number | null;
  holm_p: number | null;
  significant: boolean;
};

export type OutOfSample = {
  train_end: string;
  n_train: number;
  n_test: number;
  intercept: number | null;
  slope: number | null;
  r2_oos: number | null;
  hit_rate: number | null;
  hits: number;
  hit_n: number;
  hit_rate_p: number | null;
};

export type BacktestRow = {
  meeting_date: string;
  is_scheduled: boolean;
  tone: number;
  prev_tone: number;
  tone_shift: number;
  same_day_bps: number | null;
  next_day_bps: number | null;
  next_trading_day: string | null;
};

export type Backtest = {
  id: number;
  run_at: string;
  params: Record<string, unknown>;
  metrics: {
    next_day: Metrics;
    same_day: Metrics;
    subperiods: Record<string, { next_day: Metrics; same_day: Metrics }>;
    skipped: { meeting_date: string; reason: string }[];
    // Missing on runs made before the robustness tests existed.
    holm?: HolmRow[];
    out_of_sample?: OutOfSample;
  };
  rows: BacktestRow[];
};

export type TaylorRow = {
  month: string;
  core_pce_yoy: number;
  unemployment: number;
  u_star: number;
  u_star_carried: boolean;
  taylor_rate: number;
  actual_rate: number | null;
  gap: number | null;
};

type Est = { estimate: number; se: number };

export type TaylorSample = {
  n: number;
  first_month: string | null;
  last_month: string | null;
  too_few_months: boolean;
  undefined: boolean;
  rho_in_expected_range: boolean | null;
  r2: number | null;
  reduced: Record<"c" | "rho" | "b_pi" | "b_x", Est & { p: number | null }> | null;
  long_run: Record<"alpha" | "beta" | "gamma", Est> | null;
};

export type TaylorEstimate = {
  run_at: string;
  samples: Record<string, TaylorSample>;
  rolling: {
    window_end: string;
    n: number;
    rho: number | null;
    rho_se: number | null;
    beta: number | null;
    beta_se: number | null;
    gamma: number | null;
    gamma_se: number | null;
  }[];
  implied: { month: string; implied: number | null }[];
};

export type AlertRow = {
  date: string;
  spread_bps: number;
  change_bps: number;
  kind: string;
  notified_at: string | null;
  channel: string | null;
};

export type CurveEventTest = {
  factor: "level" | "slope" | "curvature";
  window: "same_day" | "next_day";
  n: number;
  pearson_r: number | null;
  pearson_p: number | null;
  nw_slope: number | null;
  nw_p: number | null;
  holm_p: number | null;
  significant: boolean;
};

export type Curve = {
  id: number;
  run_at: string;
  maturities: string[];
  loadings: Record<"level" | "slope" | "curvature", number[]>;
  explained_variance: number[];
  metrics: {
    n_days: number;
    first_day: string;
    last_day: string;
    top3_share: number;
    sanity_ok: boolean;
    subsample_end: string;
    subsample_cosine: Record<string, number | null>;
    event_tests: CurveEventTest[] | null;
    skipped: { meeting_date: string; reason: string }[];
    note: string | null;
  };
  history: { date: string; level: number; slope: number; curvature: number }[];
};

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export type SeriesQuery = {
  start?: string;
  transform?: "level" | "yoy" | "diff";
  maxPoints?: number;
};

export function getSeries(id: string, q: SeriesQuery = {}): Promise<SeriesData> {
  const params = new URLSearchParams();
  if (q.start) params.set("start", q.start);
  if (q.transform) params.set("transform", q.transform);
  if (q.maxPoints) params.set("max_points", String(q.maxPoints));
  return get(`/api/series/${id}?${params}`);
}

export const getTone = () => get<ToneRow[]>("/api/tone");
export const getToneQuality = () => get<ToneQuality>("/api/tone/quality");
export const getToneBaseline = () => get<ToneBaseline>("/api/tone/baseline");
export const getStatement = (id: number) => get<StatementDetail>(`/api/statements/${id}`);
export const getBacktest = () => get<Backtest>("/api/backtest");
export const getTaylor = () => get<TaylorRow[]>("/api/taylor");
export const getTaylorEstimate = () => get<TaylorEstimate>("/api/taylor/estimate");
export const getCurve = () => get<Curve>("/api/curve");

export function getAlerts(q: { kind?: string; start?: string; end?: string } = {}) {
  const params = new URLSearchParams();
  Object.entries(q).forEach(([k, v]) => v && params.set(k, v));
  return get<AlertRow[]>(`/api/alerts?${params}`);
}
