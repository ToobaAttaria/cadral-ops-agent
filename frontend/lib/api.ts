export type PublicUser = {
  id: string;
  email: string;
  display_name: string;
  role: "admin" | "agent";
  is_active: boolean;
};

export type ConversationListItem = {
  id: string;
  customer: { id: string; display_name: string } | null;
  channel: "web" | "email";
  status: string;
  assigned_user_id: string | null;
  last_message_preview: string;
  last_message_at: string | null;
  created_at: string | null;
  updated_at: string | null;
};

export type ConversationMessage = {
  id: string;
  sender: string;
  role: string;
  content: string;
  channel: "web" | "email";
  status: string;
  delivery_status: string;
  review_action: "approved" | "edited" | "rejected" | null;
  created_at: string | null;
};

export type ConversationDetails = {
  id: string;
  customer: {
    id: string;
    external_reference: string;
    display_name: string;
    risk_tier: string;
  } | null;
  channel: "web" | "email";
  status: string;
  summary: string | null;
  assigned_user_id: string | null;
  created_at: string | null;
  updated_at: string | null;
  messages: ConversationMessage[];
};

export type ConversationTraceStep = {
  agent: string | null;
  route: string;
  status: string;
  reason: string | null;
  provider: string | null;
  model: string | null;
  latency_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_minor: number;
  estimated_cost_available: boolean;
  created_at: string | null;
};

export type ConversationReplyTrace = {
  reply: {
    id: string;
    status: string;
    created_at: string | null;
  };
  router: {
    agent: string;
    route: string;
    confidence: number | null;
    status: string;
    reason: string | null;
  } | null;
  specialist: ConversationTraceStep | null;
  steps: ConversationTraceStep[];
  tool_calls: Array<{
    name: string;
    arguments_summary: string;
    result_summary: string;
    status: string;
  }>;
  citations: Array<{
    id?: string | number;
    title?: string;
    source?: string;
    location?: string;
    page?: string | number;
    chunk_id?: string;
  }>;
  latency_ms: number;
  tokens: { input: number; output: number; total: number };
  estimated_cost_minor: number;
  estimated_cost_available: boolean;
};

export type ConversationTraceResponse = {
  items: ConversationReplyTrace[];
  page: number;
  limit: number;
  total: number;
};

export type ReviewActionResponse = {
  feedback_id: string;
  action: "approved" | "edited" | "rejected";
  message_status: string;
  delivery_status: string;
  conversation_status: string;
  idempotent: boolean;
  reviewer_id: string;
  reviewer_name: string;
  original_text: string;
  final_text: string | null;
  reason: string | null;
};

export type AnalyticsChannelVolume = {
  channel: string;
  count: number;
};

export type AnalyticsTopIssue = {
  issue: string;
  count: number;
};

export type AnalyticsSummary = {
  from_date: string;
  to_date: string;
  conversation_count: number;
  auto_resolution_percent: number | null;
  auto_resolution_status: "available" | "no_conversations";
  average_response_time_ms: number | null;
  p95_response_time_ms: number | null;
  cost_per_conversation_usd: number | null;
  total_token_cost_usd: number | null;
  token_cost_status: string;
  unpriced_providers: string[];
  conversation_volume_by_channel: AnalyticsChannelVolume[];
  top_issues: AnalyticsTopIssue[];
  escalation_count: number;
  refund_count: number;
  refund_total_gbp: number;
  ai_accuracy_percent: number | null;
  ai_accuracy_status: string;
  feedback_count: number;
  updated_at: string;
};

export type AnalyticsTimeseriesPoint = {
  date: string;
  accuracy_percent: number | null;
  accuracy_status: string;
  feedback_count: number;
  auto_resolution_percent: number | null;
  auto_resolution_status: "available" | "no_conversations";
  conversation_count: number;
  conversation_volume_by_channel: AnalyticsChannelVolume[];
  total_token_cost_usd: number | null;
  cost_per_conversation_usd: number | null;
  token_cost_status: string;
  average_response_time_ms: number | null;
  p95_response_time_ms: number | null;
};

export type AnalyticsTimeseries = {
  from_date: string;
  to_date: string;
  bucket: "day";
  items: AnalyticsTimeseriesPoint[];
};

export type FeedbackStats = {
  counts: {
    approved: number;
    edited: number;
    rejected: number;
    total: number;
  };
  training_eligible_count: number;
  learning_examples_in_use: number;
  max_examples_per_prompt: number;
  last_learn_run: string | null;
};

export type ConversationFilters = {
  page: number;
  limit: number;
  status?: string;
  channel?: "web" | "email";
  search?: string;
};

export type ConversationListResponse = {
  items: ConversationListItem[];
  page: number;
  limit: number;
  total: number;
};

export type ChatStreamCompletion = {
  conversation_id: string;
  message_id: string;
  status: string;
  citations: Array<{
    id?: string;
    source: string;
    page?: number | string | null;
    snippet?: string;
  }>;
};

export type QueuedWebReply = {
  id: string;
  text: string;
  status: "queued";
  citations: ChatStreamCompletion["citations"];
};

type LoginResponse = {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: PublicUser;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...init?.headers
    }
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { detail?: string }
      | null;
    throw new Error(body?.detail ?? `Request failed (${response.status}).`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function login(
  email: string,
  password: string
): Promise<PublicUser> {
  const result = await request<LoginResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password })
  });
  return result.user;
}

export function getCurrentUser(): Promise<PublicUser> {
  return request<PublicUser>("/api/v1/auth/me");
}

export function logout(): Promise<void> {
  return request<void>("/api/v1/auth/logout", { method: "POST" });
}

export function getConversations(
  filters: ConversationFilters
): Promise<ConversationListResponse> {
  const params = new URLSearchParams({
    page: String(filters.page),
    limit: String(filters.limit)
  });
  if (filters.status) params.set("status", filters.status);
  if (filters.channel) params.set("channel", filters.channel);
  if (filters.search) params.set("search", filters.search);
  return request<ConversationListResponse>(
    `/api/v1/conversations?${params.toString()}`
  );
}

export function getConversation(
  conversationId: string
): Promise<ConversationDetails> {
  return request<ConversationDetails>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`
  );
}

export function subscribeToConversation(
  conversationId: string,
  onSnapshot: (snapshot: ConversationDetails) => void,
  onStatus: (status: "connected" | "reconnecting") => void,
  onError: (error: Error) => void
): () => void {
  const params = new URLSearchParams({ conversation_id: conversationId });
  const source = new EventSource(
    `/api/v1/conversations/stream?${params.toString()}`,
    { withCredentials: true }
  );
  source.onopen = () => onStatus("connected");
  source.onerror = () => onStatus("reconnecting");
  source.addEventListener("conversation", (event: MessageEvent<string>) => {
    try {
      const snapshot = JSON.parse(event.data) as ConversationDetails;
      if (snapshot.id !== conversationId) {
        throw new Error("Conversation update did not match the selected chat.");
      }
      onSnapshot(snapshot);
    } catch (error) {
      source.close();
      onError(
        error instanceof Error
          ? error
          : new Error("The live conversation update was invalid.")
      );
    }
  });
  return () => source.close();
}

export function getAnalyticsSummary(
  fromDate: string,
  toDate: string
): Promise<AnalyticsSummary> {
  const params = new URLSearchParams({ from: fromDate, to: toDate });
  return request<AnalyticsSummary>(`/api/v1/analytics/summary?${params}`);
}

export function getAnalyticsTimeseries(
  fromDate: string,
  toDate: string
): Promise<AnalyticsTimeseries> {
  const params = new URLSearchParams({
    from: fromDate,
    to: toDate,
    bucket: "day"
  });
  return request<AnalyticsTimeseries>(
    `/api/v1/analytics/timeseries?${params}`
  );
}

export function getFeedbackStats(): Promise<FeedbackStats> {
  return request<FeedbackStats>("/api/v1/feedback/stats");
}

export function getConversationTraces(
  conversationId: string,
  page = 1,
  limit = 50
): Promise<ConversationTraceResponse> {
  const params = new URLSearchParams({
    page: String(page),
    limit: String(limit)
  });
  return request<ConversationTraceResponse>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/traces?${params.toString()}`
  );
}

export function approveMessage(
  messageId: string,
  reason?: string
): Promise<ReviewActionResponse> {
  return request<ReviewActionResponse>(
    `/api/v1/messages/${encodeURIComponent(messageId)}/approve`,
    {
      method: "POST",
      body: JSON.stringify(reason ? { reason } : {})
    }
  );
}

export function editMessage(
  messageId: string,
  text: string,
  reason?: string
): Promise<ReviewActionResponse> {
  return request<ReviewActionResponse>(
    `/api/v1/messages/${encodeURIComponent(messageId)}/edit`,
    {
      method: "POST",
      body: JSON.stringify({ text, reason })
    }
  );
}

export function rejectMessage(
  messageId: string,
  reason: string
): Promise<ReviewActionResponse> {
  return request<ReviewActionResponse>(
    `/api/v1/messages/${encodeURIComponent(messageId)}/reject`,
    {
      method: "POST",
      body: JSON.stringify({ reason })
    }
  );
}

export async function streamChatMessage(
  message: {
    channel: "web";
    text: string;
    conversation_id?: string;
    customer_email_or_id?: string;
  },
  onToken: (token: string) => void
): Promise<ChatStreamCompletion> {
  const response = await fetch("/api/v1/chat/stream", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(message)
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { detail?: unknown }
      | null;
    throw new Error(
      typeof body?.detail === "string"
        ? body.detail
        : `Request failed (${response.status}).`
    );
  }
  if (!response.body) {
    throw new Error("The chat response did not include a readable stream.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completion: ChatStreamCompletion | null = null;
  const consumeFrame = (frame: string) => {
    let event = "";
    const data: string[] = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (!data.length) return;

    const payload = JSON.parse(data.join("\n")) as {
      token?: unknown;
      message?: unknown;
    } & Partial<ChatStreamCompletion>;
    if (event === "token" && typeof payload.token === "string") {
      onToken(payload.token);
    } else if (event === "done") {
      if (!payload.conversation_id || !payload.message_id) {
        throw new Error("The chat stream ended without a message identifier.");
      }
      completion = payload as ChatStreamCompletion;
    } else if (event === "error") {
      throw new Error(
        typeof payload.message === "string"
          ? payload.message
          : "The assistant could not complete this reply."
      );
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, "\n");
    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      consumeFrame(buffer.slice(0, boundary));
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");
    }
    if (done) break;
  }
  if (buffer.trim()) consumeFrame(buffer);
  if (!completion) {
    throw new Error("The chat stream ended before the assistant completed.");
  }
  return completion;
}

export function getQueuedWebReplies(
  conversationId: string
): Promise<{ items: QueuedWebReply[] }> {
  return request<{ items: QueuedWebReply[] }>(
    `/api/v1/chat/${encodeURIComponent(conversationId)}/replies`
  );
}

export function acknowledgeWebReply(
  conversationId: string,
  messageId: string
): Promise<{ message_id: string; delivery_status: "sent"; idempotent: boolean }> {
  return request(
    `/api/v1/chat/${encodeURIComponent(conversationId)}/replies/${encodeURIComponent(messageId)}/ack`,
    { method: "POST" }
  );
}
