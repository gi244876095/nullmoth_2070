#!/usr/bin/env python3
"""Drop unresolved weak flat-namespace imports of NVK's optional Vulkan entrypoints.

Mesa generates NVK and WSI entrypoint tables that mention every Vulkan command. On macOS, commands the driver does not
implement remain weak flat-namespace imports in __DATA_CONST (`_nvk_*`, `_vk_cmd_enqueue_*`, `_wsi_*`), so dyld walks
the flat namespace for all ~3,000 of them at every dlopen (#682: about 0.2 s in every process that loads NVK). The
entries are meant to be NULL. This rewrites the LC_DYLD_INFO bind stream of the linked, unsigned dylib to omit those
weak flat-namespace bind records: the table's zeroed slots stay zero and dyld has nothing to resolve. Weak imports with
a real dylib ordinal (for example the optional libdrm of the nouveau backend) and all strong binds are preserved.

Usage:
  nvk_drop_weak_imports.py <libvulkan_nouveau.dylib>   # edit the unsigned dylib in place
  nvk_drop_weak_imports.py --check <dylib>             # report only; exit 1 if any targeted bind remains
  nvk_drop_weak_imports.py --selftest
"""
import struct
import sys

LC_DYLD_INFO = 0x22
LC_DYLD_INFO_ONLY = 0x80000022

BIND_OPCODE_MASK = 0xF0
BIND_IMMEDIATE_MASK = 0x0F
BIND_OPCODE_DONE = 0x00
BIND_OPCODE_SET_DYLIB_ORDINAL_IMM = 0x10
BIND_OPCODE_SET_DYLIB_ORDINAL_ULEB = 0x20
BIND_OPCODE_SET_DYLIB_SPECIAL_IMM = 0x30
BIND_OPCODE_SET_SYMBOL_TRAILING_FLAGS_IMM = 0x40
BIND_OPCODE_SET_TYPE_IMM = 0x50
BIND_OPCODE_SET_ADDEND_SLEB = 0x60
BIND_OPCODE_SET_SEGMENT_AND_OFFSET_ULEB = 0x70
BIND_OPCODE_ADD_ADDR_ULEB = 0x80
BIND_OPCODE_DO_BIND = 0x90
BIND_OPCODE_DO_BIND_ADD_ADDR_ULEB = 0xA0
BIND_OPCODE_DO_BIND_ADD_ADDR_IMM_SCALED = 0xB0
BIND_OPCODE_DO_BIND_ULEB_TIMES_SKIPPING_ULEB = 0xC0
BIND_OPCODE_THREADED = 0xD0

BIND_SYMBOL_FLAGS_WEAK_IMPORT = 0x1
POINTER_SIZE = 8
MASK64 = (1 << 64) - 1


def _uleb(data, i):
    value = 0
    shift = 0
    while True:
        if i >= len(data):
            raise ValueError("truncated ULEB128")
        byte = data[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, i
        shift += 7
        if shift > 70:
            raise ValueError("ULEB128 too long")


def _sleb(data, i):
    value = 0
    shift = 0
    while True:
        if i >= len(data):
            raise ValueError("truncated SLEB128")
        byte = data[i]
        i += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not (byte & 0x80):
            if byte & 0x40:
                value -= 1 << shift
            return value, i
        if shift > 70:
            raise ValueError("SLEB128 too long")


def _enc_uleb(value):
    if value < 0:
        raise ValueError("negative ULEB128")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _enc_sleb(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        done = (value == 0 and not (byte & 0x40)) or (value == -1 and (byte & 0x40))
        out.append(byte if done else byte | 0x80)
        if done:
            return bytes(out)


def parse_bind_stream(blob):
    """Parse a legacy dyld bind byte stream into self-contained bind records.

    Each record is (ordinal, symbol, flags, type, addend, segment, segment_offset). The ordinal is signed: negative
    values are the Mach-O special ordinals (-1 self, -2 flat namespace, -3 weak lookup).
    """
    records = []
    i = 0
    ordinal = 0
    symbol = None
    flags = 0
    type_ = 1
    addend = 0
    segment = 0
    offset = 0

    def emit():
        if symbol is None:
            raise ValueError("DO_BIND without a symbol")
        records.append((ordinal, symbol, flags, type_, addend, segment, offset))

    while i < len(blob):
        op = blob[i]
        i += 1
        imm = op & BIND_IMMEDIATE_MASK
        opcode = op & BIND_OPCODE_MASK
        if opcode == BIND_OPCODE_DONE:
            # dyld stops at DONE; the rest of the fixed-size stream is padding.
            if any(blob[i:]):
                raise ValueError("non-zero bytes after BIND_OPCODE_DONE")
            break
        if opcode == BIND_OPCODE_SET_DYLIB_ORDINAL_IMM:
            ordinal = imm
        elif opcode == BIND_OPCODE_SET_DYLIB_ORDINAL_ULEB:
            ordinal, i = _uleb(blob, i)
        elif opcode == BIND_OPCODE_SET_DYLIB_SPECIAL_IMM:
            ordinal = 0 if imm == 0 else (imm | 0xF0) - 256
        elif opcode == BIND_OPCODE_SET_SYMBOL_TRAILING_FLAGS_IMM:
            flags = imm
            end = blob.find(b"\0", i)
            if end < 0:
                raise ValueError("unterminated symbol name")
            symbol = blob[i:end].decode("ascii")
            i = end + 1
        elif opcode == BIND_OPCODE_SET_TYPE_IMM:
            type_ = imm
        elif opcode == BIND_OPCODE_SET_ADDEND_SLEB:
            addend, i = _sleb(blob, i)
        elif opcode == BIND_OPCODE_SET_SEGMENT_AND_OFFSET_ULEB:
            segment = imm
            offset, i = _uleb(blob, i)
        elif opcode == BIND_OPCODE_ADD_ADDR_ULEB:
            delta, i = _uleb(blob, i)
            offset = (offset + delta) & MASK64
        elif opcode == BIND_OPCODE_DO_BIND:
            emit()
            offset = (offset + POINTER_SIZE) & MASK64
        elif opcode == BIND_OPCODE_DO_BIND_ADD_ADDR_ULEB:
            emit()
            skip, i = _uleb(blob, i)
            offset = (offset + POINTER_SIZE + skip) & MASK64
        elif opcode == BIND_OPCODE_DO_BIND_ADD_ADDR_IMM_SCALED:
            emit()
            offset = (offset + POINTER_SIZE + imm * POINTER_SIZE) & MASK64
        elif opcode == BIND_OPCODE_DO_BIND_ULEB_TIMES_SKIPPING_ULEB:
            count, i = _uleb(blob, i)
            skip, i = _uleb(blob, i)
            for _ in range(count):
                emit()
                offset = (offset + POINTER_SIZE + skip) & MASK64
        elif opcode == BIND_OPCODE_THREADED:
            raise ValueError("threaded binds are not supported")
        else:
            raise ValueError("unknown bind opcode 0x%02x" % op)
    return records


def encode_bind_stream(records):
    out = bytearray()
    for ordinal, symbol, flags, type_, addend, segment, offset in records:
        if ordinal > 0:
            if ordinal < 16:
                out.append(BIND_OPCODE_SET_DYLIB_ORDINAL_IMM | ordinal)
            else:
                out.append(BIND_OPCODE_SET_DYLIB_ORDINAL_ULEB)
                out += _enc_uleb(ordinal)
        else:
            out.append(BIND_OPCODE_SET_DYLIB_SPECIAL_IMM | (ordinal & 0x0F))
        if not (0 <= flags < 16) or not (0 <= type_ < 16) or not (0 <= segment < 16):
            raise ValueError("field does not fit an immediate")
        out.append(BIND_OPCODE_SET_SYMBOL_TRAILING_FLAGS_IMM | flags)
        out += symbol.encode("ascii") + b"\0"
        out.append(BIND_OPCODE_SET_TYPE_IMM | type_)
        out.append(BIND_OPCODE_SET_ADDEND_SLEB)
        out += _enc_sleb(addend)
        out.append(BIND_OPCODE_SET_SEGMENT_AND_OFFSET_ULEB | segment)
        out += _enc_uleb(offset)
        out.append(BIND_OPCODE_DO_BIND)
    out.append(BIND_OPCODE_DONE)
    return bytes(out)


def is_target(record):
    # -2 is BIND_SPECIAL_DYLIB_FLAT_LOOKUP. Every weak flat bind here is a generated optional Vulkan/WSI entrypoint
    # (nvk_*, vk_cmd_enqueue_*, wsi_*). A weak import from a real dylib ordinal is not touched.
    ordinal, _symbol, flags, _type, _addend, _segment, _offset = record
    return ordinal == -2 and (flags & BIND_SYMBOL_FLAGS_WEAK_IMPORT) != 0


def find_dyld_info(data):
    if len(data) < 32:
        raise ValueError("file is too small for a Mach-O header")
    magic, cputype, _cpusubtype, _filetype, ncmds, sizeofcmds, _flags, _reserved = struct.unpack_from("<8I", data, 0)
    if magic != 0xFEEDFACF:
        raise ValueError("not a little-endian 64-bit Mach-O")
    if cputype != 0x01000007:
        raise ValueError("not an x86_64 Mach-O")
    off = 32
    end = off + sizeofcmds
    if end > len(data):
        raise ValueError("load commands exceed file size")
    found = None
    for _ in range(ncmds):
        if off + 8 > end:
            raise ValueError("truncated load command")
        cmd, cmdsize = struct.unpack_from("<2I", data, off)
        if cmdsize < 8 or off + cmdsize > end:
            raise ValueError("bad load command size")
        if cmd in (LC_DYLD_INFO, LC_DYLD_INFO_ONLY):
            if cmdsize < 48:
                raise ValueError("short dyld info command")
            vals = struct.unpack_from("<12I", data, off)
            if found is not None:
                raise ValueError("multiple dyld info load commands")
            found = (off, vals)
        off += cmdsize
    if found is None:
        raise ValueError("no LC_DYLD_INFO[_ONLY] load command")
    return found


def process(data, write=True):
    cmd_off, vals = find_dyld_info(data)
    bind_off, bind_size = vals[4], vals[5]
    if not bind_size:
        return 0, 0, b""
    if bind_off + bind_size > len(data):
        raise ValueError("bind stream exceeds file size")
    blob = bytes(data[bind_off:bind_off + bind_size])
    records = parse_bind_stream(blob)
    kept = [r for r in records if not is_target(r)]
    removed = len(records) - len(kept)
    if not removed:
        return 0, len(kept), b""
    if not write:
        return removed, len(kept), b""
    encoded = encode_bind_stream(kept)
    if len(encoded) > bind_size:
        raise ValueError("rewritten bind stream (%d B) exceeds original %d B" % (len(encoded), bind_size))
    padded = encoded + b"\0" * (bind_size - len(encoded))
    # Prove the rewritten stream decodes to exactly the kept records before touching the file.
    if parse_bind_stream(padded + b"\0") != kept:
        raise AssertionError("rewritten bind stream did not round-trip")
    if any(is_target(r) for r in parse_bind_stream(padded + b"\0")):
        raise AssertionError("target bind survived rewrite")
    data[bind_off:bind_off + bind_size] = padded
    return removed, len(kept), encoded


def selftest():
    records = [
        (0, "_strong", 0, 1, 0, 2, 0x100),
        (-2, "_nvk_Feature", BIND_SYMBOL_FLAGS_WEAK_IMPORT, 1, 0, 2, 0x200),
        (17, "_weak_other", BIND_SYMBOL_FLAGS_WEAK_IMPORT, 1, -5, 3, 0x300),
        (-2, "_nvk_Second", BIND_SYMBOL_FLAGS_WEAK_IMPORT, 1, 0, 2, 0x208),
        (1, "_next", 0, 1, 7, 1, (1 << 32) + 9),
    ]
    blob = encode_bind_stream(records)
    assert parse_bind_stream(blob) == records
    kept = [r for r in records if not is_target(r)]
    assert len(kept) == 3 and kept[0][1] == "_strong" and kept[1][1] == "_weak_other" and kept[2][1] == "_next"
    # A task that repeats a bind and uses ADD_ADDR_ULEB still yields self-contained records.
    complex_blob = (
        bytes([BIND_OPCODE_SET_DYLIB_SPECIAL_IMM | 0x0E, BIND_OPCODE_SET_SYMBOL_TRAILING_FLAGS_IMM | 1]) + b"_nvk_A\0" +
        bytes([BIND_OPCODE_SET_TYPE_IMM | 1, BIND_OPCODE_SET_SEGMENT_AND_OFFSET_ULEB | 2]) + _enc_uleb(0x40) +
        bytes([BIND_OPCODE_DO_BIND, BIND_OPCODE_ADD_ADDR_ULEB]) + _enc_uleb(0x10) + bytes([BIND_OPCODE_DO_BIND]) +
        bytes([BIND_OPCODE_SET_DYLIB_ORDINAL_IMM | 1, BIND_OPCODE_SET_SYMBOL_TRAILING_FLAGS_IMM | 1]) + b"_drm\0" +
        bytes([BIND_OPCODE_SET_ADDEND_SLEB]) + _enc_sleb(-3) +
        bytes([BIND_OPCODE_SET_SEGMENT_AND_OFFSET_ULEB | 1]) + _enc_uleb(0x20) +
        bytes([BIND_OPCODE_DO_BIND_ULEB_TIMES_SKIPPING_ULEB]) + _enc_uleb(2) + _enc_uleb(8) +
        bytes([BIND_OPCODE_DONE])
    )
    parsed = parse_bind_stream(complex_blob)
    assert [r[1] for r in parsed] == ["_nvk_A", "_nvk_A", "_drm", "_drm"]
    assert [r[6] for r in parsed] == [0x40, 0x58, 0x20, 0x30]
    assert [r[4] for r in parsed] == [0, 0, -3, -3]
    assert len([r for r in parsed if not is_target(r)]) == 2
    print("PASS: nvk weak-bind stream parser/encoder selftest")
    return 0


def main(argv):
    if "--selftest" in argv[1:]:
        return selftest()
    args = argv[1:]
    check_only = False
    if args and args[0] == "--check":
        check_only = True
        args = args[1:]
    if len(args) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    path = args[0]
    with open(path, "rb") as f:
        data = bytearray(f.read())
    if b"\xfa\xde\x0c\xc0" in data and not check_only:
        raise SystemExit("STOP: %s carries an LC_CODE_SIGNATURE; drop weak binds before signing" % path)
    removed, kept, _encoded = process(data, write=not check_only)
    if check_only:
        # Count every remaining target bind, whether or not this invocation would remove any.
        _off, vals = find_dyld_info(data)
        bind_off, bind_size = vals[4], vals[5]
        records = parse_bind_stream(bytes(data[bind_off:bind_off + bind_size]))
        left = sum(1 for r in records if is_target(r))
        print("NVK weak flat-namespace binds: %d (other binds: %d)" % (left, len(records) - left))
        return 1 if left else 0
    if removed:
        with open(path, "wb") as f:
            f.write(data)
        print("NVK weak binds: removed %d, kept %d (other binds preserved)" % (removed, kept))
    else:
        print("NVK weak binds: none removed, kept %d" % kept)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
