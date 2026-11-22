import { createBrandServer, screens, themes } from "./preview.mjs";

const [requested = "4317"] = process.argv.slice(2);
const port = Number(requested);
if (!Number.isInteger(port) || port < 1024 || port > 65535) throw new Error("Use a local port between 1024 and 65535");
const server = await createBrandServer({ port, cache: "interactive" });
await server.listen();
for (const theme of themes) {
  console.log(theme);
  for (const screen of screens) console.log(`  ${screen.name} http://127.0.0.1:${port}${screen.url}?brand=${theme}`);
}
console.log("Loopback only. Clerk and API are synthetic fixtures.");
