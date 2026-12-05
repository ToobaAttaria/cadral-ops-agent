"use client";

import { useCallback, useEffect, useState } from "react";
import {
  approveMessage,
  ConversationDetails,
  ConversationListItem,
  ConversationMessage,
  ConversationReplyTrace,
  editMessage,
  getConversationTraces,
  getConversations,
  rejectMessage,
  ReviewActionResponse,
  subscribeToConversation
} from "@/lib/api";

const PAGE_SIZE = 20;
const REFRESH_INTERVAL_MS = 5000;

function statusLabel(status: string): string {
  if (status === "pending_review") return "Pending approval";
  if (status === "escalated") return "Escalated";
  if (status === "resolved" || status === "closed") return "Resolved";
  if (status === "failed") return "Failed";
  return "Open";
}

function statusStyle(status: string): string {
  if (status === "pending_review") return "bg-amber-50 text-amber-800";
  if (status === "escalated") return "bg-red-50 text-red-700";
  if (status === "resolved" || status === "closed") {
    return "bg-emerald-50 text-emerald-700";
  }
  if (status === "failed") return "bg-red-50 text-red-700";
  return "bg-stone-100 text-stone-700";
}

function formatTime(value: string | null): string {
  if (!value) return "Time unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Time unavailable"
    : date.toLocaleString("en-GB", { timeZone: "Europe/London" });
}

function messageStatusStyle(status: string): string {
  if (status === "sent") return "bg-emerald-50 text-emerald-700";
  if (status === "failed" || status === "rejected") {
    return "bg-red-50 text-red-700";
  }
  if (status === "pending" || status === "queued") {
    return "bg-amber-50 text-amber-800";
  }
  return "bg-stone-100 text-stone-700";
}

function ConversationRow({
  conversation,
  isSelected,
  onSelect
}: {
  conversation: ConversationListItem;
  isSelected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={isSelected}
      onClick={onSelect}
      className={`w-full border-b border-line px-4 py-4 text-left hover:bg-stone-50 ${
        isSelected ? "border-l-[3px] border-l-primary bg-primary/10" : ""
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="truncate font-semibold text-ink">
          {conversation.customer?.display_name ?? "Anonymous customer"}
        </p>
        <span
          className={`shrink-0 rounded-full px-2 py-1 text-[11px] font-bold ${statusStyle(
            conversation.status
          )}`}
        >
          {statusLabel(conversation.status)}
        </span>
      </div>
      <p className="mt-2 line-clamp-2 text-sm text-secondary">
        {conversation.last_message_preview || "No messages yet"}
      </p>
      <div className="mt-3 flex items-center justify-between gap-2 text-xs text-muted">
        <span className="rounded border border-line px-2 py-1 uppercase">
          {conversation.channel === "email" ? "Email" : "Web"}
        </span>
        <time dateTime={conversation.updated_at ?? undefined}>
          {formatTime(conversation.updated_at)}
        </time>
      </div>
    </button>
  );
}

function TracePanel({
  trace,
  isLoading,
  error
}: {
  trace: ConversationReplyTrace | undefined;
  isLoading: boolean;
  error: string;
}) {
  if (error) {
    return (
      <p className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger" role="alert">
        Trace unavailable: {error}
      </p>
    );
  }
  if (!trace) {
    return (
      <p className="mt-4 text-xs text-muted">
        {isLoading ? "Loading agent trace…" : "No agent trace was recorded."}
      </p>
    );
  }

  return (
    <details
      aria-label="Agent trace"
      className="mt-4 rounded-lg border border-line bg-white/80 p-3"
    >
      <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-accent">
        Agent trace ·{" "}
        {trace.specialist?.agent ?? trace.router?.agent ?? "Agent unavailable"}
      </summary>
      <div className="pt-3">
        <div className="grid gap-2 text-xs text-secondary sm:grid-cols-3">
          <p>
            <span className="font-semibold text-ink">Route:</span>{" "}
            {trace.router?.route ?? "Unavailable"} ·{" "}
            {trace.router?.reason ?? "No router reason recorded."}
          </p>
          <p>
            <span className="font-semibold text-ink">Specialist:</span>{" "}
            {trace.specialist?.agent ?? "Unavailable"} ·{" "}
            {trace.specialist?.reason ?? "No specialist reason recorded."}
          </p>
          <p>
            <span className="font-semibold text-ink">
              Latency / cost / tokens:
            </span>{" "}
            {trace.latency_ms} ms ·{" "}
            {trace.estimated_cost_available
              ? `$${(trace.estimated_cost_minor / 100).toFixed(2)}`
              : "Cost unavailable"}{" "}
            · {trace.tokens.total}
          </p>
        </div>

        {trace.tool_calls.length ? (
          <div className="mt-3">
            <h4 className="text-xs font-semibold text-ink">Tools</h4>
            <ul className="mt-1 space-y-2">
              {trace.tool_calls.map((tool, index) => (
                <li
                  key={`${tool.name}-${index}`}
                  className="rounded border border-line bg-stone-50 p-2 text-xs"
                >
                  <p className="font-semibold text-ink">
                    {tool.name} · {tool.status.replaceAll("_", " ")}
                  </p>
                  <p className="mt-1 text-secondary">
                    {tool.arguments_summary}
                  </p>
                  <p className="mt-1 text-muted">{tool.result_summary}</p>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {trace.citations.length ? (
          <div className="mt-3">
            <h4 className="text-xs font-semibold text-ink">Sources</h4>
            <ul className="mt-1 space-y-1 text-xs">
              {trace.citations.map((citation, index) => (
                <li key={citation.chunk_id ?? String(citation.id ?? index)}>
                  {citation.source && /^https?:\/\//i.test(citation.source) ? (
                    <a
                      className="break-all text-primary underline"
                      href={citation.source}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {citation.title ?? citation.source}
                    </a>
                  ) : (
                    citation.title ??
                    citation.source ??
                    citation.chunk_id ??
                    "Source"
                  )}
                  {citation.location || citation.page
                    ? ` · ${citation.location ?? `page ${citation.page}`}`
                    : ""}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        <details className="mt-3 text-xs text-secondary">
          <summary className="cursor-pointer font-semibold text-primary">
            Trace steps
          </summary>
          <ul className="mt-2 space-y-2">
            {trace.steps.map((step, index) => (
              <li key={`${step.agent ?? "step"}-${index}`}>
                <span className="font-semibold text-ink">
                  {step.agent ?? "Agent"} · {step.status}
                </span>
                {step.latency_ms !== null
                  ? ` · ${step.latency_ms} ms`
                  : " · latency unavailable"}
                {step.provider || step.model
                  ? ` · ${[step.provider, step.model].filter(Boolean).join(" / ")}`
                  : ""}
                {step.reason ? <p>{step.reason}</p> : null}
              </li>
            ))}
          </ul>
        </details>
      </div>
    </details>
  );
}

function ReviewControls({ message }: { message: ConversationMessage }) {
  const isSentReply = message.status === "sent";
  const [mode, setMode] = useState<"edit" | "reject" | null>(null);
  const [editText, setEditText] = useState(message.content);
  const [reason, setReason] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");
  const [completed, setCompleted] = useState<ReviewActionResponse | null>(null);

  const runAction = async (
    action: "approve" | "edit" | "reject"
  ) => {
    setIsSaving(true);
    setError("");
    try {
      const result =
        action === "approve"
          ? await approveMessage(message.id)
          : action === "edit"
            ? await editMessage(message.id, editText, reason || undefined)
            : await rejectMessage(message.id, reason);
      setCompleted(result);
      setMode(null);
    } catch (actionError) {
      setError(
        actionError instanceof Error
          ? actionError.message
          : "The review action could not be saved."
      );
    } finally {
      setIsSaving(false);
    }
  };

  if (completed) {
    const deliveryStatus =
      message.status === "pending" ? completed.delivery_status : message.status;
    const outcome =
      isSentReply
        ? completed.action === "edited"
          ? "Correction saved as feedback; the original sent reply was not changed."
          : completed.action === "approved"
            ? "Approval recorded as feedback; the original sent reply was not changed."
            : "Rejection saved as feedback; no additional reply was sent."
        : completed.action === "rejected"
          ? "Reply rejected; nothing was sent."
          : deliveryStatus === "sent"
            ? message.channel === "email"
              ? "Email delivery confirmed."
              : "Customer receipt confirmed."
            : deliveryStatus === "queued"
              ? message.channel === "email"
                ? "Email reply queued."
                : "Web reply queued; awaiting customer receipt."
              : "Reply delivery status is pending.";
    return (
      <div className="mt-3 text-xs text-emerald-700">
        <p className="font-semibold" role="status">
          {outcome} Reviewed by {completed.reviewer_name}.
        </p>
        {completed.action === "edited" ? (
          <details className="mt-2 text-secondary">
            <summary className="cursor-pointer font-semibold text-primary">
              Review changes
            </summary>
            <p className="mt-1 whitespace-pre-wrap break-words">
              Original: {completed.original_text}
            </p>
            <p className="mt-1 whitespace-pre-wrap break-words">
              Final: {completed.final_text}
            </p>
          </details>
        ) : null}
        {completed.action === "rejected" && completed.reason ? (
          <p className="mt-1 text-secondary">
            Rejection reason: {completed.reason}
          </p>
        ) : null}
      </div>
    );
  }
  if (message.review_action) {
    return (
      <p className="mt-3 text-xs text-secondary" role="status">
        Previously reviewed: {message.review_action}.
      </p>
    );
  }
  if (message.status !== "pending" && !isSentReply) return null;

  return (
    <div className="mt-3 border-t border-primary/20 pt-3">
      <p className="text-xs font-semibold text-amber-800">
        {isSentReply
          ? "Already sent. Editing or rejecting records feedback only; it will not change the customer-visible reply or send another message."
          : "Pending approval"}
      </p>
      {error ? (
        <p className="mt-2 text-xs text-danger" role="alert">
          {error}
        </p>
      ) : null}
      {mode === "edit" ? (
        <div className="mt-2 space-y-2">
          <label className="sr-only" htmlFor={`edit-${message.id}`}>
            Edit reply text
          </label>
          <textarea
            id={`edit-${message.id}`}
            className="min-h-24 w-full rounded-lg border border-line bg-white p-2 text-sm text-ink"
            value={editText}
            onChange={(event) => setEditText(event.target.value)}
          />
          <label className="sr-only" htmlFor={`edit-reason-${message.id}`}>
            Edit reason
          </label>
          <input
            id={`edit-reason-${message.id}`}
            className="min-h-10 w-full rounded-lg border border-line bg-white px-2 text-sm text-ink"
            placeholder={
              isSentReply
                ? "Why is this correction needed? (required)"
                : "Optional edit reason"
            }
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <div className="flex gap-2">
            <button
              type="button"
              className="min-h-9 rounded-lg bg-primary px-3 text-xs font-semibold text-white disabled:opacity-60"
              disabled={
                isSaving ||
                !editText.trim() ||
                (isSentReply && !reason.trim())
              }
              onClick={() => void runAction("edit")}
            >
              {isSaving
                ? "Saving…"
                : isSentReply
                  ? "Save feedback"
                  : "Save edit"}
            </button>
            <button
              type="button"
              className="min-h-9 rounded-lg px-3 text-xs font-semibold text-secondary"
              disabled={isSaving}
              onClick={() => setMode(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : mode === "reject" ? (
        <div className="mt-2 space-y-2">
          <label className="sr-only" htmlFor={`reject-reason-${message.id}`}>
            Rejection reason
          </label>
          <textarea
            id={`reject-reason-${message.id}`}
            className="min-h-20 w-full rounded-lg border border-line bg-white p-2 text-sm text-ink"
            placeholder="Why should this reply be rejected?"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <div className="flex gap-2">
            <button
              type="button"
              className="min-h-9 rounded-lg bg-red-700 px-3 text-xs font-semibold text-white disabled:opacity-60"
              disabled={isSaving || !reason.trim()}
              onClick={() => void runAction("reject")}
            >
              {isSaving ? "Saving…" : "Confirm rejection"}
            </button>
            <button
              type="button"
              className="min-h-9 rounded-lg px-3 text-xs font-semibold text-secondary"
              disabled={isSaving}
              onClick={() => {
                setMode(null);
                setReason("");
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-2 flex flex-wrap gap-2">
          {!isSentReply ? (
            <button
              type="button"
              className="min-h-9 rounded-lg bg-emerald-700 px-3 text-xs font-semibold text-white disabled:opacity-60"
              disabled={isSaving}
              onClick={() => void runAction("approve")}
            >
              {isSaving ? "Saving…" : "Approve"}
            </button>
          ) : null}
          <button
            type="button"
            className="min-h-9 rounded-lg border border-primary px-3 text-xs font-semibold text-primary"
            disabled={isSaving}
            onClick={() => setMode("edit")}
          >
            Edit
          </button>
          <button
            type="button"
            className="min-h-9 rounded-lg border border-red-300 px-3 text-xs font-semibold text-red-700"
            disabled={isSaving}
            onClick={() => setMode("reject")}
          >
            Reject
          </button>
        </div>
      )}
    </div>
  );
}

export default function ConversationsPage() {
  const [items, setItems] = useState<ConversationListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [conversation, setConversation] = useState<ConversationDetails | null>(
    null
  );
  const [traces, setTraces] = useState<ConversationReplyTrace[]>([]);
  const [traceError, setTraceError] = useState("");
  const [isTraceLoading, setIsTraceLoading] = useState(false);
  const [channel, setChannel] = useState<"" | "web" | "email">("");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [streamError, setStreamError] = useState("");
  const [streamStatus, setStreamStatus] = useState<
    "connecting" | "connected" | "reconnecting"
  >("connecting");

  const refreshList = useCallback(async () => {
    try {
      const result = await getConversations({
        page,
        limit: PAGE_SIZE,
        status: status || undefined,
        channel: channel || undefined,
        search: search.trim() || undefined
      });
      setItems(result.items);
      setTotal(result.total);
      setSelectedId((current) =>
        current && result.items.some((item) => item.id === current)
          ? current
          : (result.items[0]?.id ?? null)
      );
      setError("");
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : "Unable to load conversations."
      );
    } finally {
      setIsLoading(false);
    }
  }, [channel, page, search, status]);

  useEffect(() => {
    const initialLoad = window.setTimeout(() => void refreshList(), 0);
    const timer = window.setInterval(() => void refreshList(), REFRESH_INTERVAL_MS);
    return () => {
      window.clearTimeout(initialLoad);
      window.clearInterval(timer);
    };
  }, [refreshList]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    const stopStreaming = subscribeToConversation(
      selectedId,
      (snapshot) => {
        if (!active) return;
        setConversation(snapshot);
        setStreamError("");
      },
      (connectionStatus) => {
        if (active) setStreamStatus(connectionStatus);
      },
      (streamError) => {
        if (active) setStreamError(streamError.message);
      }
    );
    const refreshTraces = async () => {
      setIsTraceLoading(true);
      try {
        const result = await getConversationTraces(selectedId);
        if (active) {
          setTraces(result.items);
          setTraceError("");
        }
      } catch (loadError) {
        if (active) {
          setTraceError(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load agent traces."
          );
        }
      } finally {
        if (active) setIsTraceLoading(false);
      }
    };
    const initialLoad = window.setTimeout(() => void refreshTraces(), 0);
    const timer = window.setInterval(
      () => void refreshTraces(),
      REFRESH_INTERVAL_MS
    );
    return () => {
      active = false;
      stopStreaming();
      window.clearTimeout(initialLoad);
      window.clearInterval(timer);
    };
  }, [selectedId]);

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const selectedConversation =
    conversation?.id === selectedId ? conversation : null;
  const displayedStreamStatus = selectedConversation
    ? streamStatus
    : "connecting";
  const tracesByReply = new Map(
    traces.map((trace) => [trace.reply.id, trace])
  );

  return (
    <section>
      <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
        Customer support
      </p>
      <div className="mt-2 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[30px] font-bold leading-[38px] text-ink">
            Conversations
          </h1>
          <p className="mt-1 text-sm text-muted">
            Live inbox · messages update over a live stream; list refreshes every 5 seconds
          </p>
          <p className="mt-1 text-xs text-muted">
            Times shown in UK local time (Europe/London) · Live updates:{" "}
            {displayedStreamStatus}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <label className="sr-only" htmlFor="conversation-search">
            Search conversations
          </label>
          <input
            id="conversation-search"
            className="min-h-10 rounded-lg border border-line bg-white px-3 text-sm text-ink"
            placeholder="Search"
            value={search}
            onChange={(event) => {
              setPage(1);
              setSearch(event.target.value);
            }}
          />
          <label className="sr-only" htmlFor="conversation-channel">
            Filter by channel
          </label>
          <select
            id="conversation-channel"
            className="min-h-10 rounded-lg border border-line bg-white px-3 text-sm text-ink"
            value={channel}
            onChange={(event) => {
              setPage(1);
              setChannel(event.target.value as "" | "web" | "email");
            }}
          >
            <option value="">All channels</option>
            <option value="web">Web</option>
            <option value="email">Email</option>
          </select>
          <label className="sr-only" htmlFor="conversation-status">
            Filter by status
          </label>
          <select
            id="conversation-status"
            className="min-h-10 rounded-lg border border-line bg-white px-3 text-sm text-ink"
            value={status}
            onChange={(event) => {
              setPage(1);
              setStatus(event.target.value);
            }}
          >
            <option value="">All statuses</option>
            <option value="open">Open</option>
            <option value="pending_review">Pending approval</option>
            <option value="escalated">Escalated</option>
            <option value="resolved,closed">Resolved</option>
            <option value="failed">Failed</option>
          </select>
        </div>
      </div>

      {error ? (
        <p className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
      {streamError ? (
        <p
          className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
          role="alert"
        >
          Live conversation updates stopped: {streamError}
        </p>
      ) : null}

      <div className="mt-5 grid min-h-[560px] overflow-hidden rounded-xl border border-line bg-white lg:grid-cols-[320px_minmax(0,1fr)]">
        <aside className="flex min-h-[320px] flex-col border-b border-line lg:border-b-0 lg:border-r">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <h2 className="font-semibold text-ink">Inbox</h2>
            <span className="text-xs text-muted">{total} total</span>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {isLoading ? (
              <p className="p-4 text-sm text-muted">Loading conversations…</p>
            ) : items.length ? (
              items.map((item) => (
                <ConversationRow
                  key={item.id}
                  conversation={item}
                  isSelected={item.id === selectedId}
                  onSelect={() => setSelectedId(item.id)}
                />
              ))
            ) : (
              <p className="p-4 text-sm text-muted">
                No conversations match these filters.
              </p>
            )}
          </div>
          <div className="flex items-center justify-between border-t border-line px-4 py-3 text-sm">
            <button
              type="button"
              className="min-h-10 rounded-lg px-3 font-semibold text-primary disabled:text-muted"
              disabled={page <= 1}
              onClick={() => setPage((current) => Math.max(1, current - 1))}
            >
              Previous
            </button>
            <span className="text-xs text-muted">
              Page {page} of {pageCount}
            </span>
            <button
              type="button"
              className="min-h-10 rounded-lg px-3 font-semibold text-primary disabled:text-muted"
              disabled={page >= pageCount}
              onClick={() => setPage((current) => Math.min(pageCount, current + 1))}
            >
              Next
            </button>
          </div>
        </aside>

        <div className="flex min-h-[560px] min-w-0 flex-col">
          {selectedConversation ? (
            <>
              <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
                <div className="min-w-0">
                  <h2 className="truncate text-lg font-bold text-ink">
                    {selectedConversation.customer?.display_name ??
                      "Anonymous customer"}
                  </h2>
                  <p className="mt-1 text-xs text-muted">
                    Updated {formatTime(selectedConversation.updated_at)}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="rounded border border-line px-2 py-1 text-xs font-semibold uppercase text-secondary">
                    {selectedConversation.channel === "email" ? "Email" : "Web"}
                  </span>
                  <span
                    className={`rounded-full px-3 py-1 text-xs font-bold ${statusStyle(
                      selectedConversation.status
                    )}`}
                  >
                    {statusLabel(selectedConversation.status)}
                  </span>
                </div>
              </header>
              <div
                className="flex-1 space-y-4 overflow-y-auto bg-stone-50/60 p-5"
                aria-live="polite"
                aria-label="Conversation messages"
              >
                {selectedConversation.messages.map((message) => (
                  <article
                    key={message.id}
                    className={`max-w-[85%] rounded-2xl border p-4 shadow-sm ${
                      message.sender === "customer"
                        ? "border-line bg-white"
                        : "ml-auto border-primary/20 bg-primary/10"
                    }`}
                  >
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-3 text-xs text-muted">
                      <span className="font-bold capitalize text-secondary">
                        {message.sender}
                      </span>
                      <time dateTime={message.created_at ?? undefined}>
                        {formatTime(message.created_at)}
                      </time>
                    </div>
                    <p className="whitespace-pre-wrap break-words leading-6 text-ink">
                      {message.content}
                    </p>
                    <p
                      className={`mt-2 inline-flex rounded-full px-2 py-1 text-[11px] font-semibold capitalize ${messageStatusStyle(
                        message.delivery_status
                      )}`}
                    >
                      {message.delivery_status.replaceAll("_", " ")}
                    </p>
                    {message.sender === "assistant" ? (
                      <>
                        <TracePanel
                          trace={tracesByReply.get(message.id)}
                          isLoading={isTraceLoading}
                          error={traceError}
                        />
                        <ReviewControls message={message} />
                      </>
                    ) : null}
                  </article>
                ))}
                {!selectedConversation.messages.length ? (
                  <p className="text-sm text-muted">This conversation has no messages.</p>
                ) : null}
              </div>
            </>
          ) : (
            <div className="flex flex-1 items-center justify-center p-8 text-center">
              <p className="text-sm text-muted">
                {isLoading
                  ? "Loading conversation…"
                  : "Select a conversation to view its messages."}
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
