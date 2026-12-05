# Cadral Dashboard Design System

## 1. Visual Direction

Cadral is an operational workspace, not a marketing page. The interface should make status, evidence, risk, and human action obvious at a glance.

Use:

- warm neutral surfaces and borders;
- terracotta for primary actions and muted teal for AI/trace emphasis;
- amber for review/escalation;
- emerald for success/approved;
- red for failure/rejection/high risk;
- no decorative gradients or dense card nesting.

The interface must remain readable in dense live-conversation and trace views.

## 2. Color Palette

### Light Mode

| Role | Hex | Usage |
|---|---|---|
| Primary | `#A45132` | Main actions, active tabs, links |
| Primary hover | `#8C4028` | Hovered primary action |
| Accent | `#28776F` | AI/trace emphasis and streaming indicator |
| Main text | `#302A25` | Main headings and conversation text |
| Secondary text | `#574C42` | Labels, metadata, timestamps |
| Muted text | `#756A60` | De-emphasised text and placeholders |
| Page background | `#FAF7F2` | App/page background |
| Surface | `#FFFFFF` | Cards, panels, and modals |
| Surface alt | `#F5EFE7` | Message/tool/trace grouping |
| Border | `#E8DED3` | Dividers and inputs |
| Border strong | `#B8A99A` | Focused controls and selected states |
| Success | `#059669` | Approved, resolved, healthy |
| Success surface | `#ECFDF5` | Success context |
| Warning | `#D97706` | Needs review, pending refund |
| Warning surface | `#FFFBEB` | Warning context |
| Danger | `#DC2626` | Reject, failure, high risk |
| Danger surface | `#FEF2F2` | Error context |
| Info surface | `#EFF6FF` | AI and neutral information |

### Dark Mode

| Role | Hex | Usage |
|---|---|---|
| Primary | `#60A5FA` | Main actions and links |
| Primary hover | `#93C5FD` | Hovered primary action |
| Accent | `#22D3EE` | AI/trace emphasis |
| Text | `#F8FAFC` | Main headings and content |
| Secondary text | `#CBD5E1` | Labels and metadata |
| Muted text | `#94A3B8` | De-emphasised text |
| Page background | `#0F172A` | App/page background |
| Surface | `#111827` | Cards and panels |
| Surface alt | `#1E293B` | Grouped content |
| Border | `#334155` | Dividers and inputs |
| Border strong | `#64748B` | Focused controls |
| Success | `#34D399` | Approved/resolved |
| Success surface | `#052E2B` | Success context |
| Warning | `#FBBF24` | Needs review/escalation |
| Warning surface | `#3A2A0A` | Warning context |
| Danger | `#F87171` | Reject/failure |
| Danger surface | `#3F1D2A` | Error context |
| Info surface | `#172554` | AI/context information |

## 3. Typography

Use one local/system sans-serif stack and no external font dependency for reliability.

```css
font-family:
  Inter,
  ui-sans-serif,
  system-ui,
  -apple-system,
  BlinkMacSystemFont,
  "Segoe UI",
  sans-serif;
```

Monospace usage:

```css
font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
```

Use monospace only for identifiers, latency, costs, tool names, and trace payload summaries.

### Typography Scale

| Use | Size | Line height | Weight |
|---|---:|---:|---:|
| Page title | 30px | 38px | 700 |
| Section title | 22px | 28px | 700 |
| Card title | 16px | 24px | 700 |
| Body | 14px | 21px | 400 |
| Emphasis | 14px | 21px | 600 |
| Small/metadata | 12px | 18px | 500 |
| Micro/labels | 11px | 16px | 700 |

Default text uses 14px/21px. Avoid text smaller than 12px outside badges and data labels.

## 4. Spacing

Use an 4px base scale:

- `4px`: tight icon gap
- `8px`: compact item spacing
- `12px`: control and label gap
- `16px`: card padding and standard content spacing
- `24px`: section spacing
- `32px`: page section separation
- `48px`: large viewport separation

Recommended layout:

- page padding: 24px desktop, 16px mobile;
- card padding: 16px;
- panel header: 12px 16px;
- default control height: 40px;
- compact table/control height: 36px;
- border radius: 8px controls/cards, 12px panels, 50% avatars/status dots.

Use 1px borders and subtle shadows only on elevated panels or menus. Do not rely on shadows for hierarchy.

## 5. Layout

### Desktop Conversation Workspace

```text
+----------------------+------------------------------+----------------------+
| Conversation list    | Live conversation            | Agent trace          |
| 280px                | flexible                     | 360px                |
+----------------------+------------------------------+----------------------+
```

- minimum desktop width: 1100px;
- conversation list: 280px, independently scrollable;
- centre: 50-60% of remaining width;
- trace panel: 360px, independently scrollable;
- dashboard navigation: 64px icon rail or 220px desktop sidebar.

### Tablet

- conversation list becomes 240px or a drawer;
- agent trace becomes a right-side drawer or tabbed panel.
- analytics cards use two columns.

### Mobile

- one primary surface at a time;
- list/conversation/trace uses route or drawer navigation;
- analytics cards use one column;
- reply actions remain sticky above the bottom edge.

## 6. Components

### Conversation List

Show:

- customer display name or redacted identifier;
- latest message preview;
- channel icon: web or email;
- status: open, pending review, escalated, resolved;
- route/agent badge;
- timestamp;
- unread or human-review indicator.

States:

- active row uses primary-tint background and 3px left border;
- escalated rows use warning/danger border;
- failed delivery uses danger status text;
- empty state explains that no conversations match filters.

### Chat View

The chat view is the primary reading surface.

Message blocks:

- customer messages aligned left;
- assistant messages aligned right or in a dedicated AI column;
- human/agent edits visually separated from AI drafts;
- system handoff and tool event rows use compact neutral blocks;
- streaming responses show an accent-coloured typing/streaming indicator;
- the bottom composer may be used for human follow-up but must not imply autonomous action.

Every AI message must expose:

- citations;
- agent name;
- draft/approved/edited/rejected state;
- latency and cost metadata;
- clear pending state while streaming or tool work is unresolved.

No AI message is marked "complete" until it is persisted and delivered.

### Agent Trace Panel

Display a timeline:

1. incoming message;
2. router decision;
3. specialist selected;
4. retrieval/tool steps;
5. model/provider response;
6. delivery/approval state.

Each trace row includes:

- step name;
- status;
- timestamp or duration;
- concise input/output summary;
- expandable details;
- safe identifiers only.

Trace payloads must redact secrets and sensitive customer data. Tool success/delayed/error states use distinct icons and colour.

### Approve / Edit / Reject Controls

Controls must be available under a suggested reply and near escalated conversation actions.

| Control | Style | Behavior |
|---|---|---|
| Approve | Solid emerald success button | Records approval; queues email or marks web reply sent |
| Edit | Secondary outline primary button | Opens inline editor, preserves original text |
| Reject | Outline or solid danger button | Requires a reason, records rejection, and never sends |

Rules:

- reject requires a reason;
- edit shows original versus final text and reviewer identity;
- approve is disabled until a source-grounded or tool-confirmed response exists;
- refund and record-update buttons require separate server-side approval and confirmation;
- actions show a saving state and a persisted success/error state.

### Analytics Cards

Use a consistent card grid.

Minimum cards:

- auto-resolution rate, defined as conversations with a sent/queued AI reply,
  no escalation, human review or rejection, no failed trace/tool/delivery, and
  no conversation marked failed. Label it as an operational proxy, not
  customer-confirmed resolution;
- average response time;
- p95 response time;
- cost per conversation;
- total token cost;
- AI accuracy;
- refund count and total;
- escalation count;
- conversation volume by channel.

Cards show:

- current value;
- selected inclusive UTC date range;
- data freshness timestamp;
- neutral not-available state instead of fabricated zero values.

### Status Badges

Use text plus colour, not colour alone:

- `pending`;
- `approved`;
- `edited`;
- `rejected`;
- `escalated`;
- `resolved`;
- `failed`;
- `retrying`.

## 7. Charts and Tables

- accuracy over time: line chart;
- top issues: ranked horizontal bars or table;
- channel volume: stacked/side-by-side bars;
- refund volume: table plus daily trend;
- response time: median and p95 cards or histogram;
- provider costs: grouped daily chart.

Tables use:

- fixed 44px row height;
- right alignment for numbers;
- monospace IDs and costs;
- filters above the table;
- pagination at 20 or 50 rows;
- export action only for permitted roles.

## 8. Light and Dark Mode

- system preference selects the initial theme;
- explicit user theme choice is persisted;
- use CSS variables for all surface, text, border, and status values;
- do not invert screenshots or images;
- validation state must retain accessible contrast in both modes;
- replay status, streaming, and focus states must not rely on animation alone.

Required contrast:

- normal text: WCAG AA 4.5:1;
- large text: WCAG AA 3:1;
- input border: visibly distinguishable from its surface;
- status text and icons: text labels accompany colour.

## 9. Role-Based Screens

### Agent Role

Allowed:

- live conversation list;
- conversation detail;
- agent trace;
- approve/edit/reject reply;
- human escalation;
- customer-safe order lookup;

Restricted:

- no user/role management;
- no admin-only analytics;
- no provider secret configuration;
- no broad exports;
- no high-risk refund approval unless an explicit agent policy grants it.

Default agent landing page:

```text
Conversations -> customer review -> trace -> reply action
```

### Admin Role

Allowed:

- all agent capabilities;
- user and role management;
- refund limits and policy configuration;
- source/document ingestion status;
- provider and system health;
- evaluation runs and model results;
- export and report configuration;
- feedback and retraining candidate review.

Default admin landing page:

```text
Analytics overview -> operational alerts -> evaluations -> system health
```

The Phase 7D Analytics workspace provides a UTC date range picker, operational
KPI cards, daily accuracy and channel-volume charts, cost-per-conversation and
response-time charts, plus explicit loading, empty, insufficient-feedback, and
error states.

The admin Analytics workspace also includes a feedback-learning card with
approved/edited/rejected counts, the de-identified retrieval-pool size, the
per-prompt example cap, last learn run, and loading/error/retry states. Generated
rule suggestions are visibly separate from rules approved for runtime use.

### Shared Screens

- login;
- conversation view;
- analytics summary;
- escalation view;
- feedback/review view.

Every route is protected on the backend. Frontend guards are usability controls, not security controls.

Phase 7A implements the login page and protected dashboard navigation shell.
The browser uses an HttpOnly session cookie; admin users see Conversations and
Analytics, while agents see Conversations only. Phase 7B/7C implement the
conversation, trace, and review workspaces; Phase 7D implements Analytics.

## 10. Responsive and Accessibility Rules

- semantic HTML and visible keyboard focus;
- descriptive labels and `aria-live` for streaming/replies;
- do not use only hover for actions;
- preserve focus after edit/reject dialogs;
- all icon-only controls include accessible names;
- no motion necessary to understand status;
- minimum click targets 40x40px;
- support browser zoom to 200%;
- show citation source names, not only citation numbers.

## 11. Error and Loading States

- loading skeletons preserve panel dimensions;
- streaming indicator does not hide the prior persisted response;
- provider failure shows the retry/dead-letter state explicitly;
- tool failure is not represented as a successful tool outcome;
- empty data uses a clear explanation and next action;
- unauthorized route returns a role-specific explanation;
- saving feedback shows a single persistent status, never a false success toast.
