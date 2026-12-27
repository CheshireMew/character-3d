// Optional external geometry provider. No package downloads at runtime.
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

try {
  const resolve = createRequire(import.meta.url).resolve;
  const location = resolve("sculta-3d", {
    paths: [process.env.FORM3D_NODE_PREFIX || "D:/Tools/form3d", process.cwd()]
  });
  const { exportMesh } = await import(pathToFileURL(location).href);
  const { code, part } = JSON.parse(readFileSync(0, "utf8"));
  const bytes = await exportMesh(code, "stl", { unit: "mm", strict: true, part });
  process.stdout.write(bytes);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
