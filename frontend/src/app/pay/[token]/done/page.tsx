"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { api, call } from "@/lib/api";
import { Receipt } from "../receipt";

export default function DonePage() {
  return (
    <Suspense>
      <Done />
    </Suspense>
  );
}

function Done() {
  const { token } = useParams<{ token: string }>();
  const orderId = useSearchParams().get("order_id") ?? "";
  const status = useQuery({
    queryKey: ["public-status", token, orderId],
    queryFn: () => call(api.GET("/api/v1/public/pay/{token}/status", { params: { path: { token }, query: { order_id: orderId } } })),
    // The bank can take a few seconds to confirm; check again until it settles.
    refetchInterval: (q) => (q.state.data && q.state.data.status !== "paid" && q.state.dataUpdateCount < 6 ? 3000 : false),
    enabled: !!orderId,
  });
  const d = status.data;

  return (
    <main className="grid min-h-dvh place-items-center px-5 py-10">
      <div className="w-full max-w-[400px]">
        {!d ? (
          <p className="text-center text-faint">{status.isError ? "We couldn't check this payment." : "Confirming your payment…"}</p>
        ) : (
          <Receipt due={d}>
            {d.status === "paid" ? (
              <p className="mt-6 font-medium text-accent">Payment received. Thank you.</p>
            ) : (
              <p className="mt-6 text-muted">
                We haven&apos;t received this payment yet. If money left your account, it will show here within a few minutes.{" "}
                <Link href={`/pay/${token}`} className="font-medium text-accent">
                  Try again
                </Link>
              </p>
            )}
            {d.receipts.length > 0 && (
              <ul className="mt-5 space-y-1 text-[13px]">
                {d.receipts.map((r) => (
                  <li key={r.number}>
                    <a href={r.url} target="_blank" rel="noreferrer" className="font-medium text-accent hover:text-accent-deep">
                      Download receipt {r.number}
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </Receipt>
        )}
      </div>
    </main>
  );
}
