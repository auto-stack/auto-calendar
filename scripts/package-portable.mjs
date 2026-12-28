#!/usr/bin/env node
// Cross-platform portable packager for AutoCalendar via AutoPacs.

import { cpSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const defaultOs = process.platform === "win32" ? "windows" : "linux";
const defaultArch = process.arch === "arm64" ? "aarch64" : process.arch === "x64" ? "x86_64" : process.arch;

async function main() {
  const { values } = parseArgs({
    options: {
      "output-dir": { type: "string" },
      commit: { type: "string" },
      tag: { type: "string" },
      version: { type: "string" },
      os: { type: "string" },
      arch: { type: "string" },
      binary: { type: "string" },
      packager: { type: "string" },
      "pacs-root": { type: "string" },
      products: { type: "string" },
      approvals: { type: "string" },
      "patch-from-dir": { type: "string" },
      "release-notes": { type: "string" },
    },
  });

  const outputDir = values["output-dir"];
  const commit = values.commit;
  const tag = values.tag;
  const osName = values.os || defaultOs;
  const arch = values.arch || defaultArch;
  const pacsRoot = resolve(values["pacs-root"] || join(repoRoot, "..", "auto-pacs"));

  if (!outputDir) throw new Error("--output-dir is required");
  if (!commit || !/^[0-9a-f]{40}$/u.test(commit)) throw new Error("--commit must be 40 lowercase hex chars");
  if (!tag) throw new Error("--tag is required");

  const { packagePayload, verifyPayload } = await import(pathToFileURL(join(pacsRoot, "scripts", "package-payload.mjs")).href);

  const ext = osName === "windows" ? ".exe" : "";
  const binary = resolve(values.binary || join(repoRoot, "target", "native", "auto-calendar" + ext));
  if (osName !== defaultOs || arch !== defaultArch) throw new Error("Package the native executable on the target platform");
  if (!lstatSync(binary).isFile()) throw new Error("Expected a regular native executable");
  const pac = join(repoRoot, "pac.at");
  const version = /^version:\s*"([^"]+)"/mu.exec(readFileSync(pac, "utf8"))?.[1];
  if (!version || (values.version && values.version !== version)) throw new Error("Version mismatch with pac.at");
  const run = flag => execFileSync(binary, [flag], { encoding: "utf8", timeout: 10000, windowsHide: true }).trim();
  if (run("--version") !== "AutoCalendar " + version) throw new Error("Native binary version mismatch");
  if (!run("--self-check").startsWith("PASS AutoCalendar native UI")) throw new Error("Native self-check failed");

  const stage = mkdtempSync(join(tmpdir(), "auto-calendar-pkg-"));
  try {
    const inputDir = join(stage, "input");
    mkdirSync(inputDir, { recursive: true });

    cpSync(binary, join(inputDir, "auto-calendar" + ext));

    const packager = values.packager || process.env.PACS_PACKAGER;
    const products = values.products || join(pacsRoot, "catalog", "products.at");
    const approvals = values.approvals || join(pacsRoot, "catalog", "approved-repositories.json");

    const res = packagePayload({
      inputDir,
      pac,
      outputDir,
      emitFilemap: true,
      patchFromDir: values["patch-from-dir"],
      os: osName,
      arch,
      commit,
      tag,
      entrypoint: `auto-calendar${ext}`,
      releaseNotes: values["release-notes"],
      products,
      approvals,
      packager,
    });

    const absOut = resolve(outputDir);
    const verified = verifyPayload({
      pac,
      outputDir: absOut,
      os: osName,
      arch,
      commit,
      tag,
      entrypoint: `auto-calendar${ext}`,
      releaseNotes: values["release-notes"],
      products,
      approvals,
      packager,
    });
    if (!verified.verified) {
      throw new Error("packagePayload verify-only failed");
    }

    const artifactRaw = readFileSync(join(absOut, "artifact.json"), "utf8");
    const uniqueArtifactName = `${res.zip}.artifact.json`;
    writeFileSync(join(absOut, uniqueArtifactName), artifactRaw, "utf8");

    process.stdout.write(
      `${JSON.stringify({ ...res, artifact_asset: uniqueArtifactName, sha256: verified.sha256, bytes: verified.bytes, verified: verified.verified }, null, 2)}\n`,
    );
  } finally {
    rmSync(stage, { recursive: true, force: true });
  }
}

main().catch((err) => {
  process.stderr.write(`package-portable failed: ${err.message}\n`);
  process.exitCode = 1;
});
