"""Tiny synthetic geometry checks; no game material or heavy benchmark."""
import random,threading,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "src"))
from array import array
import bcstm_new as orig
import native_gti as nat
r=random.Random(443)
assert nat.NATIVE_AVAILABLE
for ch in (1,2,3,8):
 for blocks,block_samples,last in [(1,14,1),(2,28,13),(3,14,14),(4,56,27),(5,28,8)]:
  bs=nat.required_dsp_bytes(block_samples)+8
  ls=nat.required_dsp_bytes(last)+5
  data=bytes(r.randrange(256) for _ in range(17+((blocks-1)*bs+ls)*ch))
  info=dict(codec=2,channels=ch,data=data,num_samples=(blocks-1)*block_samples+last,
    interleave=bs,block_samples=block_samples,block_count=blocks,last_samples=last,
    interleave_last_block_size=ls,start_offset=17,
    coefs=[tuple(r.randint(-32768,32767) for _ in range(16)) for _ in range(ch)])
  assert nat.decode_to_samples(info)==orig.decode_to_samples(info),(ch,blocks,block_samples,last)
  stop=threading.Event();stop.set()
  try: nat.decode_to_samples(info,stop)
  except InterruptedError: pass
  else: raise AssertionError("not cancelled")
# PCM8 signed values and PCM16 fallback are unchanged
for codec,data,expected in [(0,bytes([0,127,128,255]),[0,32512,-32768,-256]),(1,bytes([0,128,255,127,0,0,255,255]),[-32768,32767,0,-1])]:
 info=dict(codec=codec,channels=1,data=data,num_samples=4,interleave=len(data),block_samples=4,block_count=1,last_samples=4,interleave_last_block_size=len(data),start_offset=0)
 assert nat.decode_to_samples(info).tolist()==expected
print("20 DSP partial/padded/multichannel vectors + cancellation, PCM8/PCM16 fallback: PASS")
