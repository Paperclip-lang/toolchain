#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_INPUTS = json.loads((ROOT / "packaging/inputs.json").read_text())
ARM_INPUTS = json.loads((ROOT / "packaging/linux-arm64-inputs.json").read_text())
MANIFEST = json.loads((ROOT / "paperclip.json").read_text())
WINDOWS_BINARIES = {
    "clang.exe", "clang-23.exe", "x86_64-w64-mingw32-clang.exe", "ld.lld.exe",
    "libLLVM-23.dll", "libclang-cpp.dll", "libc++.dll", "libunwind.dll", "llvm-ar.exe",
    "mingw32-common.cfg", "x86_64-pc-windows-gnu.cfg", "x86_64-w64-windows-gnu.cfg",
}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(directory, source):
    url, digest = source
    target = directory / url.rsplit("/", 1)[-1]
    if not target.exists():
        temporary = target.with_suffix(target.suffix + ".download")
        try:
            command = ["curl", "--fail", "--location", "--silent", "--show-error", "--retry", "2",
                       "--max-time", "180", "--output", temporary]
            sources = [url]
            if url.startswith(("https://archive.ubuntu.com/ubuntu/pool/", "https://ports.ubuntu.com/ubuntu-ports/pool/")):
                sources.append("https://snapshot.ubuntu.com/ubuntu/20261230T000000Z/pool/" + url.split("/pool/", 1)[1])
            for candidate in sources:
                if subprocess.run([*command, candidate]).returncode == 0:
                    break
            else:
                raise RuntimeError(f"Could not download {url}")
            if sha256(temporary) != digest:
                raise ValueError(f"Checksum mismatch: {url}")
            temporary.rename(target)
        finally:
            temporary.unlink(missing_ok=True)
    if sha256(target) != digest:
        raise ValueError(f"Checksum mismatch: {target}")
    return target


def linux_tree(work, inputs, platform):
    packages = ARM_INPUTS if platform == "linux-arm64" else PACKAGE_INPUTS
    triple = "aarch64-linux-gnu" if platform == "linux-arm64" else "x86_64-linux-gnu"
    original = work / "llvm"
    original.mkdir()
    with tarfile.open(fetch(inputs, packages["linux"])) as archive:
        archive.extractall(original, filter="data")
    release, = original.iterdir()

    linux = work / platform
    for subdir in ("bin", "lib/clang/23", "licenses", "openssl/include/openssl", "openssl/lib", "sysroot"):
        (linux / subdir).mkdir(parents=True)
    for source, target in (
        ("bin/clang-23", "bin/clang"),
        ("bin/lld", "bin/ld.lld"),
        ("lib/libLLVM.so.23.1", "lib/libLLVM.so.23.1"),
        ("lib/libclang-cpp.so.23.1", "lib/libclang-cpp.so.23.1"),
        ("LICENSE.TXT", "licenses/LLVM.txt"),
    ):
        shutil.copy2(release / source, linux / target)
    shutil.copytree(release / "lib/clang/23/include", linux / "lib/clang/23/include", symlinks=True)

    sysroot = linux / "sysroot"
    for package in packages["sysroot"].values():
        subprocess.run(["dpkg-deb", "-x", fetch(inputs, package), sysroot], check=True)
    for package in ("libc6", "linux-libc-dev"):
        shutil.copyfile(sysroot / "usr/share/doc" / package / "copyright", linux / "licenses" / (package + ".txt"))

    notices = work / "notices"
    for name, package in packages["notices"].items():
        subprocess.run(["dpkg-deb", "-x", fetch(inputs, package), notices], check=True)
        shutil.copyfile(notices / "usr/share/doc" / name / "copyright", linux / "licenses" / (name + ".txt"))

    for name in ("lib", "lib64"):
        path = sysroot / name
        if not path.exists() and not path.is_symlink():
            path.symlink_to("usr/" + name, target_is_directory=True)

    include = sysroot / "usr/include"
    for source in (include / "openssl", include / triple / "openssl"):
        shutil.copytree(source, linux / "openssl/include/openssl", dirs_exist_ok=True)
    for library in ("libssl.a", "libcrypto.a"):
        shutil.copyfile(sysroot / "usr/lib" / triple / library, linux / "openssl/lib" / library)
    (linux / "bin/clang.cfg").write_text(
        "--sysroot=<CFGDIR>/../sysroot\n"
        f"--gcc-install-dir=<CFGDIR>/../sysroot/usr/lib/gcc/{triple}/13\n"
        "-fuse-ld=lld\n"
    )
    subprocess.run([linux / "bin/clang", "--version"], check=True)
    smoke = work / (platform + "-smoke")
    subprocess.run(
        [linux / "bin/clang", "-x", "c", "-", "-o", smoke],
        input=b'#include <stdio.h>\nint main(void) { puts("Paper toolchain"); }\n',
        check=True,
    )
    subprocess.run([smoke], check=True)
    shutil.rmtree(original)
    shutil.rmtree(notices)


def macos_tree(work, platform, openssl, license_path):
    tree = work / platform
    (tree / "bin").mkdir(parents=True)
    driver = tree / "bin/clang"
    driver.write_text('#!/bin/sh\nexec /usr/bin/xcrun --sdk macosx clang "$@"\n')
    driver.chmod(0o755)
    shutil.copytree(openssl / "include" / "openssl", tree / "openssl/include/openssl")
    (tree / "openssl/lib").mkdir()
    for name in ("libssl.a", "libcrypto.a"):
        shutil.copyfile(openssl / "lib" / name, tree / "openssl/lib" / name)
    shutil.copyfile(license_path, tree / "openssl/LICENSE.txt")


def windows_tree(work, inputs):
    windows = work / "windows"
    with zipfile.ZipFile(fetch(inputs, PACKAGE_INPUTS["windows"])) as archive:
        for item in archive.infolist():
            path = item.filename.partition("/")[2]
            if not path or item.is_dir():
                continue
            keep = (
                path == "LICENSE.TXT"
                or path.startswith(("include/", "x86_64-w64-mingw32/", "lib/clang/23/include/"))
                or (path.startswith("bin/") and path.removeprefix("bin/") in WINDOWS_BINARIES)
                or (path.startswith("lib/clang/23/lib/windows/") and "x86_64" in path)
            )
            if keep:
                relative = Path(path)
                if relative.is_absolute() or ".." in relative.parts:
                    raise ValueError(f"Invalid archive path: {path}")
                target = windows / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, target.open("wb") as stream:
                    shutil.copyfileobj(source, stream)
    for executable in WINDOWS_BINARIES:
        if not (windows / "bin" / executable).is_file():
            raise ValueError(f"Missing Windows tool: {executable}")


def package_payload(work, output, platform, name, bin_os):
    package = output / name
    payload = package / "payload"
    payload.mkdir(parents=True)
    for directory in ("bin", "lib"):
        shutil.copytree(ROOT / directory, package / directory)
    (package / "bin/paper-clang").chmod(0o755)
    for file in ("LICENSE", "README.md"):
        shutil.copyfile(ROOT / file, package / file)
    manifest = dict(MANIFEST)
    if name != "toolchain":
        manifest["name"] = name
        manifest["bin"] = {"paper-clang": {bin_os: MANIFEST["bin"]["paper-clang"][bin_os]}}
        del manifest["dependencies"]
    (package / "paperclip.json").write_text(json.dumps(manifest, indent=2) + "\n")

    archive = payload / (platform + ".tar.xz")
    tar_command = [
        shutil.which("gtar") or "tar", "--sort=name", "--mtime=@0", "--numeric-owner", "--owner=0", "--group=0",
        "-C", work, "-cf", "-", platform,
    ]
    with subprocess.Popen(tar_command, stdout=subprocess.PIPE) as tar, archive.open("wb") as stream:
        try:
            subprocess.run(["xz", "-T2", "-6"], stdin=tar.stdout, stdout=stream, check=True)
        finally:
            tar.stdout.close()
        if tar.wait() != 0:
            raise RuntimeError(f"Could not archive the {platform} toolchain")
    if archive.stat().st_size > 63 * 1024 * 1024:
        raise ValueError(f"{archive} leaves insufficient space for the 64 MiB registry archive")
    (payload / "checksums.json").write_text(json.dumps({platform: sha256(archive)}, indent=2) + "\n")
    print(package, archive.stat().st_size, flush=True)


def main():
    parser = argparse.ArgumentParser(description="Build Paperclip toolchain packages.")
    parser.add_argument("--inputs", type=Path, default=ROOT / "inputs")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--platform", choices=("all", "linux", "windows", "linux-arm64", "macos-arm64", "macos-x64"), default="all")
    parser.add_argument("--openssl-root", type=Path)
    parser.add_argument("--openssl-license", type=Path)
    args = parser.parse_args()
    inputs = args.inputs.resolve()
    output = args.out.resolve()
    inputs.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix=".toolchain-", dir=output.parent) as temp:
        work = Path(temp)
        if args.platform in ("all", "linux"):
            linux_tree(work, inputs, "linux")
            package_payload(work, output, "linux", "toolchain", "linux")
        if args.platform in ("all", "windows"):
            windows_tree(work, inputs)
            package_payload(work, output, "windows", "toolchain-windows-x64", "win32")
        if args.platform == "linux-arm64":
            linux_tree(work, inputs, args.platform)
            package_payload(work, output, args.platform, "toolchain-linux-arm64", "linux")
        if args.platform.startswith("macos-"):
            if not args.openssl_root or not args.openssl_license:
                parser.error("macOS packaging requires --openssl-root and --openssl-license")
            macos_tree(work, args.platform, args.openssl_root, args.openssl_license)
            package_payload(work, output, args.platform, "toolchain-" + args.platform, "darwin")


if __name__ == "__main__":
    main()
