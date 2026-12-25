import { createHash } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import { resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../frontend/", import.meta.url));
const hash = createHash("sha256");
const inputs = ["index.html", "vite.config.ts", "package.json", "pnpm-lock.yaml"];
for (const dir of ["src", "public"]) {
  for (const entry of readdirSync(resolve(root, dir), { recursive: true, withFileTypes: true })) {
    if (entry.isFile()) inputs.push(resolve(entry.parentPath, entry.name).slice(root.length).replaceAll(sep, "/"));
  }
}
for (const name of inputs.sort()) {
  hash.update(name + "\0").update(createHash("sha256").update(readFileSync(resolve(root, name))).digest());
}
console.log(hash.digest("hex"));
