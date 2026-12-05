"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { getCurrentUser, logout, PublicUser } from "@/lib/api";

type DashboardShellProps = {
  children: ReactNode;
};

export function DashboardShell({ children }: DashboardShellProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<PublicUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getCurrentUser()
      .then((authenticatedUser) => {
        if (active) setUser(authenticatedUser);
      })
      .catch(() => {
        if (active) router.replace("/login");
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [router]);

  useEffect(() => {
    if (user?.role === "agent" && pathname === "/dashboard/analytics") {
      router.replace("/dashboard/conversations");
    }
  }, [pathname, router, user]);

  async function handleLogout() {
    setError("");
    setIsLoggingOut(true);
    try {
      await logout();
      router.replace("/login");
    } catch (logoutError) {
      setError(
        logoutError instanceof Error
          ? logoutError.message
          : "Unable to sign out."
      );
    } finally {
      setIsLoggingOut(false);
    }
  }

  if (
    isLoading ||
    !user ||
    (user.role === "agent" && pathname === "/dashboard/analytics")
  ) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-canvas text-sm text-muted">
        Checking your session…
      </main>
    );
  }

  const navigation = [
    { href: "/dashboard/conversations", label: "Conversations" },
    ...(user.role === "admin"
      ? [{ href: "/dashboard/analytics", label: "Analytics" }]
      : [])
  ];

  return (
    <div className="min-h-screen bg-canvas md:flex">
      <aside className="flex w-full shrink-0 flex-col border-b border-line bg-white md:min-h-screen md:w-[220px] md:border-b-0 md:border-r">
        <div className="flex items-center gap-3 border-b border-line px-5 py-5">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary font-bold text-white">
            C
          </span>
          <div>
            <p className="font-bold text-ink">Cadral</p>
            <p className="text-xs text-muted">Operations</p>
          </div>
        </div>
        <nav aria-label="Main navigation" className="flex gap-2 p-3 md:block md:flex-1 md:space-y-1">
          {navigation.map((item) => {
            const isActive = pathname === item.href;
            return (
              <Link
                key={item.href}
                aria-current={isActive ? "page" : undefined}
                className={`flex min-h-10 items-center rounded-lg px-3 font-semibold ${
                  isActive
                    ? "bg-primary/10 text-primary md:border-l-[3px] md:border-primary"
                    : "text-muted hover:bg-stone-50 hover:text-ink"
                }`}
                href={item.href}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="flex items-center justify-between gap-3 border-t border-line px-4 py-4">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-ink">{user.display_name}</p>
            <p className="text-xs capitalize text-muted">{user.role}</p>
          </div>
          <button
            className="min-h-10 rounded-lg border border-line px-3 text-sm font-semibold text-muted hover:bg-stone-50 hover:text-ink disabled:opacity-60"
            type="button"
            onClick={handleLogout}
            disabled={isLoggingOut}
          >
            {isLoggingOut ? "Signing out…" : "Log out"}
          </button>
        </div>
        {error ? (
          <p className="px-4 pb-4 text-xs text-danger" role="alert">
            {error}
          </p>
        ) : null}
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-8">{children}</main>
    </div>
  );
}
