"use client";

import { useCallback, useEffect, useState } from "react";
import {
  ConversationDetails,
  ConversationListItem,
  getConversation,
  getConversations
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
  return "bg-slate-100 text-slate-700";
}

function formatTime(value: string | null): string {
  if (!value) return "Time unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Time unavailable" : date.toLocaleString();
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
      className={`w-full border-b border-line px-4 py-4 text-left hover:bg-slate-50 ${
        isSelected ? "border-l-[3px] border-l-primary bg-blue-50" : ""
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

export default function ConversationsPage() {
  const [items, setItems] = useState<ConversationListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [conversation, setConversation] = useState<ConversationDetails | null>(
    null
  );
  const [channel, setChannel] = useState<"" | "web" | "email">("");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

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
    const refreshDetail = async () => {
      try {
        const result = await getConversation(selectedId);
        if (active) setConversation(result);
      } catch (loadError) {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load this conversation."
          );
        }
      }
    };
    const initialLoad = window.setTimeout(() => void refreshDetail(), 0);
    const timer = window.setInterval(() => void refreshDetail(), REFRESH_INTERVAL_MS);
    return () => {
      active = false;
      window.clearTimeout(initialLoad);
      window.clearInterval(timer);
    };
  }, [selectedId]);

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const selectedConversation =
    conversation?.id === selectedId ? conversation : null;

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
            Live inbox · refreshes every 5 seconds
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
                className="flex-1 space-y-4 overflow-y-auto bg-slate-50/60 p-5"
                aria-live="polite"
                aria-label="Conversation messages"
              >
                {selectedConversation.messages.map((message) => (
                  <article
                    key={message.id}
                    className={`max-w-[85%] rounded-xl border p-4 ${
                      message.sender === "customer"
                        ? "border-line bg-white"
                        : "ml-auto border-blue-100 bg-blue-50"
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
                    <p className="mt-2 text-[11px] capitalize text-muted">
                      {message.status.replaceAll("_", " ")}
                    </p>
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
