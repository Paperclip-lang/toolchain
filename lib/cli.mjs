import { spawnSync } from "node:child_process";
import { prepareToolchain } from "./toolchain.mjs";

try {
  const { clang } = prepareToolchain();
  const result = spawnSync(clang, process.argv.slice(2), { stdio: "inherit" });
  if (result.error) throw result.error;
  process.exitCode = result.status ?? 1;
} catch (error) {
  console.error("paper-clang: " + error.message);
  process.exitCode = 1;
}
