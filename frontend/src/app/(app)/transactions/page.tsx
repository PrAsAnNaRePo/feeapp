"use client";

import { Suspense } from "react";
import { TransactionsView } from "@/components/transactions-view";
import { Loading } from "@/components/ui";

export default function TransactionsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <TransactionsView />
    </Suspense>
  );
}
