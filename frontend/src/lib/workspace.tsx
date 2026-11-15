import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useAuth } from "@clerk/react";
import { useQueryClient } from "@tanstack/react-query";
import { api, getActiveOrg, setActiveOrg, setTokenGetter } from "./api";
import { meResponseSchema } from "./schemas";
import type { MeResponse, OrganizationDetailResponse } from "@/types/api";

export interface WorkspaceContextValue {
  me: MeResponse | null;
  org: OrganizationDetailResponse | null;
  error: Error | null;
  refresh: () => Promise<void>;
  switchOrg: (id: string) => Promise<void>;
  can: (perm: string) => boolean;
}

const Ctx = createContext<WorkspaceContextValue | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { getToken, isSignedIn } = useAuth();
  const queryClient = useQueryClient();
  const [me, setMe] = useState<MeResponse | null>(null);
  const [org, setOrg] = useState<OrganizationDetailResponse | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const generation = useRef(0);
  const invalidate = useCallback(() => {
    ++generation.current;
  }, []);

  setTokenGetter(() => getToken());

  const refresh = useCallback(async () => {
    const ticket = ++generation.current;
    try {
      const { data: rawMe } = await api.get<MeResponse>("/me");
      if (ticket !== generation.current) return;
      meResponseSchema.parse(rawMe);
      const ids = rawMe.workspaces.map((w) => w.org_id);
      if (!ids.includes(getActiveOrg())) setActiveOrg(rawMe.user.personal_org_id);
      const selected = getActiveOrg();
      const cur = await api.get<OrganizationDetailResponse>("/orgs/current", {
        headers: { "X-Org-Id": selected },
      });
      if (ticket !== generation.current || selected !== getActiveOrg()) return;
      setMe(rawMe);
      setOrg(cur.data);
      setError(null);
    } catch (e) {
      if (ticket !== generation.current) return;
      setOrg(null);
      setError(e instanceof Error ? e : new Error("Failed to load workspace"));
    }
  }, []);

  useEffect(() => {
    if (!isSignedIn) {
      invalidate();
      queryClient.clear();
      return;
    }
    queueMicrotask(() => {
      void refresh();
    });
    const visibleRefresh = () => {
      if (document.visibilityState === "visible") {
        void refresh();
      }
    };
    window.addEventListener("focus", visibleRefresh);
    document.addEventListener("visibilitychange", visibleRefresh);
    const timer = window.setInterval(visibleRefresh, 15000);
    return () => {
      invalidate();
      window.clearInterval(timer);
      window.removeEventListener("focus", visibleRefresh);
      document.removeEventListener("visibilitychange", visibleRefresh);
    };
  }, [isSignedIn, refresh, invalidate, queryClient]);

  const switchOrg = async (id: string) => {
    setActiveOrg(id);
    setOrg(null);
    queryClient.removeQueries();
    await refresh();
  };

  const can = (perm: string): boolean => !!(isSignedIn && org?.permissions?.includes(perm));

  return (
    <Ctx.Provider
      value={{
        me: isSignedIn ? me : null,
        org: isSignedIn ? org : null,
        error: isSignedIn ? error : null,
        refresh,
        switchOrg,
        can,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export const useWorkspace = (): WorkspaceContextValue => {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useWorkspace must be used within WorkspaceProvider");
  return ctx;
};
