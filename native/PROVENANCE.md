# Shared native DSP core

ABI 1. Uses the existing validated vgmstream r2168-derived DSP recurrence. GPL-3.0-or-later and original vgmstream notice retained. The approved common DLL was produced with MSYS2 UCRT64 gcc 16.2.0 (Rev4), flags -std=c11 -O3 -fno-fast-math -Wall -Wextra -Werror -shared, and has SHA-256 9281b3562b6edf2448fe8296da28def9b47a5acce3492d29df0686912c6cd900. PE import table: KERNEL32.dll and Windows UCRT API sets (private, runtime, stdio); no additional private runtime DLL.

The exact C and header correspond to this approved DLL. Build recipe provided. Use the verified hash for release build; local compiler rebuilds should be independently validated and may differ in bytes.
