export default function AnalyticsPage() {
  return (
    <section>
      <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
        Admin
      </p>
      <h1 className="mt-2 text-[30px] font-bold leading-[38px] text-ink">
        Analytics
      </h1>
      <div className="mt-6 rounded-xl border border-line bg-white p-6">
        <p className="font-semibold text-ink">Operational analytics</p>
        <p className="mt-2 text-sm text-muted">
          Analytics are available to administrator accounts.
        </p>
      </div>
    </section>
  );
}
