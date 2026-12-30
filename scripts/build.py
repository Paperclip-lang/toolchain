#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_INPUTS = json.loads((ROOT / "packaging/inputs.json").read_text())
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
            with urllib.request.urlopen(url, timeout=90) as response, temporary.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            if sha256(temporary) != digest:
                raise ValueError(f"Checksum mismatch: {url}")
            temporary.rename(target)
        finally:
            temporary.unlink(missing_ok=True)
    if sha256(target) != digest:
        raise ValueError(f"Checksum mismatch: {target}")
    return target


def linux_tree(work, inputs):
    original = work / "llvm"
    original.mkdir()
    with tarfile.open(fetch(inputs, PACKAGE_INPUTS["linux"])) as archive:
        archive.extractall(original, filter="data")
    release, = original.iterdir()

    linux = work / "linux"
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
    for package in PACKAGE_INPUTS["sysroot"].values():
        subprocess.run(["dpkg-deb", "-x", fetch(inputs, package), sysroot], check=True)
    for package in ("libc6", "linux-libc-dev"):
        shutil.copyfile(sysroot / "usr/share/doc" / package / "copyright", linux / "licenses" / (package + ".txt"))

    notices = work / "notices"
    for name, package in PACKAGE_INPUTS["notices"].items():
        subprocess.run(["dpkg-deb", "-x", fetch(inputs, package), notices], check=True)
        shutil.copyfile(notices / "usr/share/doc" / name / "copyright", linux / "licenses" / (name + ".txt"))

    for name in ("lib", "lib64"):
        path = sysroot / name
        if not path.exists() and not path.is_symlink():
            path.symlink_to("usr/" + name, target_is_directory=True)

    include = sysroot / "usr/include"
    for source in (include / "openssl", include / "x86_64-linux-gnu/openssl"):
        shutil.copytree(source, linux / "openssl/include/openssl", dirs_exist_ok=True)
    for library in ("libssl.a", "libcrypto.a"):
        shutil.copyfile(sysroot / "usr/lib/x86_64-linux-gnu" / library, linux / "openssl/lib" / library)
    (linux / "bin/clang.cfg").write_text(
        "--sysroot=<CFGDIR>/../sysroot\n"
        "--gcc-install-dir=<CFGDIR>/../sysroot/usr/lib/gcc/x86_64-linux-gnu/13\n"
        "-fuse-ld=lld\n"
    )
    subprocess.run([linux / "bin/clang", "--version"], check=True)
    smoke = work / "smoke"
    subprocess.run(
        [linux / "bin/clang", "-x", "c", "-", "-o", smoke],
        input=b'#include <stdio.h>\nint main(void) { puts("Paper toolchain"); }\n',
        check=True,
    )
    subprocess.run([smoke], check=True)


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


def package_payload(work, output, platform, name, manifest):
    package = output / name
    payload = package / "payload"
    payload.mkdir(parents=True)
    for directory in ("bin", "lib"):
        shutil.copytree(ROOT / directory, package / directory)
    (package / "bin/paper-clang").chmod(0o755)
    for file in ("LICENSE", "README.md"):
        shutil.copyfile(ROOT / file, package / file)
    shutil.copyfile(ROOT / manifest, package / "paperclip.json")

    archive = payload / (platform + ".tar.xz")
    tar_command = [
        "tar", "--sort=name", "--mtime=@0", "--numeric-owner", "--owner=0", "--group=0",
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
    parser = argparse.ArgumentParser(description="Build the two Paperclip toolchain packages.")
    parser.add_argument("--inputs", type=Path, default=ROOT / "inputs")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--platform", choices=("all", "linux", "windows"), default="all")
    args = parser.parse_args()
    inputs = args.inputs.resolve()
    output = args.out.resolve()
    inputs.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix=".toolchain-", dir=output.parent) as temp:
        work = Path(temp)
        if args.platform in ("all", "linux"):
            linux_tree(work, inputs)
            package_payload(work, output, "linux", "toolchain", "paperclip.json")
        if args.platform in ("all", "windows"):
            windows_tree(work, inputs)
            package_payload(work, output, "windows", "toolchain-windows-x64", "packaging/toolchain-windows-x64.json")


if __name__ == "__main__":
    main()
