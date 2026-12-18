#
# SPDX-FileCopyrightText: The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

import re
from hashlib import sha1
from pathlib import Path

from extract_utils.fixups_blob import (
    BlobFixupCtx,
    File,
)
from extract_utils.tools import (
    llvm_objdump_path,
)
from extract_utils.utils import (
    run_cmd,
)


def blob_fixup(
    ctx: BlobFixupCtx,
    file: File,
    file_path: str,
    *args,
    **kwargs,
):
    path = Path(file_path)
    data = bytearray(path.read_bytes())
    digest = sha1(data).hexdigest()
    if digest == file.fixup_hash:
        return
    graphic_hash = 'f92defe3fb31913db38b472a3f5083e298ad5c8a'
    if digest not in (file.hash, graphic_hash):
        raise ValueError(f'Unexpected Codec2 build: {digest}')

    graphic = {
        # qc2::QC2Buffer::Graphic::GetAlignedHeight(unsigned int, unsigned int)
        '_ZN3qc29QC2Buffer7Graphic16GetAlignedHeightEjj': (
            # addw r1, r0, #0x1ff
            # movw r2, #0x1ff
            '00 F2 FF 11 40 F2 FF 12',
            # addw r1, r0, #0x1f
            # movw r2, #0x1f
            '00 F2 1F 01 40 F2 1F 02',
        ),
        # qc2::QC2Buffer::Graphic::GetAlignedWidth(unsigned int, unsigned int)
        '_ZN3qc29QC2Buffer7Graphic15GetAlignedWidthEjj': (
            # addw r1, r0, #0x1ff
            # movw r2, #0x1ff
            '00 F2 FF 11 40 F2 FF 12',
            # addw r1, r0, #0x7f
            # movw r2, #0x7f
            '00 F2 7F 01 40 F2 7F 02',
        ),
    }
    c2d = {
        # Keep the C2D allocation sizes and stride consistent with 128x32.
        '_ZN3qc212QC2C2DEngine8calcSizeEjjjb': (
            '02 F2 FF 10 40 F2 FF 11 FF 22 88 43 59 1C 02 EB 51 01 '
            '03 F2 FF 12 21 F0 FF 01 6F F3 08 02',
            '02 F2 7F 00 40 F2 7F 01 0F 22 88 43 59 1C 02 EB 51 01 '
            '03 F2 1F 02 21 F0 0F 01 6F F3 04 02',
        ),
        '_ZN3qc212QC2C2DEngine9calcYSizeEjjj': (
            '02 F2 FF 10 40 F2 FF 11 88 43 03 F2 FF 11 00 2A 08 BF 10 46 6F F3 08 01',
            '02 F2 7F 00 40 F2 7F 01 88 43 03 F2 1F 01 00 2A 08 BF 10 46 6F F3 04 01',
        ),
        '_ZN3qc212QC2C2DEngine10calcStrideEjjb': (
            '02 F2 FF 10 40 F2 FF 11',
            '02 F2 7F 00 40 F2 7F 01',
        ),
    }

    objdump = llvm_objdump_path if Path(llvm_objdump_path).is_file() else 'llvm-objdump'
    segments = [
        (int(vaddr, 16), int(off, 16), int(filesz, 16))
        for off, vaddr, filesz in re.findall(
            r'LOAD off\s+(0x[0-9a-f]+) vaddr (0x[0-9a-f]+).*\n'
            r'\s+filesz (0x[0-9a-f]+)',
            run_cmd([objdump, '-p', file_path]),
        )
    ]

    symbols = {
        name: (int(addr, 16) & ~1, int(size, 16))
        for addr, size, name in re.findall(
            r'^([0-9a-f]+) .*\s([0-9a-f]+)\s+(\S+)$',
            run_cmd([objdump, '-T', file_path]),
            re.MULTILINE,
        )
        if name in graphic or name in c2d
    }

    def apply_stage(patches, expected_hash):
        for symbol, (search, replace) in patches.items():
            addr, size = symbols[symbol]
            offset = next(
                addr - vaddr + off
                for vaddr, off, filesz in segments
                if vaddr <= addr and addr + size <= vaddr + filesz
            )
            original = bytes.fromhex(search)
            body = data[offset:offset + size]
            if body.count(original) != 1:
                raise ValueError(f'Expected one alignment sequence in {symbol}')
            data[offset:offset + size] = body.replace(original, bytes.fromhex(replace))

        if sha1(data).hexdigest() != expected_hash:
            raise ValueError(f'Codec2 stage did not produce {expected_hash}')

    if digest == file.hash:
        apply_stage(graphic, graphic_hash)
    apply_stage(c2d, file.fixup_hash)
    path.write_bytes(data)
