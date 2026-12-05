"use client";

import { useEffect, useState } from "react";

import { FeedbackStats, getFeedbackStats } from "@/lib/api";

function errorText(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Unable to load feedback learning status.";
}

function formatLastRun(value: string | null): string {
  if (!value) return "Not run yet";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Unavailable"
    : `${date.toLocaleString("en-GB", { timeZone: "UTC" })} UTC`;
}

export function FeedbackLearningCard() {
  const [stats, setStats] = useState<FeedbackStats | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadId, setReloadId] = useState(0);

  useEffect(() => {
    let active = true;
    const load = async () => {
      setIsLoading(true);
      setError("");
      try {
        const result = await getFeedbackStats();
        if (active) setStats(result);
      } catch (loadError) {
        if (active) {
          setStats(null);
          setError(errorText(loadError));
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
  }, [reloadId]);

  return (
    <article className="mt-6 rounded-xl border border-line bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-ink">Feedback learning</h2>
          <p className="mt-1 text-sm text-muted">
            De-identified examples are retrieved for similar Support and Orders
            requests; Escalation reviews are excluded. The learn job creates
            review-only rule suggestions and does not add examples to this pool.
          </p>
        </div>
        {error ? (
          <button
            className="rounded-lg border border-line px-3 py-2 text-sm font-semibold text-primary hover:bg-stone-50"
            onClick={() => setReloadId((current) => current + 1)}
            type="button"
          >
            Retry
          </button>
        ) : null}
      </div>

      {isLoading ? (
        <p className="mt-4 text-sm text-muted" role="status">
          Loading feedback learning status…
        </p>
      ) : error ? (
        <p className="mt-4 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : stats ? (
        <>
          <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div>
              <p className="text-xs font-bold uppercase tracking-wide text-muted">
                Examples in retrieval pool
              </p>
              <p className="mt-1 text-xl font-bold text-ink">
                {stats.learning_examples_in_use}
              </p>
            </div>
            <div>
              <p className="text-xs font-bold uppercase tracking-wide text-muted">
                Per-prompt limit
              </p>
              <p className="mt-1 text-xl font-bold text-ink">
                {stats.max_examples_per_prompt}
              </p>
            </div>
            <div>
              <p className="text-xs font-bold uppercase tracking-wide text-muted">
                Training-eligible reviews
              </p>
              <p className="mt-1 text-xl font-bold text-ink">
                {stats.training_eligible_count}
              </p>
            </div>
            <div>
              <p className="text-xs font-bold uppercase tracking-wide text-muted">
                Last learn run
              </p>
              <p className="mt-1 text-sm font-semibold text-ink">
                {formatLastRun(stats.last_learn_run)}
              </p>
            </div>
          </div>
          <p className="mt-4 text-xs text-muted">
            Reviews: {stats.counts.approved} approved, {stats.counts.edited}{" "}
            edited, {stats.counts.rejected} rejected. Suggested prompt rules
            remain inactive until an administrator copies approved bullets to
            the approved rules file.
          </p>
        </>
      ) : null}
    </article>
  );
}
