# Paper toolchain

Clang and LLD 23.1.8 with native C headers and runtime libraries for Linux and Windows x64. Paper installs `toolchain` as a dependency. To install the driver on its own:

```sh
paperclip install -g toolchain
paper-clang --version
```

The Linux payload includes the Ubuntu 24.04 glibc sysroot and static OpenSSL development libraries. The Windows payload uses LLVM-MinGW with UCRT. This toolchain targets native C builds, including Paper's C backend. Node.js 20+ and the system `tar` command are needed to unpack the selected payload into the user cache. On Linux, the Clang executable runs on x86-64 glibc systems with libstdc++, zlib and zstd available.

## Build the packages

On Linux with Python 3.12+, GNU tar, xz and dpkg-deb:

```sh
python3 scripts/build.py --inputs inputs --out dist
```

The script downloads and verifies the inputs listed in [inputs.json](packaging/inputs.json). It creates two directories for the Paperclip registry publisher, each below the registry's 64 MiB archive limit. Publish `dist/toolchain-windows-x64` before `dist/toolchain` so Paperclip can resolve the dependency.

## Licenses and sources

The packaging and launchers are under the [Apache License 2.0](LICENSE). Each payload includes the notices for its bundled components. LLVM and MinGW-w64 are taken from [LLVM-MinGW 20261215](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261215). The Linux sysroot comes from the Ubuntu 24.04 packages pinned in the input list. Matching source packages are available for [glibc](https://launchpad.net/ubuntu/+source/glibc/2.39-0ubuntu8.14), [GCC 13](https://launchpad.net/ubuntu/+source/gcc-13/13.3.0-6ubuntu2~24.04.2), [GCC 14](https://launchpad.net/ubuntu/+source/gcc-14/14.2.0-4ubuntu2~24.04.2), [Linux headers](https://launchpad.net/ubuntu/+source/linux/6.8.0-163.163) and [OpenSSL](https://launchpad.net/ubuntu/+source/openssl/3.0.13-0ubuntu3.18).
