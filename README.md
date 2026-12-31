# Paper toolchain

Toolchain package revision 23.1.9 supports Linux x64 and ARM64, Windows x64, Apple Silicon and Intel macOS. Paper installs `toolchain` as a dependency. To install the driver on its own:

```sh
paperclip install -g toolchain
paper-clang --version
```

The Linux payloads include Clang and LLD 23.1.8, the Ubuntu 24.04 glibc sysroot and static OpenSSL for their architecture. The Windows payload uses LLVM-MinGW with UCRT. The macOS payloads include static OpenSSL and invoke Apple Clang with the SDK installed by Xcode Command Line Tools. The standalone `paper-clang` command uses Node.js 20+ and system `tar`. The native Paper runner uses the payload directly. Linux hosts need libstdc++, zlib and zstd.

## Build the packages

On Linux with Python 3.12+, GNU tar, xz and dpkg-deb:

```sh
python3 scripts/build.py --inputs inputs --out dist
```

The default build creates the two x64 Linux and Windows packages. On a Linux ARM64 host, use `--platform linux-arm64` with the pinned [ARM64 inputs](packaging/linux-arm64-inputs.json). The macOS jobs build static OpenSSL and pass its installation and license to `--platform macos-arm64` or `--platform macos-x64` using `--openssl-root` and `--openssl-license`. Building a macOS payload uses GNU tar and xz.

The [build workflow](.github/workflows/build.yml) uploads the package directories as artifacts. Publish the four platform dependencies before `toolchain` so Paperclip can resolve the graph. Every archive fits the registry's 64 MiB limit.

## Licenses and sources

The packaging and launchers are under the [Apache License 2.0](LICENSE). Each payload includes the notices for its bundled components. LLVM and MinGW-w64 are taken from [LLVM-MinGW 20261215](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261215). The Linux sysroot comes from the Ubuntu 24.04 packages pinned in the input list. Matching source packages are available for [glibc](https://launchpad.net/ubuntu/+source/glibc/2.39-0ubuntu8.14), [GCC 13](https://launchpad.net/ubuntu/+source/gcc-13/13.3.0-6ubuntu2~24.04.2), [GCC 14](https://launchpad.net/ubuntu/+source/gcc-14/14.2.0-4ubuntu2~24.04.2), [Linux headers](https://launchpad.net/ubuntu/+source/linux/6.8.0-163.163) and [OpenSSL](https://launchpad.net/ubuntu/+source/openssl/3.0.13-0ubuntu3.18).
