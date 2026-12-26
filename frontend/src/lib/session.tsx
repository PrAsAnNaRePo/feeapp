"use client";

import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useState } from "react";
import { api, call, type Schemas } from "./api";

type Me = Schemas["MeOut"];
type Branch = Schemas["BranchOut"];

type Session = {
  me: Me;
  branches: Branch[];
  /** null = "All branches" */
  branchId: string | null;
  setBranchId: (id: string | null) => void;
  /** The branch to create things in: the selected one, or the first. */
  workingBranch: Branch;
};

const Ctx = createContext<Session | null>(null);
const BRANCH_KEY = "feeapp.branch";

export function useMe(enabled = true) {
  return useQuery({ queryKey: ["me"], queryFn: () => call(api.GET("/api/v1/me")), staleTime: 60_000, enabled });
}

export function SessionProvider({ me, children }: { me: Me; children: React.ReactNode }) {
  const [saved, setBranch] = useState<string | null>(() => localStorage.getItem(BRANCH_KEY));
  // Single-branch centers never see "All branches"; a deleted/foreign saved id falls back to all.
  const branchId = me.branches.length === 1 ? me.branches[0].id : me.branches.some((b) => b.id === saved) ? saved : null;

  const setBranchId = (id: string | null) => {
    setBranch(id);
    if (id) localStorage.setItem(BRANCH_KEY, id);
    else localStorage.removeItem(BRANCH_KEY);
  };

  const workingBranch = me.branches.find((b) => b.id === branchId) ?? me.branches[0];
  return (
    <Ctx.Provider value={{ me, branches: me.branches, branchId, setBranchId, workingBranch }}>
      {children}
    </Ctx.Provider>
  );
}

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}

/** Query param for list endpoints: the selected branch, or nothing for "All branches". */
export function useBranchParam(): { branch_id?: string } {
  const { branchId } = useSession();
  return branchId ? { branch_id: branchId } : {};
}
