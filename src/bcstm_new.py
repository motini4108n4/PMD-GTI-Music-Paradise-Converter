"""Bounded little-endian CSTM reader for PCM8, PCM16 and Nintendo DSP ADPCM.

The INFO fields and DSP recurrence follow 3dbrew and vgmstream. Unsupported
codecs and malformed layouts are rejected instead of producing padded audio.
"""
from array import array
import struct
import sys


class BCSTMError(ValueError):
    pass


def parse_bcstm(data):
    def read(fmt, offset):
        try:
            return struct.unpack_from("<" + fmt, data, offset)[0]
        except (struct.error, TypeError) as exc:
            raise BCSTMError("Truncated BCSTM header") from exc

    if len(data) < 0x20 or data[:4] != b"CSTM":
        raise BCSTMError("Missing CSTM header")
    if read("H", 4) != 0xFEFF:
        raise BCSTMError("Only little-endian BCSTM is supported")
    count = read("H", 0x10)
    if not 1 <= count <= 32 or 0x14 + count * 12 > len(data):
        raise BCSTMError("Invalid section table")
    sections = {}
    for i in range(count):
        p = 0x14 + i * 12
        kind, offset, size = read("H", p), read("I", p + 4), read("I", p + 8)
        if kind in (0x4000, 0x4001, 0x4002):
            if kind in sections or offset < 0x14 + count * 12 or size < 8 or offset + size > len(data):
                raise BCSTMError("Invalid or duplicate section")
            sections[kind] = (offset, size)
    if 0x4000 not in sections or 0x4002 not in sections:
        raise BCSTMError("Missing INFO or DATA section")
    info, info_size = sections[0x4000]
    dat, dat_size = sections[0x4002]
    if data[info:info + 4] != b"INFO" or info_size < 0x58 or data[dat:dat + 4] != b"DATA" or dat_size < 0x20:
        raise BCSTMError("Invalid INFO or DATA section")
    codec, loop_flag, channels = data[info + 0x20:info + 0x23]
    if not 1 <= channels <= 8:
        raise BCSTMError("Unsupported channel count")
    rate, loop_start, frames = (read("I", info + x) for x in (0x24, 0x28, 0x2C))
    blocks, block_size, block_samples = (read("I", info + x) for x in (0x30, 0x34, 0x38))
    last_size, last_samples, last_padded = (read("I", info + x) for x in (0x3C, 0x40, 0x44))
    if not 1000 <= rate <= 384000 or not frames or not blocks or not block_size or not block_samples:
        raise BCSTMError("Invalid stream geometry")
    if (blocks - 1) * block_samples + last_samples != frames or not last_samples:
        raise BCSTMError("Inconsistent sample counts")
    if loop_flag and loop_start >= frames:
        raise BCSTMError("Invalid loop start")
    if codec not in (0, 1, 2):
        raise BCSTMError(f"Unsupported codec {codec:#x}")
    if codec == 2 and (0x4001 not in sections or
            data[sections[0x4001][0]:sections[0x4001][0] + 4] != b"SEEK"):
        raise BCSTMError("Unsupported DSP layout without SEEK")
    start = dat + 0x20
    if not last_padded or last_size > last_padded:
        raise BCSTMError("Invalid final block size")
    end = start + ((blocks - 1) * block_size + last_padded) * channels
    if end > dat + dat_size:
        raise BCSTMError("Truncated DATA blocks")

    def required(n):
        if codec == 0:
            return n
        if codec == 1:
            return n * 2
        q, r = divmod(n, 14)
        return q * 8 + (1 + (r + 1) // 2 if r else 0)

    if required(block_samples) > block_size or required(last_samples) > last_size:
        raise BCSTMError("Insufficient bytes for declared sample counts")
    if codec == 2 and blocks > 1 and block_samples % 14:
        raise BCSTMError("DSP block boundary is not frame-aligned")
    coefs = []
    if codec == 2:
        table = info + 8 + read("I", info + 0x1C)
        if not info <= table <= info + info_size - 4 or read("I", table) < channels:
            raise BCSTMError("Invalid channel table")
        for ch in range(channels):
            ref = table + 4 + ch * 8
            if ref + 8 > info + info_size:
                raise BCSTMError("Invalid channel reference")
            ci = table + read("I", ref + 4)
            if not info <= ci <= info + info_size - 8:
                raise BCSTMError("Invalid channel info")
            cp = ci + read("I", ci + 4)
            if not info <= cp <= info + info_size - 32:
                raise BCSTMError("Invalid DSP coefficients")
            coefs.append(struct.unpack_from("<16h", data, cp))
    track_ref = info + 8 + read("I", info + 0x14)
    track_count = read("I", track_ref) if info <= track_ref <= info + info_size - 4 else None
    return dict(codec=codec, loop_flag=loop_flag, channels=channels, sample_rate=rate,
                loop_start=loop_start, num_samples=frames, interleave=block_size,
                interleave_last_block_size=last_padded, block_count=blocks,
                block_samples=block_samples, last_samples=last_samples,
                track_count=track_count, start_offset=start, coefs=coefs, data=data)


def decode_to_samples(info, should_stop=None):
    data, channels, codec = info["data"], info["channels"], info["codec"]
    if info["num_samples"] * channels * 2 > 512 * 1024 * 1024:
        raise BCSTMError("Decoded PCM exceeds 512 MiB per track")
    output = array("h", [0]) * (info["num_samples"] * channels)
    block_size, block_samples = info["interleave"], info["block_samples"]
    hist = [[0, 0] for _ in range(channels)]
    for block in range(info["block_count"]):
        if should_stop is not None and should_stop.is_set():
            raise InterruptedError("stopped by user")
        last = block == info["block_count"] - 1
        count = info["last_samples"] if last else block_samples
        stride = info["interleave_last_block_size"] if last else block_size
        base = info["start_offset"] + block * block_size * channels
        for ch in range(channels):
            p = base + ch * stride
            out = block * block_samples * channels + ch
            if codec == 0:
                for i in range(count):
                    v = data[p + i]
                    output[out + i * channels] = (v if v < 128 else v - 256) << 8
            elif codec == 1:
                for i in range(count):
                    output[out + i * channels] = struct.unpack_from("<h", data, p + i * 2)[0]
            else:
                h1, h2 = hist[ch]
                coefs = info["coefs"][ch]
                for i in range(count):
                    if i % 14 == 0:
                        header = data[p]
                        scale = 1 << (header & 15)
                        ci = min(header >> 4, 7) * 2
                        c1, c2 = coefs[ci:ci + 2]
                    j = i % 14
                    v = data[p + 1 + j // 2]
                    nibble = (v >> 4) if j % 2 == 0 else (v & 15)
                    if nibble >= 8:
                        nibble -= 16
                    sample = ((nibble * scale << 11) + 1024 + c1 * h1 + c2 * h2) >> 11
                    sample = max(-32768, min(32767, sample))
                    output[out + i * channels] = sample
                    h2, h1 = h1, sample
                    if j == 13:
                        p += 8
                hist[ch] = [h1, h2]
    return output


def samples_to_wav(samples, sample_rate, channels):
    pcm = array("h", samples)
    if sys.byteorder != "little":
        pcm.byteswap()
    raw = pcm.tobytes()
    if len(raw) > 0xFFFFFFFF - 36:
        raise BCSTMError("WAV exceeds RIFF size limit")
    return (b"RIFF" + struct.pack("<I", 36 + len(raw)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, channels, sample_rate,
                        sample_rate * channels * 2, channels * 2, 16) +
            b"data" + struct.pack("<I", len(raw)) + raw)
