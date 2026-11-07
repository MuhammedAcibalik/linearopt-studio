import axios from "axios";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;
let tokenGetter = null;

export const setTokenGetter = (fn) => { tokenGetter = fn; };
export const getActiveOrg = () => localStorage.getItem("lo.org") || "";
export const setActiveOrg = (id) => localStorage.setItem("lo.org", id);

export const api = axios.create({ baseURL: API });
api.interceptors.request.use(async (cfg) => {
  // Freeze the request's tenant before asynchronous session retrieval/workspace switching.
  const org = cfg.headers.get?.("X-Org-Id") || getActiveOrg();
  const token = tokenGetter ? await tokenGetter() : null;
  if (token) cfg.headers.Authorization = `Bearer ${token}`;
  if (org) cfg.headers["X-Org-Id"] = org;
  return cfg;
});

export const errMsg = (e) => {
  const d = e?.response?.data?.error;
  if (d?.details?.length) return `${d.message}: ${d.details.map((x) => `${x.loc.slice(1).join(".")} ${x.msg}`).join("; ")}`;
  return d?.message || e?.message || "Error";
};

export const download = async (path, filename) => {
  const res = await api.get(path, { responseType: "blob" });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
};
