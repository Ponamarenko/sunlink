import { cp, mkdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "dist");

await rm(out, { recursive: true, force: true });
await mkdir(out, { recursive: true });
for (const entry of ["index.html", "styles.css", "src"]) {
  await cp(join(root, entry), join(out, entry), { recursive: true });
}
console.log(`SunLink Web build ready: ${out}`);
