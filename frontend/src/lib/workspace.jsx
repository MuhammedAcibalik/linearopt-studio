import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { api, getActiveOrg, setActiveOrg, setTokenGetter } from "./api";

const Ctx = createContext(null);

export function WorkspaceProvider({ children }) {
  const { getToken, isSignedIn } = useAuth();
  const [me, setMe] = useState(null);
  const [org, setOrg] = useState(null);
  const [error, setError] = useState(null);

  setTokenGetter(() => getToken());

  const refresh = useCallback(async () => {
    try {
      const { data } = await api.get("/me");
      const ids = data.workspaces.map((w) => w.org_id);
      if (!ids.includes(getActiveOrg())) setActiveOrg(data.user.personal_org_id);
      setMe(data);
      const cur = await api.get("/orgs/current");
      setOrg(cur.data);
    } catch (e) {
      setError(e);
    }
  }, []);

  useEffect(() => {
    if (isSignedIn) { refresh(); }
  }, [isSignedIn, refresh]);

  const switchOrg = async (id) => {
    setActiveOrg(id);
    setOrg(null);
    const cur = await api.get("/orgs/current");
    setOrg(cur.data);
  };

  const can = (perm) => !!org?.permissions?.includes(perm);
  return <Ctx.Provider value={{ me, org, error, refresh, switchOrg, can }}>{children}</Ctx.Provider>;
}

export const useWorkspace = () => useContext(Ctx);
