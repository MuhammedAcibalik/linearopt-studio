# TASK 006 — Modern Technology Stack Migration (2026 Standards)

## Summary

Migrated LinearOpt Studio from legacy Create React App (`react-scripts` / CRACO / Yarn Classic) and unpinned Python/FastAPI on-event hooks to a modern, strictly typed, lightweight 2026 stack while preserving all mathematical certification guarantees, cgroup-v2/process-fenced worker invariants, tenant/RBAC boundaries, and Clerk Development verification.

## Stack Transformation Matrix

| Layer | Before (Baseline `90cd51f`) | After (TASK 006) | Notes |
| --- | --- | --- | --- |
| Package Manager | Yarn Classic `1.22.22` (dual `yarn.lock`) | `pnpm@11.18.0` (single `frontend/pnpm-lock.yaml`) | Supply-chain policy check, strict dependency resolution |
| Frontend Build | CRA + `@craco/craco` + Webpack + `plugins/health-check` | `vite@8.3.8` (Rolldown) + `@vitejs/plugin-react@6.3.0` | Route-level code splitting via `React.lazy` + `Suspense` |
| Language / Type System | JavaScript (`.js`/`.jsx`) + `jsconfig.json` | `typescript@6.0.3` (`.ts`/`.tsx`, strict mode) | `strict`, `noUncheckedIndexedAccess`, `noImplicitAny`, `noUnusedLocals`, OpenAPI-generated types (`openapi-typescript@7.13.0`) |
| UI Framework & Router | `react@19` + `react-router-dom` | `react@19.3.1`, `react-dom@19.3.1`, `react-router@8.5.1` | Normalized package graph; Clerk SDK `@clerk/react@6.18.8` |
| Styling | Tailwind CSS 3 + PostCSS + `tailwind.config.js` | `tailwindcss@4.3.5` + `@tailwindcss/vite@4.3.5` | CSS-first `@import "tailwindcss";` + `@theme inline` |
| Data & Validation | `axios` (mixed JS fetchers), no runtime schema check | Native `fetch` (`frontend/src/lib/api.ts`) + `@tanstack/react-query@5.107.1` + `zod@4.6.7` | Removed unused `axios`, `swr`, `lodash`, `dayjs`, `date-fns`, `recharts`, `framer-motion`, `react-hook-form`, 43 unused UI primitives |
| Telemetry & Overlays | Emergent overlay plugins, `assets.emergent.sh`, PostHog script | Removed completely | Verified zero `emergent`/`posthog` references in `build/index.html` |
| Frontend Tests & Lint | Jest (`craco test`), ESLint 9 defaults | `vitest@5.1.0`, `eslint@10.15.0`, `typescript-eslint@8.72.2`, `eslint-plugin-react-hooks@7.1.1` | 8/8 unit tests + strict lint/typecheck gates in CI |
| Backend Runtime | `fastapi==0.110.1` (`@app.on_event`), `uvicorn==0.25.0`, `pymongo==4.18.2`, `starlette` 0.x | `fastapi==0.163.1` (`@asynccontextmanager lifespan`), `uvicorn==0.54.0`, `starlette==1.10.0`, `pymongo==4.20.0`, `pydantic==2.14.3` | Added `_IncludedRouter`-compatible `route_paths` / `api_route_paths` helpers in `backend/server.py` |
| Native Math Solvers | `ortools==9.15.6755`, `highspy==1.15.1` | `ortools==9.15.6755`, `highspy==1.15.1` (preserved) | Compiled with `uv pip compile` into 46 locked packages |

## Measured Before / After Benchmarks

| Metric | Legacy (CRA / Craco) | Modernized (Vite 8 / pnpm) |
| --- | --- | --- |
| Dev server cold startup | Multi-second Webpack bootstrap | `1.66 s` (`1657 ms` to HTTP 200 on `127.0.0.1:3000`) |
| Production build (`build`) | `14.77 s` (with Node `DEP0176` warning) | `0.36 s` (`364 ms` `vite build`), `2.77 s` (`tsc --noEmit && vite build`) |
| Unit test suite | `9.02 s` (5 tests) | `1.42 s` (8 tests in Vitest 5.1.0; `748 ms` runner duration) |
| JS bundle topology | Single monolithic `201.92 kB` gzip (`main.*.js`) | Lazy route chunks (`0.44 kB`–`4.73 kB` gzip) + `85.28 kB` gzip app shell + `101.60 kB` gzip `vendor-clerk` + `13.52 kB` gzip `vendor-router` + `1.03 kB` gzip `vendor-query` |
| CSS output size | `10.43 kB` gzip | `6.41 kB` gzip |

## Vercel Architectural Boundaries

- **`frontend/vercel.json`** prepares the Vite static SPA (`outputDirectory: "build"`, SPA rewrite routing, immutable asset cache headers, security response headers).
- **Backend / Worker Separation:** FastAPI (`/api/*`), MongoDB 8.0.34, Clerk secret JWT validation, and cgroup-v2 isolated OR-Tools/HiGHS cutting workers **cannot run inside Vercel serverless functions** due to execution time limits, native binary memory envelopes, and persistent lease/fencing requirements. The frontend communicates with the dedicated backend via `VITE_BACKEND_URL` and CORS.
