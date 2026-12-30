"""Noninteractive regression: synthetic edge cases and actual GTI pipeline."""
from pathlib import Path
from array import array
import hashlib, json, os, subprocess, sys, threading, tempfile
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import app
from nonloop_edges import trim
def frames(a,b,c=2):
    return array("h",[a,b])*c

def test_edges():
    q=lambda n: array("h",[32,-32])*n
    loud=lambda n: array("h",[0,33])*n
    rate=1000
    cases=[
      ("exact_1s",q(1000)+loud(3)+q(1000),2,rate,False,500,500),
      ("below_1s",q(999)+loud(3)+q(999),2,rate,False,0,0),
      ("middle_only",loud(2)+q(2000)+loud(2),2,rate,False,0,0),
      ("one_channel_loud",loud(2000),2,rate,False,0,0),
      ("all_quiet",q(2100),2,rate,False,0,0),
      ("loop_untouched",q(2000)+loud(3)+q(2000),2,rate,True,0,0),
      ("one_edge",q(1800)+loud(3)+q(999),2,rate,False,1300,0),
      ("mono_minmax",array("h",[0])*1000+array("h",[-32768,32767])+array("h",[-32])*1000,1,rate,False,500,500),
      ("odd_rate",q(1001)+loud(1)+q(1001),2,1001,False,500,500),
      ("short",loud(1),2,rate,False,0,0),
    ]
    for name,s,c,r,l,a,b in cases:
        out,front,tail=trim(s,c,r,loop_flag=l)
        assert (front,tail)==(a,b),name
        assert out==s[a*c:len(s)-b*c],name
    return [x[0] for x in cases]

class Worker:
    stop_ev = threading.Event()
    _commit_output=staticmethod(app.App._commit_output)

def pcm(path):
    b=subprocess.check_output([app.runtime_tools.bundled_tool("ffmpeg"),"-v","error","-i",str(path),"-map_metadata","-1","-c:a","pcm_s16le","-f","wav","-"],
       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return b[b.index(b"data")+8:]
def run():
    parent=Path(os.environ["GTI_NONLOOP_QA"])
    root=Path(os.environ["GTI_NONLOOP_ROMFS_ROOT"])
    cases=[]
    done=[]
    records=app.gti_catalog.records()
    for region,tid in [("JP","0004000000095000"),("NA","00040000000BA800")]:
        stream=root/tid/'sound'/'stream'
        for r in records:
            path=stream/r["bcstm"]
            if not path.exists(): path=stream/r["bcstm"].replace(".bcstm",".dspadpcm.bcstm")
            info=app.bcstm.parse_bcstm(path.read_bytes())
            if info["loop_flag"] and r["number"] not in (1,14): continue
            s=app.bcstm.decode_to_samples(info)
            samples,front,tail=trim(s,info["channels"],info["sample_rate"],loop_flag=bool(info["loop_flag"]))
            cases.append({"region":region,"id":r["id"],"track":r["number"],"loop":bool(info["loop_flag"]),"original_frames":len(s)//info["channels"],"trim_front":front,"trim_end":tail,"expected_frames":len(samples)//info["channels"]})
            if info["loop_flag"]:
                assert samples==s
            else:
                ch=info["channels"];rt=info["sample_rate"]
                nonquiet=[i//ch for i,v in enumerate(s) if abs(v)>32]
                if nonquiet:
                    leading=nonquiet[0];trailing=len(s)//ch-nonquiet[-1]-1
                    assert front==(leading-(rt+1)//2 if leading>=rt else 0)
                    assert tail==(trailing-(rt+1)//2 if trailing>=rt else 0)
                else: assert not front and not tail
            # All-format end-to-end on JP all six non-loop tracks + 2 loops;
            # NA representative non-loop and loop (each region has identical audio).
            if region=="NA" and r["number"] not in (1,104): continue
            cfg={"mode":"expand","target_minutes":0,"repeats":2,"fade_seconds":5,"seam_ms":0}
            if info["loop_flag"]:
                expanded,stats=app.loop_expand.expand(s,info["channels"],info["sample_rate"],info["loop_start"],repeats=2,fade_seconds=5,seam_ms=0,mode="expand")
                expected=expanded.tobytes()
            else: expected=samples.tobytes()
            for fmt,(ext,_) in app.ffmpeg_tools.FORMATS.items():
                dest=parent/'test_outputs'/region/str(r["number"])/fmt.replace(" ","_")
                dest.mkdir(parents=True,exist_ok=True)
                meta={"album":app.ALBUM_JA,"composer":app.COMPOSERS_JA}
                args=(Worker(),str(path),str(stream),path.name,path.name,app.gti_catalog.rules_for("ja"),ext,app.ffmpeg_tools.build_encode_args(fmt),app.runtime_tools.bundled_tool("ffmpeg"),app.GAME_ARTIST,"Soundtrack",None,str(dest),111,0,lambda _:None,cfg,meta,str(dest))
                assert app.App.process_one(*args)=="ok"
                p=next(dest.glob("*"+ext)); probe=app.runtime_tools.probe_audio(p)
                assert int(probe["channels"])==info["channels"]
                assert int(probe["sample_rate"])==info["sample_rate"]
                actual=pcm(p)
                if fmt!="MP3": assert actual==expected,(region,r["number"],fmt,len(actual),len(expected))
                else: assert abs(len(actual)-len(expected)) <= 2304*info["channels"]*2
                tags={"title":r["titles"]["ja"],"artist":app.GAME_ARTIST,"albumartist":app.GAME_ARTIST,"album":app.ALBUM_JA,"composer":app.COMPOSERS_JA,"genre":"Soundtrack","track":str(r["number"])}
                assert not app.verify_output(p,tags,None)
                oldhash=hashlib.sha256(p.read_bytes()).hexdigest()
                assert app.App.process_one(*args)=="skipped"
                assert hashlib.sha256(p.read_bytes()).hexdigest()==oldhash
                done.append({"region":region,"track":r["number"],"format":fmt,"source_ch":info["channels"],"source_rate":info["sample_rate"],"decoded_pcm_bytes":len(actual),"expected_pcm_bytes":len(expected),"lossless_pcm_exact":actual==expected,"tags":True,"no_overwrite":True})
    print(json.dumps({"ok":True,"synthetic":test_edges(),"source_cases":cases,"actual_format_tests":done},ensure_ascii=True,indent=2))
if __name__=="__main__":run()
