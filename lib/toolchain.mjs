import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));

export function prepareToolchain() {
  const windows = process.platform === "win32";
  const platforms = {
    "linux-x64": ["linux", "toolchain"],
    "linux-arm64": ["linux-arm64", "toolchain-linux-arm64"],
    "win32-x64": ["windows", "toolchain-windows-x64"],
    "darwin-arm64": ["macos-arm64", "toolchain-macos-arm64"],
    "darwin-x64": ["macos-x64", "toolchain-macos-x64"],
  };
  const host = platforms[process.platform + "-" + process.arch];
  if (!host) throw new Error("unsupported host for the bundled toolchain");
  const [platform, dependency] = host;
  const file = platform + ".tar.xz";
  const local = join(root, "payload");
  const payload = existsSync(join(local, file)) ? local : join(root, "..", dependency, "payload");
  const payloads = JSON.parse(readFileSync(join(payload, "checksums.json"), "utf8"));
  const digest = payloads[platform];
  if (typeof digest !== "string" || !/^[0-9a-f]{64}$/.test(digest)) {
    throw new Error("invalid checksum for the bundled " + platform + " toolchain");
  }

  const cacheRoot = windows
    ? process.env.LOCALAPPDATA || join(homedir(), "AppData", "Local")
    : process.env.XDG_CACHE_HOME || join(homedir(), ".cache");
  const cache = join(cacheRoot, "paperclip-toolchain");
  const destination = join(cache, platform + "-" + digest);
  const clangRelative = join(platform, "bin", windows ? "x86_64-w64-mingw32-clang.exe" : "clang");
  const clang = join(destination, clangRelative);
  if (!existsSync(clang)) {
    const archive = join(payload, file);
    const actual = createHash("sha256").update(readFileSync(archive)).digest("hex");
    if (actual !== digest) throw new Error("bundled toolchain archive checksum mismatch");

    mkdirSync(cache, { recursive: true, mode: 0o700 });
    const staging = mkdtempSync(join(cache, ".extract-"));
    try {
      const tar = windows ? join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe") : "tar";
      const result = spawnSync(tar, ["-xJf", archive, "-C", staging], { encoding: "utf8", windowsHide: true });
      if (result.error || result.status !== 0) {
        throw new Error("could not unpack the bundled toolchain: " + (result.error?.message || result.stderr.trim()));
      }
      if (!statSync(join(staging, clangRelative)).isFile()) throw new Error("toolchain archive is missing Clang");
      try {
        renameSync(staging, destination);
      } catch (error) {
        // Another process may have finished unpacking the same archive.
        if (!existsSync(clang)) throw error;
      }
    } finally {
      rmSync(staging, { recursive: true, force: true });
    }
  }
  return { clang, openSslRoot: windows ? undefined : join(destination, platform, "openssl") };
}
