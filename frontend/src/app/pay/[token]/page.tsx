"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams, useRouter } from "next/navigation";
import { Suspense } from "react";
import { ErrorNote, useAction } from "@/components/ui";
import { API_URL, api, call } from "@/lib/api";
import { money } from "@/lib/format";
import { Receipt } from "./receipt";

declare global {
  interface Window {
    Cashfree?: (o: { mode: string }) => { checkout: (o: { paymentSessionId: string; redirectTarget: string }) => Promise<unknown> };
  }
}

function loadCashfree(): Promise<NonNullable<Window["Cashfree"]>> {
  if (window.Cashfree) return Promise.resolve(window.Cashfree);
  return new Promise((resolve, reject) => {
    const s = Object.assign(document.createElement("script"), { src: "https://sdk.cashfree.com/js/v3/cashfree.js", async: true });
    s.onload = () => (window.Cashfree ? resolve(window.Cashfree) : reject(new Error("Payment page failed to load")));
    s.onerror = () => reject(new Error("Payment page failed to load. Check your connection and try again."));
    document.head.appendChild(s);
  });
}

export default function PayPage() {
  return (
    <Suspense fallback={null}>
      <Pay />
    </Suspense>
  );
}

function Pay() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const due = useQuery({
    queryKey: ["public-due", token],
    queryFn: () => call(api.GET("/api/v1/public/pay/{token}", { params: { path: { token } } })),
  });

  const pay = useAction(async () => {
    const co = await call(api.POST("/api/v1/public/pay/{token}/checkout", { params: { path: { token } } }));
    if (co.gateway === "fake") {
      // Local development: simulate the parent paying, then land on the done page like Cashfree would.
      await fetch(`${API_URL}/api/v1/dev/fake-gateway/orders/${co.order_id}/pay`, { method: "POST" });
      router.push(`/pay/${token}/done?order_id=${co.order_id}`);
      return;
    }
    const cashfree = (await loadCashfree())({ mode: co.environment });
    await cashfree.checkout({ paymentSessionId: co.payment_session_id, redirectTarget: "_self" });
  });

  return (
    <main className="grid min-h-dvh place-items-center px-5 py-10">
      <div className="w-full max-w-[400px]">
        {due.isPending ? (
          <p className="text-center text-faint">Loading…</p>
        ) : due.isError ? (
          <div className="text-center">
            <p className="display text-[24px]">This link isn&apos;t valid</p>
            <p className="mt-2 text-muted">Please ask your center to send a new one.</p>
          </div>
        ) : (
          <Receipt due={due.data}>
            {due.data.status === "paid" ? (
              <p className="mt-6 font-medium text-accent">Paid in full. Thank you.</p>
            ) : due.data.status === "cancelled" ? (
              <p className="mt-6 text-muted">This fee was cancelled. Nothing to pay.</p>
            ) : due.data.can_pay_online ? (
              <div className="mt-7 space-y-3">
                <button className="btn btn-primary h-12 w-full text-[15px]" disabled={pay.busy} onClick={() => pay.run()}>
                  {pay.busy ? "Opening payment…" : `Pay ${money(due.data.outstanding_paise)}`}
                </button>
                <p className="text-center text-[12px] text-muted">UPI, cards and net banking, secured by Cashfree.</p>
                <ErrorNote error={pay.error} />
              </div>
            ) : (
              <p className="mt-6 text-muted">Online payment isn&apos;t available yet. Please pay at the center.</p>
            )}
            {due.data.receipts.length > 0 && (
              <ul className="mt-6 space-y-1 text-[13px]">
                {due.data.receipts.map((r) => (
                  <li key={r.number}>
                    <a href={r.url} target="_blank" rel="noreferrer" className="font-medium text-accent hover:text-accent-deep">
                      Receipt {r.number}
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
