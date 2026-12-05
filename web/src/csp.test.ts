import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

// Vitest runs from web/, where both files live.
const read = (file: string) => readFileSync(file, "utf8");

// nginx allows the inline theme script by hash, so an edit to the script that
// misses default.conf would be blocked in the browser without any error here.
it("allows the inline theme script in the nginx Content-Security-Policy", () => {
  const script = /<script>([\s\S]*?)<\/script>/.exec(read("index.html"))?.[1] ?? "";
  const hash = createHash("sha256").update(script).digest("base64");
  expect(script).toContain("dataset.theme");
  expect(read("default.conf")).toContain(`'sha256-${hash}'`);
});
