import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "@/App";
import { API } from "@/lib/api";
import { compatibleRuntime } from "@/lib/runtime";
import "@/index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: true,
      staleTime: 5_000,
    },
  },
});

const rootEl = document.getElementById("root");
if (!rootEl) {
  throw new Error("Root element #root not found");
}

const root = createRoot(rootEl);
async function start() {
  const build = import.meta.env.VITE_LINEAROPT_BUILD;
  if (build && !await compatibleRuntime(API, build)) {
    const en = localStorage.getItem("lo.lang") === "en";
    root.render(<main className="panel mx-auto my-12 max-w-lg space-y-4 p-6" role="alert">
      <h1 className="text-xl font-semibold">{en ? "Local services are not ready" : "Yerel servisler hazır değil"}</h1>
      <p>{en ? "Check the app, API and isolated Worker versions. Start them together with Start-LinearOpt.ps1."
        : "Arayüz, API ve yalıtılmış Worker sürümleri doğrulanamadı. Servisleri Start-LinearOpt.ps1 ile birlikte başlatın."}</p>
      <button className="button button-primary" onClick={() => location.reload()}>{en ? "Retry" : "Yeniden dene"}</button>
    </main>);
    return;
  }
  root.render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
}
void start();
