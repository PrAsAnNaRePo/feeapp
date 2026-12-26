"use client";

import { Account } from "@/components/account";
import { PageHeader } from "@/components/ui";

export default function AccountPage() {
  return (
    <div className="max-w-[760px]">
      <PageHeader title="Account" />
      <Account />
    </div>
  );
}
