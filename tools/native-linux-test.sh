#!/usr/bin/env bash
# Native hosted ephemeral test only. The caller creates a fresh private source
# snapshot, dependency store and logs. No provider, credentials or publication.
set -euo pipefail
umask 077
if [[ $# -ne 3 ]]; then
  echo 'Expected architecture, exact Rust version and disposable test directory.' >&2
  exit 1
fi
arch=$1
rust_version=$2
root=$3
[[ "$arch" == x86_64 || "$arch" == aarch64 ]]
[[ "$(uname -m)" == "$arch" && "$rust_version" == 1.100.1 ]]
[[ "$root" == /* && -d "$root/source" && -d "$root/logs" ]]
[[ "$CARGO_TARGET_DIR" == "$root/target" && "$CARGO_HOME" == "$root/cargo" ]]
[[ "$HOME" == "$root/home" ]]
cd "$root/source"
src=$PWD
reference="$src/dot-cli"
cargo_rust="$CARGO_TARGET_DIR/release/dot-cli-rust"
rust="$root/dot-cli-rust"
c="$src/prototypes/c/dot-cli-c"
cpp="$src/prototypes/cpp/dot-cli-cpp"
assembly="$src/prototypes/assembly/dot-cli-asm"

# The Python harnesses return nonzero for failed tests. Also demand the
# expected cardinality and exact OK (no skips or unexpected successes).
run_count() {
  local label=$1 count=$2
  shift 2
  local log="$root/logs/$label.log"
  printf '\n=== %s ===\n' "$label"
  "$@" 2>&1 | tee "$log"
  grep -Eq "^Ran $count tests? in " "$log"
  grep -Fxq 'OK' "$log"
}
pair() {
  local label=$1 first=$2 second=$3
  run_count "$label" 8 python3 -B conformance/local_protocol.py --reference "$first" --candidate "$second"
}
extended() {
  local label=$1 candidate=$2 peer=$3
  run_count "$label" 9 python3 -B conformance/native_hardening.py --reference "$reference" --candidate "$candidate" --peer "$peer"
}
native_identity() {
  python3 - "$arch" "$@" <<'PY'
import pathlib, stat, struct, sys
expected = {"x86_64": 62, "aarch64": 183}[sys.argv[1]]
for name in sys.argv[2:]:
    path = pathlib.Path(name)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 64 <= info.st_size <= 64*1024**2:
        raise SystemExit(f"Expected bounded regular single-link native ELF binary: {path.name}")
    with path.open("rb") as f:
        header = f.read(64)
    if header[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<HH", header, 16) != (3, expected):
        raise SystemExit(f"Wrong architecture or ELF type: {path.name}")
    print(f"Native {sys.argv[1]} ELF64 ET_DYN: {path.name}")
PY
}

# Cargo must consume only the setup step's lockfile-pinned dependency data.
# This is Cargo offline resolution, not an OS network sandbox.
cargo "+$rust_version" test --locked --offline --manifest-path prototypes/rust/Cargo.toml 2>&1 | tee "$root/logs/rust-tests.log"
grep -Eq '^test result: ok\. 10 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out;' "$root/logs/rust-tests.log"
cargo "+$rust_version" build --release --locked --offline --manifest-path prototypes/rust/Cargo.toml
# Cargo may hard-link its release product into deps. Keep the strict single-
# link guard by testing a byte-identical, exclusively staged fresh copy.
python3 -B tools/stage-native-elf.py "$cargo_rust" "$rust"
cmp -s "$cargo_rust" "$rust"
make -C prototypes/c -j2
make -C prototypes/cpp -j2
make -C prototypes/assembly -j2 all reject-probe
native_identity "$rust" "$c" "$cpp" "$assembly" "$src/prototypes/assembly/decision-test.so" "$src/prototypes/assembly/reject-probe"
for binary in "$c" "$cpp" "$assembly"; do
  python3 -B conformance/verify_native_elf.py "$binary"
done
# The Rust binary is independently built from the locked crate, not linked
# to Jansson/OpenSSL; do not apply the C-family library policy to it.
sha256sum "$rust" "$c" "$cpp" "$assembly"
# Local file-mail protocol and focused stages only; no actual mail delivery.
# Use the exact staged Rust executable already byte-compared and identity-checked.
run_count rust-selected-sent 8 python3 -B conformance/mail_sent_binding.py --reference "$reference" --candidate "$rust"
run_count rust-selected-reply 8 python3 -B conformance/mail_selected_reply.py --reference "$reference" --candidate "$rust"
run_count rust-mail-prepare 8 python3 -B conformance/mail_prepare.py --reference "$reference" --candidate "$rust"
run_count rust-mail-full-local 8 python3 -B conformance/mail_protocol.py --reference "$reference" --candidate "$rust"
run_count c-mail-prepare 11 python3 -B conformance/mail_c_prepare.py --reference "$reference" --candidate "$c"
run_count rust-c-mail-prepare 11 python3 -B conformance/mail_c_prepare.py --reference "$rust" --candidate "$c"
run_count c-selected-sent 12 python3 -B conformance/mail_c_sent.py --reference "$reference" --candidate "$c"
run_count rust-c-selected-sent 12 python3 -B conformance/mail_c_sent.py --reference "$rust" --candidate "$c"
run_count c-selected-reply 12 python3 -B conformance/mail_c_reply.py --reference "$reference" --candidate "$c"
run_count rust-c-selected-reply 12 python3 -B conformance/mail_c_reply.py --reference "$rust" --candidate "$c"
run_count c-mail-full-local 8 python3 -B conformance/mail_protocol.py --reference "$reference" --candidate "$c"
run_count rust-c-mail-full-local 8 python3 -B conformance/mail_protocol.py --reference "$rust" --candidate "$c"
run_count assembly-core 3 python3 -B prototypes/assembly/test_decision.py prototypes/assembly/decision-test.so -v
python3 -B prototypes/assembly/test_adapter_gate.py "$reference" "$src/prototypes/assembly/reject-probe"

# Actual five complete local-manual implementations including the hybrid
# assembly/C frontend, all ten unordered pairs (both roles within harness).
labels=(python rust c cpp assembly)
binaries=("$reference" "$rust" "$c" "$cpp" "$assembly")
pairs=0
for ((i=0;i<${#labels[@]};i++)); do
  for ((j=i+1;j<${#labels[@]};j++)); do
    pair "${labels[i]}-${labels[j]}" "${binaries[i]}" "${binaries[j]}"
    pairs=$((pairs+1))
  done
done
[[ "$pairs" == 10 ]]
extended c-extended "$c" "$cpp"
extended cpp-extended "$cpp" "$c"

# Independently instrument C, C++, and the C portion of the assembly adapter.
# The real assembly leaf is separately tested by the exhaustive oracle.
# Keep the original optimized executables for the matrix above.
san="$root/sanitized"
mkdir "$san"
common=(-O1 -g -Wall -Wextra -Wpedantic -Werror -Wformat=2 -Wconversion -Wshadow
        -fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=3 -fPIE
        "-fsanitize=address,undefined" -fno-omit-frame-pointer -fno-sanitize-recover=all)
link=(-pie "-Wl,-z,relro,-z,now,-z,noexecstack" "-fsanitize=address,undefined")
read -r -a includes <<< "$(pkg-config --cflags jansson openssl)"
read -r -a libs <<< "$(pkg-config --libs jansson openssl)"
cc -std=c17 -fno-common "${common[@]}" "${includes[@]}" prototypes/c/dot_local.c "${link[@]}" "${libs[@]}" -o "$san/c"
c++ -std=c++20 "${common[@]}" "${includes[@]}" prototypes/cpp/dot_local.cpp "${link[@]}" "${libs[@]}" -o "$san/cpp"
cc -std=c17 "${common[@]}" "${includes[@]}" prototypes/assembly/adapter.c "prototypes/assembly/decision_$arch.S" "${link[@]}" "${libs[@]}" -o "$san/assembly"
native_identity "$san/c" "$san/cpp" "$san/assembly"
for binary in "$san/c" "$san/cpp" "$san/assembly"; do
  readelf -W -d "$binary" > "$root/logs/$(basename "$binary")-san-elf.log"
  grep -Fq 'libasan.so.' "$root/logs/$(basename "$binary")-san-elf.log"
  grep -Fq 'libubsan.so.' "$root/logs/$(basename "$binary")-san-elf.log"
done
pair python-c-sanitized "$reference" "$san/c"
pair python-cpp-sanitized "$reference" "$san/cpp"
pair c-cpp-sanitized "$san/c" "$san/cpp"
pair python-assembly-sanitized "$reference" "$san/assembly"
extended c-sanitized-extended "$san/c" "$san/cpp"
run_count c-mail-prepare-sanitized 11 python3 -B conformance/mail_c_prepare.py --reference "$reference" --candidate "$san/c"
run_count c-selected-sent-sanitized 12 python3 -B conformance/mail_c_sent.py --reference "$reference" --candidate "$san/c"
run_count c-selected-reply-sanitized 12 python3 -B conformance/mail_c_reply.py --reference "$reference" --candidate "$san/c"
run_count c-mail-full-local-sanitized 8 python3 -B conformance/mail_protocol.py --reference "$reference" --candidate "$san/c"
extended cpp-sanitized-extended "$san/cpp" "$san/c"
printf '\nPASS %s: 10 real pair groups (8 tests each), C/C++ hardening, Rust/C bounded full local-file mail, C preparation/selected-Sent/selected-reply (Python/Rust and sanitizer), assembly core/reject, and sanitizer suites.\n' "$arch"
