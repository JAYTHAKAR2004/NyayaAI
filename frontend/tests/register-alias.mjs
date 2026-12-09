import { register } from "node:module";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const testsDir = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.resolve(testsDir, "..", "src");

const resolverCode = `
import { existsSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const SRC_ROOT = ${JSON.stringify(srcRoot)};

function resolveCandidateFile(basePath) {
  const candidates = [
    basePath,
    basePath + ".ts",
    basePath + ".tsx",
    basePath + ".mjs",
    basePath + ".js",
    path.join(basePath, "index.ts"),
    path.join(basePath, "index.tsx"),
  ];
  for (const candidate of candidates) {
    if (existsSync(candidate) && statSync(candidate).isFile()) {
      return pathToFileURL(candidate).href;
    }
  }
  return null;
}

export async function resolve(specifier, context, nextResolve) {
  if (specifier.startsWith("@/")) {
    const rel = specifier.slice(2);
    const resolved = resolveCandidateFile(path.join(SRC_ROOT, rel));
    if (resolved) {
      return nextResolve(resolved, context);
    }
  }

  if (
    (specifier.startsWith("./") || specifier.startsWith("../")) &&
    context.parentURL &&
    context.parentURL.startsWith("file:") &&
    !context.parentURL.includes("node_modules")
  ) {
    const parentPath = path.dirname(fileURLToPath(context.parentURL));
    const resolved = resolveCandidateFile(path.resolve(parentPath, specifier));
    if (resolved) {
      return nextResolve(resolved, context);
    }
  }

  return nextResolve(specifier, context);
}
`;

const dataUrl = `data:text/javascript;base64,${Buffer.from(resolverCode).toString("base64")}`;
register(dataUrl, pathToFileURL(path.join(testsDir, "register-alias.mjs")).href);
