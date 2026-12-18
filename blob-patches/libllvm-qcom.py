#
# SPDX-FileCopyrightText: The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

"""Allow four Qualcomm subgroup extensions in OpenCL C 1.2 on SM8150.

The XQ-DC54 compiler (E031.38.01.08) checks the program's OpenCL C
language version separately from the target's extension support. Even
when the driver reports OpenCL 2.0, a program can compile in 1.2 mode.
The original comparison requires OpenCLVersion >= 200 (2.0), so a 1.2
program can fail with "unsupported OpenCL extension" before the compiler
checks the target capability.

Change the comparison immediate from 200 (0xc8) to 120 (0x78). For
example, the patched handling of a request to enable
cl_qcom_subgroup_shuffle is equivalent to this pseudocode:

    if (OpenCLVersion >= 120 &&
        TargetSupportsSubgroupShuffle) {
        enableExtension();
    } else {
        reportUnsupportedExtension();
    }

A 1.2 program now passes the version check, but the target must still
support shuffle. The patch leaves the capability bits and branches
intact. Apply the same threshold to predefined macros, the disable-all
pragma and individual pragmas so all three paths agree on eligibility.
"""

from hashlib import sha1
from pathlib import Path

from extract_utils.fixups_blob import BlobFixupCtx, File


# XQ-DC54 E031.38.01.08. Each group lists file offsets for shuffle,
# uniform_load, constant_load and reqd_sub_group_size (target bits 32..35).
PATCHES = {
    '01afd4f1a88d6fcd4e2123aa2e13add8ad4339fc': (
        # Thumb, InitializePredefinedMacros (cmp r0)
        ('c8 28', '78 28', (0xe9c65e, 0xe9c70e, 0xe9c7be, 0xe9c8be)),
        # HandlePragma (cmp r7), disable all then individual extensions
        ('c8 2f', '78 2f', (0xfa228c, 0xfa22a2, 0xfa22b8, 0xfa22ce)),
        ('c8 2f', '78 2f', (0xfa2b7c, 0xfa2bc4, 0xfa2c0e, 0xfa2c58)),
    ),
    'f6af31fb74163e3341918c861bece94b8feecc08': (
        # AArch64, InitializePredefinedMacros (cmp w8)
        ('1f 21 03 71', '1f e1 01 71', (0x12ef254, 0x12ef374, 0x12ef498, 0x12ef5bc)),
        # HandlePragma (cmp w10), disable all then individual extensions
        ('5f 21 03 71', '5f e1 01 71', (0x142e3d8, 0x142e404, 0x142e430, 0x142e45c)),
        ('5f 21 03 71', '5f e1 01 71', (0x142faa8, 0x142fba0, 0x142fc98, 0x142fd90)),
    ),
}


def blob_fixup(ctx: BlobFixupCtx, file: File, file_path: str, *args, **kwargs):
    path = Path(file_path)
    data = bytearray(path.read_bytes())
    digest = sha1(data).hexdigest()
    if digest == file.fixup_hash:
        return
    if digest != file.hash or digest not in PATCHES:
        raise ValueError(f'Unexpected compiler build: {digest}')

    for before, after, offsets in PATCHES[digest]:
        original = bytes.fromhex(before)
        for offset in offsets:
            region = slice(offset, offset + len(original))
            if data[region] != original:
                raise ValueError(f'Unexpected comparison at {offset:#x}')
            data[region] = bytes.fromhex(after)

    if sha1(data).hexdigest() != file.fixup_hash:
        raise ValueError('Unexpected patched compiler hash')
    path.write_bytes(data)
