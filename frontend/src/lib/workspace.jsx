import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useAuth } from "@clerk/react";
import { api, getActiveOrg, setActiveOrg, setTokenGetter } from "./api";

const Ctx = createContext(null);

export function WorkspaceProvider({ children }) {
  const { getToken, isSignedIn } = useAuth();
  const [me, setMe] = useState(null);
  const [org, setOrg] = useState(null);
  const [error, setError] = useState(null);
  const generation = useRef(0);
  const invalidate = useCallback(() => { ++generation.current; }, []);

  setTokenGetter(() => getToken());

  const refresh = useCallback(async () => {
    const ticket = ++generation.current;
    try {
      const { data } = await api.get("/me");
      if (ticket !== generation.current) return;
      const ids = data.workspaces.map((w) => w.org_id);
      if (!ids.includes(getActiveOrg())) setActiveOrg(data.user.personal_org_id);
      const selected = getActiveOrg();
      const cur = await api.get("/orgs/current", { headers: { "X-Org-Id": selected } });
      if (ticket !== generation.current || selected !== getActiveOrg()) return;
      setMe(data);
      setOrg(cur.data);
      setError(null);
    } catch (e) {
      if (ticket !== generation.current) return;
      setOrg(null);
      setError(e);
    }
  }, []);

  useEffect(() => {
    if (!isSignedIn) {
      invalidate();
      setMe(null); setOrg(null); setError(null);
      return;
    }
    refresh();
    const visibleRefresh = () => { if (document.visibilityState === "visible") refresh(); };
    window.addEventListener("focus", visibleRefresh);
    document.addEventListener("visibilitychange", visibleRefresh);
    const timer = setInterval(visibleRefresh, 15000);
    return () => {
      invalidate();
      clearInterval(timer);
      window.removeEventListener("focus", visibleRefresh);
      document.removeEventListener("visibilitychange", visibleRefresh);
    };
  }, [isSignedIn, refresh, invalidate]);

  const switchOrg = async (id) => {
    setActiveOrg(id);
    setOrg(null);
    await refresh();
  };

  const can = (perm) => !!org?.permissions?.includes(perm);
  return <Ctx.Provider value={{ me, org, error, refresh, switchOrg, can }}>{children}</Ctx.Provider>;
}

export const useWorkspace = () => useContext(Ctx);
