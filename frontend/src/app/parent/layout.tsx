"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import { Empty, Loading } from "@/components/ui";
import { api, call, parentToken } from "@/lib/api";

const noop = () => () => {};

/** The parents' page: read-only attendance for each child on their email. */
export default function ParentLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const qc = useQueryClient();
  const authed = useSyncExternalStore(noop, () => !!parentToken.get(), () => null);
  useEffect(() => {
    if (authed === false) router.replace("/login");
  }, [authed, router]);
  const me = useQuery({
    queryKey: ["parent", "me"],
    queryFn: () => call(api.GET("/api/v1/parent/me")),
    enabled: !!authed,
    staleTime: 5 * 60_000,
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
    parentToken.clear();
    qc.removeQueries({ queryKey: ["parent"] });
    router.replace("/login");
  };

  return (
    <>
      <header className="border-b border-rule px-4 sm:px-8">
        <div className="mx-auto flex max-w-[860px] items-center gap-x-5 py-4">
          <Link href="/parent" className="display text-[22px] leading-none text-accent">
            FeeLink
          </Link>
          <span className="ml-auto hidden truncate text-[13px] text-muted sm:inline">{me.data.email}</span>
          <button onClick={signOut} className="btn btn-quiet btn-sm -mr-2.5 ml-auto text-muted sm:ml-0">
            Sign out
          </button>
        </div>
      </header>
      <main className="px-4 pb-16 pt-8 sm:px-8 lg:pt-10">
        <div className="mx-auto max-w-[860px]">{children}</div>
      </main>
    </>
  );
}
