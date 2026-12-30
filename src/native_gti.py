# SPDX-License-Identifier: GPL-3.0-or-later
"""GTI native DSP wrapper: retain existing strict parse_bcstm and fallback."""
from array import array
import ctypes as C
from pathlib import Path
import sys
import bcstm_new as baseline
_baseline_decode = baseline.decode_to_samples

# The DLL is not loaded from PATH, cwd, or arbitrary user settings.
def _load():
    here = Path(__file__).resolve().parent
    bundled = Path(getattr(sys, "_MEIPASS", here))
    lib = C.CDLL(str(bundled / "pmd_audio_core.dll"))
    lib.pmd_audio_core_abi.argtypes = []
    lib.pmd_audio_core_abi.restype = C.c_uint32
    if lib.pmd_audio_core_abi() != 1:
        raise RuntimeError("Unsupported audio core ABI")
    fn = lib.pmd_dsp_decode_chunk
    fn.argtypes = [C.c_void_p,C.c_size_t,C.c_size_t,C.POINTER(C.c_int16),
                   C.c_size_t,C.POINTER(C.c_int32),C.POINTER(C.c_int32),
                   C.c_void_p,C.c_size_t,C.c_size_t]
    fn.restype = C.c_int
    return lib, fn
try:
    _dll, _kernel = _load()
    NATIVE_LOAD_ERROR = None
except (OSError,AttributeError,RuntimeError) as exc:
    _dll = _kernel = None
    NATIVE_LOAD_ERROR = str(exc)
NATIVE_AVAILABLE = _kernel is not None

def required_dsp_bytes(samples):
    full,tail = divmod(samples,14)
    return full*8 + (1+(tail+1)//2 if tail else 0)

def decode_to_samples(info, should_stop=None):
    # The validated baseline parser remains the only source of stream geometry.
    # PCM8 signedness and PCM16 little-endian semantics remain its responsibility.
    if info["codec"] != 2 or not NATIVE_AVAILABLE:
        return _baseline_decode(info, should_stop)
    data, channels = info["data"], int(info["channels"])
    frames = int(info["num_samples"])
    if frames*channels*2 > 512*1024*1024:
        raise baseline.BCSTMError("Decoded PCM exceeds 512 MiB per track")
    block_size, block_samples = int(info["interleave"]),int(info["block_samples"])
    blocks,last_samples,last_stride = int(info["block_count"]),int(info["last_samples"]),int(info["interleave_last_block_size"])
    start = int(info["start_offset"])
    if not (1<=channels<=8 and frames>0 and blocks>0 and block_size>0
            and block_samples>0 and last_samples>0 and last_stride>0
            and 0<=start<=len(data)
            and (blocks-1)*block_samples+last_samples==frames
            and (blocks==1 or block_samples%14==0)
            and required_dsp_bytes(block_samples)<=block_size
            and required_dsp_bytes(last_samples)<=last_stride
            and start+((blocks-1)*block_size+last_stride)*channels<=len(data)
            and len(info["coefs"])==channels):
        raise baseline.BCSTMError("Invalid native DSP geometry")
    # Direct bytes pointer is kept alive by data and raw. Output pinned by ctypes
    # array view until native calls finish; each chunk stays in its channel stride.
    output = array("h",[0])*(frames*channels)
    raw = C.c_char_p(data)
    rawptr = C.cast(raw,C.c_void_p).value
    outview = (C.c_int16*len(output)).from_buffer(output)
    outptr = C.addressof(outview)
    if any(len(c)!=16 for c in info["coefs"]):
        raise baseline.BCSTMError("Invalid native DSP coefficients")
    coefs=[(C.c_int16*16)(*c) for c in info["coefs"]]
    hist=[(C.c_int32(0),C.c_int32(0)) for _ in range(channels)]
    # Exactly the original block traversal. Full blocks use declared sample
    # count (not inferred byte capacity); final stride is padded layout size.
    for block in range(blocks):
        if should_stop is not None and should_stop.is_set():
            raise InterruptedError("stopped by user")
        last=block==blocks-1
        count=last_samples if last else block_samples
        stride=last_stride if last else block_size
        base=start+block*block_size*channels
        need=required_dsp_bytes(count)
        for ch in range(channels):
            pos=base+ch*stride
            if need>stride or pos+need>len(data):
                raise baseline.BCSTMError("Native DSP source out of range")
            off=block*block_samples*channels+ch
            h1,h2=hist[ch]
            # Exact required bytes includes incomplete final 14-sample frame.
            rc=_kernel(rawptr+pos,need,count,coefs[ch],16,C.byref(h1),C.byref(h2),
                       outptr+2*off,len(output)-off,channels)
            if rc:
                raise baseline.BCSTMError("Native DSP status %d"%rc)
    return output
