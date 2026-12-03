export default function DashboardPage() {
  return (
    <section>
      <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
        Overview
      </p>
      <h1 className="mt-2 text-[30px] font-bold leading-[38px] text-ink">
        Operations dashboard
      </h1>
      <p className="mt-2 max-w-2xl text-sm text-muted">
        Review conversations and operational performance from one workspace.
      </p>
      <div className="mt-8 grid gap-4 md:grid-cols-2">
        <article className="rounded-xl border border-line bg-white p-5">
          <h2 className="text-base font-bold text-ink">Conversations</h2>
          <p className="mt-2 text-sm text-muted">
            Open the conversation workspace to review customer requests.
          </p>
          <a className="mt-4 inline-flex font-semibold text-primary hover:text-blue-700" href="/dashboard/conversations">
            View conversations
          </a>
        </article>
        <article className="rounded-xl border border-line bg-white p-5">
          <h2 className="text-base font-bold text-ink">Secure workspace</h2>
          <p className="mt-2 text-sm text-muted">
            Access is limited to authenticated team accounts and role-based
            navigation.
          </p>
        </article>
      </div>
    </section>
  );
}
