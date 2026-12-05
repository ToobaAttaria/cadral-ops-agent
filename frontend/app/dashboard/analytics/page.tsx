"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";

import { FeedbackLearningCard } from "@/components/feedback-learning-card";
import {
  AnalyticsSummary,
  AnalyticsTimeseries,
  getAnalyticsSummary,
  getAnalyticsTimeseries
} from "@/lib/api";

type ChartPoint = AnalyticsTimeseries["items"][number] & {
  web_volume: number;
  email_volume: number;
  response_average_plot_ms: number;
  response_p95_plot_ms: number;
  cost_per_conversation_plot_usd: number | null;
};

function rangeForDays(days: number): { from: string; to: string } {
  const to = new Date().toISOString().slice(0, 10);
  const start = new Date(`${to}T00:00:00.000Z`);
  start.setUTCDate(start.getUTCDate() - (days - 1));
  return {
    from: start.toISOString().slice(0, 10),
    to
  };
}

function dateRange(from: string, to: string): string[] {
  if (!from || !to || from > to) return [];
  const current = new Date(`${from}T00:00:00.000Z`);
  const end = new Date(`${to}T00:00:00.000Z`);
  const days: string[] = [];
  while (current <= end) {
    days.push(current.toISOString().slice(0, 10));
    current.setUTCDate(current.getUTCDate() + 1);
  }
  return days;
}

function emptyDay(date: string): AnalyticsTimeseries["items"][number] {
  return {
    date,
    accuracy_percent: null,
    accuracy_status: "not enough feedback yet",
    feedback_count: 0,
    auto_resolution_percent: null,
    auto_resolution_status: "no_conversations",
    conversation_count: 0,
    conversation_volume_by_channel: [],
    total_token_cost_usd: null,
    cost_per_conversation_usd: null,
    token_cost_status: "not available (no token usage recorded)",
    average_response_time_ms: null,
    p95_response_time_ms: null
  };
}

function isRangeForDays(from: string, to: string, days: number): boolean {
  const preset = rangeForDays(days);
  return from === preset.from && to === preset.to;
}

function formatDay(value: string): string {
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short"
  });
}

function formatPercent(value: number | null): string {
  return value === null ? "—" : `${value.toFixed(1)}%`;
}

function formatMilliseconds(value: number | null): string {
  if (value === null) return "—";
  return value >= 1000
    ? `${(value / 1000).toFixed(2)} s`
    : `${value.toFixed(0)} ms`;
}

function formatUsd(value: number | null): string {
  if (value === null) return "—";
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 6
  }).format(value);
}

function formatGbp(value: number): string {
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: "GBP",
    minimumFractionDigits: 2
  }).format(value);
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Unable to load analytics.";
}

function KpiCard({
  label,
  value,
  detail
}: {
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <article className="rounded-xl border border-line bg-white p-5">
      <h2 className="text-xs font-bold uppercase tracking-wide text-muted">
        {label}
      </h2>
      <p className="mt-2 text-2xl font-bold text-ink">{value}</p>
      {detail ? <p className="mt-1 text-xs text-muted">{detail}</p> : null}
    </article>
  );
}

function ChartCard({
  title,
  children,
  emptyMessage,
  detail
}: {
  title: string;
  children: React.ReactNode;
  emptyMessage?: string;
  detail?: string;
}) {
  return (
    <article className="rounded-xl border border-line bg-white p-5">
      <h2 className="mb-4 text-base font-bold text-ink">{title}</h2>
      {detail ? (
        <p className="mb-3 text-xs text-muted">{detail}</p>
      ) : null}
      {emptyMessage ? (
        <p className="flex h-[260px] items-center justify-center text-sm text-muted">
          {emptyMessage}
        </p>
      ) : (
        <div className="h-[260px]">{children}</div>
      )}
    </article>
  );
}

export default function AnalyticsPage() {
  const [initialRange] = useState(() => rangeForDays(7));
  const [fromDate, setFromDate] = useState(initialRange.from);
  const [toDate, setToDate] = useState(initialRange.to);
  const [reloadId, setReloadId] = useState(0);
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [timeseries, setTimeseries] = useState<AnalyticsTimeseries | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  const isRangeValid = Boolean(fromDate && toDate && fromDate <= toDate);

  useEffect(() => {
    if (!isRangeValid) return;
    let active = true;
    const load = async () => {
      setIsLoading(true);
      setError("");
      try {
        const [summaryResult, timeseriesResult] = await Promise.all([
          getAnalyticsSummary(fromDate, toDate),
          getAnalyticsTimeseries(fromDate, toDate)
        ]);
        if (active) {
          setSummary(summaryResult);
          setTimeseries(timeseriesResult);
        }
      } catch (loadError) {
        if (active) {
          setError(errorText(loadError));
          setSummary(null);
          setTimeseries(null);
        }
      } finally {
        if (active) setIsLoading(false);
      }
    };
    const initialLoad = window.setTimeout(() => void load(), 0);
    return () => {
      active = false;
      window.clearTimeout(initialLoad);
    };
  }, [fromDate, isRangeValid, reloadId, toDate]);

  const chartRows = useMemo<ChartPoint[]>(
    () => {
      const pointsByDate = new Map(
        (timeseries?.items ?? []).map((point) => [point.date, point])
      );
      return dateRange(fromDate, toDate).map((date) => {
        const point = pointsByDate.get(date) ?? emptyDay(date);
        const noTokenUsage = point.token_cost_status.includes(
          "no token usage recorded"
        );
        return {
          ...point,
          web_volume:
            point.conversation_volume_by_channel.find(
              (channel) => channel.channel === "web"
            )?.count ?? 0,
          email_volume:
            point.conversation_volume_by_channel.find(
              (channel) => channel.channel === "email"
            )?.count ?? 0,
          response_average_plot_ms: point.average_response_time_ms ?? 0,
          response_p95_plot_ms: point.p95_response_time_ms ?? 0,
          cost_per_conversation_plot_usd:
            point.cost_per_conversation_usd ?? (noTokenUsage ? 0 : null)
        };
      });
    },
    [fromDate, timeseries, toDate]
  );

  const hasAccuracy = chartRows.some((point) => point.accuracy_percent !== null);
  const hasAccuracyReviews = chartRows.some((point) => point.feedback_count > 0);
  const hasCost = chartRows.some(
    (point) => point.cost_per_conversation_usd !== null
  );
  const hasResponseTimes = chartRows.some(
    (point) => point.average_response_time_ms !== null
  );
  const xAxisInterval = Math.max(0, Math.ceil(chartRows.length / 7) - 1);
  const accuracyEmptyMessage = hasAccuracy
    ? undefined
    : hasAccuracyReviews
      ? "No daily points: at least five reviewed replies are needed on a day."
      : "No reviewed replies in this date range.";
  const hasAnyData =
    summary !== null &&
    (summary.conversation_count > 0 ||
      summary.feedback_count > 0 ||
      summary.escalation_count > 0 ||
      summary.refund_count > 0 ||
      summary.average_response_time_ms !== null ||
      (summary.total_token_cost_usd !== null &&
        summary.total_token_cost_usd > 0));

  return (
    <section>
      <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
        Admin
      </p>
      <h1 className="mt-2 text-[30px] font-bold leading-[38px] text-ink">
        Analytics
      </h1>
      <p className="mt-2 max-w-2xl text-sm text-muted">
        Operational performance for the selected UTC date range.
      </p>

      <FeedbackLearningCard />

      <div className="mt-6 flex flex-wrap items-end gap-3 rounded-xl border border-line bg-white p-4">
        <div className="flex items-center gap-2" aria-label="Date range presets">
          {[7, 30].map((days) => {
            const selected = isRangeForDays(fromDate, toDate, days);
            return (
              <button
                aria-pressed={selected}
                className={`min-h-10 rounded-lg border px-3 text-sm font-semibold ${
                  selected
                    ? "border-primary bg-primary/10 text-primary"
                    : "border-line text-secondary hover:bg-stone-50"
                }`}
                key={days}
                onClick={() => {
                  const range = rangeForDays(days);
                  setFromDate(range.from);
                  setToDate(range.to);
                }}
                type="button"
              >
                {days} days
              </button>
            );
          })}
        </div>
        <label className="grid gap-1 text-xs font-semibold text-secondary">
          From
          <input
            aria-label="From date"
            className="h-10 rounded-lg border border-line px-3 text-sm text-ink"
            max={toDate}
            onChange={(event) => setFromDate(event.target.value)}
            type="date"
            value={fromDate}
          />
        </label>
        <label className="grid gap-1 text-xs font-semibold text-secondary">
          To
          <input
            aria-label="To date"
            className="h-10 rounded-lg border border-line px-3 text-sm text-ink"
            min={fromDate}
            onChange={(event) => setToDate(event.target.value)}
            type="date"
            value={toDate}
          />
        </label>
        <p className="pb-2 text-xs text-muted">Dates use UTC day boundaries.</p>
      </div>

      {!isRangeValid ? (
        <p className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900" role="status">
          Select both dates and make sure the start date is on or before the end date.
        </p>
      ) : null}

      {error ? (
        <div
          className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800"
          role="alert"
        >
          <span>{error}</span>
          <button
            className="rounded-lg border border-red-300 px-3 py-2 font-semibold hover:bg-red-100"
            onClick={() => setReloadId((current) => current + 1)}
            type="button"
          >
            Retry
          </button>
        </div>
      ) : null}

      {isLoading && isRangeValid ? (
        <div
          aria-label="Loading analytics"
          className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
          role="status"
        >
          {Array.from({ length: 9 }, (_, index) => (
            <div
              className="h-28 animate-pulse rounded-xl border border-line bg-white"
              key={index}
            />
          ))}
        </div>
      ) : null}

      {!isLoading && isRangeValid && !error && summary && timeseries ? (
        !hasAnyData ? (
          <div className="mt-6 rounded-xl border border-line bg-white p-8 text-center">
            <p className="font-semibold text-ink">No analytics for this range</p>
            <p className="mt-2 text-sm text-muted">
              Try a wider date range. Metrics appear after conversations and
              their traces have been recorded.
            </p>
          </div>
        ) : (
          <>
            <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              <KpiCard
                detail="Share of all conversations with a sent/queued AI reply and no escalation, human review, rejection, failed trace/tool/reply delivery, or failed conversation status. Operational proxy, not customer-confirmed resolution."
                label="Auto-resolution"
                value={
                  summary.auto_resolution_status === "no_conversations"
                    ? "No conversations"
                    : formatPercent(summary.auto_resolution_percent)
                }
              />
              <KpiCard
                label="Average response time"
                value={formatMilliseconds(summary.average_response_time_ms)}
              />
              <KpiCard
                label="P95 response time"
                value={formatMilliseconds(summary.p95_response_time_ms)}
              />
              <KpiCard
                detail={summary.token_cost_status}
                label="Est. cost per conversation"
                value={formatUsd(summary.cost_per_conversation_usd)}
              />
              <KpiCard
                detail={summary.token_cost_status}
                label="Est. total token cost"
                value={formatUsd(summary.total_token_cost_usd)}
              />
              <KpiCard
                detail="Approved / reviewed; edits and rejections count as not approved."
                label="AI accuracy"
                value={
                  summary.ai_accuracy_percent === null
                    ? summary.ai_accuracy_status
                    : formatPercent(summary.ai_accuracy_percent)
                }
              />
              <KpiCard
                detail={formatGbp(summary.refund_total_gbp)}
                label="Refunds"
                value={String(summary.refund_count)}
              />
              <KpiCard
                label="Escalations"
                value={String(summary.escalation_count)}
              />
              <KpiCard
                detail={`Updated ${new Date(summary.updated_at).toLocaleString("en-GB")}`}
                label="Conversations"
                value={String(summary.conversation_count)}
              />
            </div>

            <div className="mt-6 grid gap-4 xl:grid-cols-2">
              <ChartCard
                emptyMessage={
                  summary.top_issues.length
                    ? undefined
                    : "No routed messages in this date range."
                }
                detail="Counts use router categories (support, orders, escalation), not extracted customer topics."
                title="Top issues by router category"
              >
                <ResponsiveContainer height="100%" width="100%">
                  <BarChart data={summary.top_issues} layout="vertical">
                    <CartesianGrid stroke="#e8ded3" strokeDasharray="3 3" />
                    <XAxis allowDecimals={false} type="number" />
                    <YAxis
                      dataKey="issue"
                      tickFormatter={(value: string) =>
                        value.charAt(0).toUpperCase() + value.slice(1)
                      }
                      type="category"
                      width={100}
                    />
                    <Tooltip
                      formatter={(value) => [Number(value), "Conversations"]}
                    />
                    <Bar dataKey="count" fill="#28776F" name="Conversations" />
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>

              <ChartCard
                emptyMessage={accuracyEmptyMessage}
                title="AI accuracy over time"
              >
                <ResponsiveContainer height="100%" width="100%">
                  <LineChart data={chartRows}>
                    <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="date"
                      height={42}
                      interval={xAxisInterval}
                      label={{ value: "Date", position: "insideBottom", offset: -4 }}
                      tickFormatter={formatDay}
                    />
                    <YAxis
                      domain={[0, 100]}
                      label={{ value: "Accuracy", angle: -90, position: "insideLeft" }}
                      tickFormatter={(value: number) => `${value}%`}
                    />
                    <Tooltip
                      labelFormatter={(value) => formatDay(String(value))}
                      formatter={(value) => [
                        value === null ? "Not enough feedback" : `${Number(value).toFixed(1)}%`,
                        "Accuracy"
                      ]}
                    />
                    <Line
                      connectNulls={false}
                      dataKey="accuracy_percent"
                      dot={{ r: 4 }}
                      name="Accuracy"
                      stroke="#0891b2"
                      strokeWidth={2}
                      type="monotone"
                    />
                  </LineChart>
                </ResponsiveContainer>
              </ChartCard>

              <ChartCard
                detail="Missing dates are shown as zero conversations."
                title="Conversation volume by channel"
              >
                <ResponsiveContainer height="100%" width="100%">
                  <BarChart data={chartRows}>
                    <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="date"
                      height={42}
                      interval={xAxisInterval}
                      label={{ value: "Date", position: "insideBottom", offset: -4 }}
                      tickFormatter={formatDay}
                    />
                    <YAxis
                      allowDecimals={false}
                      label={{ value: "Conversations", angle: -90, position: "insideLeft" }}
                    />
                    <Tooltip
                      labelFormatter={(value) => formatDay(String(value))}
                      formatter={(value, name) => [
                        `${Number(value)} conversations`,
                        String(name)
                      ]}
                    />
                    <Legend />
                    <Bar dataKey="web_volume" fill="#2563eb" name="Web" />
                    <Bar dataKey="email_volume" fill="#0891b2" name="Email" />
                  </BarChart>
                </ResponsiveContainer>
              </ChartCard>

              <ChartCard
                emptyMessage={
                  hasCost
                    ? undefined
                    : "Cost is unavailable until token pricing is configured and usage is recorded."
                }
                detail="No-token-usage days show $0; unknown pricing stays unavailable."
                title="Cost per conversation"
              >
                <ResponsiveContainer height="100%" width="100%">
                  <LineChart data={chartRows}>
                    <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="date"
                      height={42}
                      interval={xAxisInterval}
                      label={{ value: "Date", position: "insideBottom", offset: -4 }}
                      tickFormatter={formatDay}
                    />
                    <YAxis
                      label={{
                        value: "USD per conversation",
                        angle: -90,
                        position: "insideLeft"
                      }}
                      tickFormatter={(value: number) => formatUsd(value)}
                    />
                    <Tooltip
                      labelFormatter={(value) => formatDay(String(value))}
                      formatter={(value) => [
                        value === null
                          ? "Unavailable"
                          : formatUsd(Number(value)),
                        "Per conversation"
                      ]}
                    />
                    <Line
                      connectNulls={false}
                      dataKey="cost_per_conversation_plot_usd"
                      dot={{ r: 4 }}
                      name="USD"
                      stroke="#7c3aed"
                      strokeWidth={2}
                      type="monotone"
                    />
                  </LineChart>
                </ResponsiveContainer>
              </ChartCard>

              <ChartCard
                emptyMessage={
                  hasResponseTimes
                    ? undefined
                    : "No completed response traces in this date range."
                }
                detail="Days without completed traces are plotted at 0 ms."
                title="Response time"
              >
                <ResponsiveContainer height="100%" width="100%">
                  <LineChart data={chartRows}>
                    <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="date"
                      height={42}
                      interval={xAxisInterval}
                      label={{ value: "Date", position: "insideBottom", offset: -4 }}
                      tickFormatter={formatDay}
                    />
                    <YAxis
                      label={{
                        value: "Response time",
                        angle: -90,
                        position: "insideLeft"
                      }}
                      tickFormatter={(value: number) => formatMilliseconds(value)}
                    />
                    <Tooltip
                      labelFormatter={(value) => formatDay(String(value))}
                      formatter={(value, name) => [
                        value === null ? "—" : formatMilliseconds(Number(value)),
                        name === "Average" ? "Average" : "P95"
                      ]}
                    />
                    <Legend />
                    <Line
                      connectNulls={false}
                      dataKey="response_average_plot_ms"
                      dot={{ r: 4 }}
                      name="Average"
                      stroke="#059669"
                      strokeWidth={2}
                      type="monotone"
                    />
                    <Line
                      connectNulls={false}
                      dataKey="response_p95_plot_ms"
                      dot={{ r: 4 }}
                      name="P95"
                      stroke="#d97706"
                      strokeWidth={2}
                      type="monotone"
                    />
                  </LineChart>
                </ResponsiveContainer>
              </ChartCard>
            </div>
          </>
        )
      ) : null}
    </section>
  );
}
