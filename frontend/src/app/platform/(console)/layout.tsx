"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import { Empty, Loading, Toaster } from "@/components/ui";
import { api, call, platformToken } from "@/lib/api";

const noop = () => () => {};

/** The platform owner's console: every center, what it pays, and how it uses FeeLink. */
export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const qc = useQueryClient();
  const authed = useSyncExternalStore(noop, () => !!platformToken.get(), () => null);
  useEffect(() => {
    if (authed === false) router.replace("/platform/login");
  }, [authed, router]);
  const me = useQuery({
    queryKey: ["platform", "me"],
    queryFn: () => call(api.GET("/api/v1/platform/me")),
    enabled: !!authed,
    staleTime: Infinity,
  });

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

  const signOut = () => {
    platformToken.clear();
    qc.removeQueries({ queryKey: ["platform"] });
    router.replace("/platform/login");
  };

  return (
    <>
      <header className="border-b border-rule px-4 sm:px-8">
        <div className="mx-auto flex max-w-[1180px] items-center gap-x-5 py-4">
          <Link href="/platform" className="flex items-baseline gap-2.5">
            <span className="display text-[22px] leading-none text-accent">FeeLink</span>
            <span className="text-[13px] font-medium text-muted">Platform</span>
          </Link>
          <span className="ml-auto hidden truncate text-[13px] text-muted sm:inline">{me.data.email}</span>
          <button onClick={signOut} className="btn btn-quiet btn-sm -mr-2.5 ml-auto text-muted sm:ml-0">
            Sign out
          </button>
        </div>
      </header>
      <main className="px-4 pb-16 pt-8 sm:px-8 lg:pt-10">
        <div className="mx-auto max-w-[1180px]">{children}</div>
      </main>
      <Toaster />
    </>
  );
}
