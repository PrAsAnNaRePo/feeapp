"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Empty, Loading, Toaster, cx } from "@/components/ui";
import { tokens } from "@/lib/api";
import { SessionProvider, useMe, useSession } from "@/lib/session";

type NavItem = { href: string; label: string; children?: { href: string; label: string }[] };

const NAV: NavItem[] = [
  { href: "/", label: "Dashboard" },
  { href: "/transactions", label: "Transactions" },
  { href: "/members", label: "Members" },
  { href: "/groups", label: "Groups" },
  { href: "/collect", label: "Instant collect" },
  { href: "/events", label: "Events" },
  {
    href: "/expenses",
    label: "Expenses",
    children: [
      { href: "/expenses", label: "Dashboard" },
      { href: "/expenses/list", label: "Expense list" },
    ],
  },
  { href: "/reports", label: "Reports" },
  { href: "/settings", label: "Settings" },
];

// Teachers only ever see their groups and their account.
const TEACHER_NAV: NavItem[] = [
  { href: "/teach", label: "My groups" },
  { href: "/account", label: "Account" },
];
const teacherMay = (path: string) => TEACHER_NAV.some((n) => path === n.href || path.startsWith(`${n.href}/`));

const noop = () => () => {};

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  // null on the server / first paint, then whether a session exists in this browser.
  const authed = useSyncExternalStore(noop, () => !!tokens.get(), () => null);
  useEffect(() => {
    if (authed === false) router.replace("/login");
  }, [authed, router]);
  const me = useMe(!!authed);

  if (!authed || me.isPending) return <Loading />;
  if (me.isError)
    return (
      <Empty title="Can't reach FeeLink">
        <p>{me.error.message}</p>
        <button className="btn btn-quiet mt-3" onClick={() => me.refetch()}>
          Try again
        </button>
      </Empty>
    );
  return (
    <SessionProvider me={me.data}>
      <Shell>{children}</Shell>
      <Toaster />
    </SessionProvider>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { me, branches, branchId, setBranchId } = useSession();
  const qc = useQueryClient();
  const router = useRouter();
  const active = (href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));
  // A group (Expenses) opens while you're inside it; the arrow opens or closes it by hand.
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const isOpen = (href: string) => toggled[href] ?? active(href);
  const teacher = me.admin.role === "teacher";
  const nav = teacher ? TEACHER_NAV : NAV;
  const home = teacher ? "/teach" : "/";
  // Send each role to its own pages (the server refuses the rest either way).
  const misplaced = teacher ? !teacherMay(pathname) : pathname === "/teach" || pathname.startsWith("/teach/");
  useEffect(() => {
    if (misplaced) router.replace(home);
  }, [misplaced, home, router]);

  const signOut = () => {
    tokens.clear();
    qc.clear();
    router.replace("/login");
  };

  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[232px_1fr]">
      <aside className="flex flex-col gap-5 border-rule px-4 pb-3 pt-5 lg:sticky lg:top-0 lg:h-dvh lg:border-r lg:px-5 lg:py-7">
        <div className="flex items-center justify-between gap-3 lg:block">
          <Link href={home} className="display block text-[22px] leading-none text-accent">
            FeeLink
          </Link>
          {!teacher && branches.length > 1 && (
            <select
              aria-label="Branch"
              className="input h-8 w-auto text-[13px] lg:mt-6 lg:w-full"
              value={branchId ?? ""}
              onChange={(e) => setBranchId(e.target.value || null)}
            >
              <option value="">All branches</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          )}
        </div>

        <nav aria-label="Main" className="-mx-1 flex gap-0.5 overflow-x-auto lg:mx-0 lg:mt-2 lg:flex-col lg:overflow-visible">
          {nav.map((n) => {
            const link = (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active(n.href) ? "page" : undefined}
                className={cx(
                  "whitespace-nowrap rounded-md px-3 py-[7px] transition-colors",
                  n.children && "lg:hidden", // phones: one item; the pages carry a Dashboard | List switch
                  active(n.href) ? "bg-band font-semibold text-ink" : "text-muted hover:text-ink",
                )}
              >
                {n.label}
              </Link>
            );
            if (!n.children) return link;
            const open = isOpen(n.href);
            return [
              link,
              <div key={`${n.href}-group`} className="hidden lg:block">
                <button
                  type="button"
                  aria-expanded={open}
                  onClick={() => setToggled({ ...toggled, [n.href]: !open })}
                  className={cx(
                    "flex w-full items-center justify-between rounded-md px-3 py-[7px] transition-colors",
                    active(n.href) ? "font-semibold text-ink" : "text-muted hover:text-ink",
                  )}
                >
                  {n.label}
                  <svg viewBox="0 0 10 10" className={cx("size-2.5 transition-transform", open && "rotate-180")} aria-hidden>
                    <path d="M1.5 3.5 5 7l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
                {open && (
                  <div className="mt-0.5 flex flex-col gap-0.5 pl-3">
                    {n.children.map((c) => (
                      <Link
                        key={c.href}
                        href={c.href}
                        aria-current={pathname === c.href ? "page" : undefined}
                        className={cx(
                          "rounded-md px-3 py-[6px] text-[14px] transition-colors",
                          pathname === c.href ? "bg-band font-semibold text-ink" : "text-muted hover:text-ink",
                        )}
                      >
                        {c.label}
                      </Link>
                    ))}
                  </div>
                )}
              </div>,
            ];
          })}
        </nav>

        <div className="mt-auto hidden border-t border-rule pt-4 lg:block">
          <p className="truncate font-medium">{me.org.name}</p>
          <p className="truncate text-[13px] text-muted">{me.admin.email}</p>
          <button onClick={signOut} className="btn btn-quiet btn-sm -ml-2.5 mt-2 text-muted">
            Sign out
          </button>
        </div>
      </aside>

      <main className="min-w-0 px-4 pb-16 pt-6 sm:px-8 lg:px-12 lg:pt-10">
        <div className="mx-auto max-w-[1120px]">{misplaced ? <Loading /> : children}</div>
      </main>
    </div>
  );
}
