#!/usr/bin/env node
// Keep the portable entry point, with the same native builder on Windows and Linux.
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const python = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const builder = fileURLToPath(new URL("./build-native.py", import.meta.url));
const args = process.argv.slice(2).map(arg => arg.replace(/^--auto-cli(?==|$)/u, "--auto"));
const result = spawnSync(python, ["-X", "utf8", builder, ...args], { stdio: "inherit" });
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
