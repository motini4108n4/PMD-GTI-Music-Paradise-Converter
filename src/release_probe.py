"""Opt-in local GUI regression check. No input paths are stored in reports."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import time

import app
from PIL import Image


def pcm_hash(path):
    exe = app.runtime_tools.bundled_tool("ffmpeg")
    p = subprocess.Popen([exe, "-v", "error", "-i", str(path), "-map_metadata", "-1",
                          "-c:a", "pcm_s16le", "-f", "wav", "pipe:1"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    h = hashlib.sha256()
    for chunk in iter(lambda: p.stdout.read(1024 * 1024), b""):
        h.update(chunk)
    p.stdout.close()
    error = p.stderr.read()
    p.stderr.close()
    if p.wait() != 0:
        raise RuntimeError("PCM verification failed")
    return h.hexdigest()


def run():
    if os.environ.get("PMD_GTI_FULL_ALAC_TEST") == "1":
        return run_full_alac()
    jp = Path(os.environ["PMD_GTI_TEST_JP"])
    na = Path(os.environ["PMD_GTI_TEST_NA"])
    work = Path(os.environ["PMD_GTI_TEST_WORK"])
    results = []
    with tempfile.TemporaryDirectory(prefix="gti-release-test-", dir=work) as td:
        temp = Path(td)
        os.environ["PMD_GTI_SETTINGS_DIR"] = str(temp / "settings")
        cover = temp / "test-cover.png"
        Image.new("RGB", (64, 64), (30, 100, 150)).save(cover)
        root = app.tk.Tk()
        root.withdraw()
        ui = app.App(root)
        def no_dialog(kind, title, message):
            raise AssertionError("Unexpected GUI dialog: " + str(title))
        ui._show_message = no_dialog
        try:
            ui.artwork_mode_var.set("custom")
            ui.external_artwork_path = str(cover)
            ui.artwork_map["test-cover"] = str(cover)
            ui.artwork_var.set("test-cover")
            ui.mode_var.set("元の音声")
            for region, stream, formats in (("JP", jp, tuple(app.ffmpeg_tools.FORMATS)),
                                            ("NA", na, ("WAV",))):
                ui.folder_var.set(str(stream))
                assert len(ui.track_rows) == 110
                ui.unused_var.set(True)
                ui.refresh_tracks()
                assert len(ui.track_rows) == 111
                ui.unused_var.set(False)
                ui.refresh_tracks()
                for fmt in formats:
                    hashes = []
                    for workers in (1, 3):
                        for path, value in ui.track_rows:
                            value.set(app.gti_catalog.canonical_id(path) in ("BGM_SYS_MENU", "BGM_EVE_METAMORPHOSIS", "BGM_EVE_TITLECATCH"))
                        ui.format_key_var.set(fmt)
                        ui.workers_var.set(str(workers))
                        dest = temp / (region + "-" + fmt.replace(" ", "_") + "-" + str(workers))
                        ui.output_parent_var.set(str(dest))
                        ui.start()
                        deadline = time.monotonic() + 180
                        while ui.worker and ui.worker.is_alive():
                            root.update()
                            if time.monotonic() > deadline:
                                ui.stop()
                                raise TimeoutError("GUI conversion timeout")
                            time.sleep(.02)
                        for _ in range(4):
                            root.update()
                            time.sleep(.03)
                        ext = app.ffmpeg_tools.FORMATS[fmt][0]
                        files = sorted((dest / "output").glob("*" + ext))
                        assert len(files) == 3, (fmt, len(files))
                        for file in files:
                            number = int(file.stem[1:4])
                            record = next(r for r in app.gti_catalog.records() if r["number"] == number)
                            tags = {"title": record["titles"]["ja"], "artist": app.GAME_ARTIST,
                                    "albumartist": app.GAME_ARTIST, "album": app.ALBUM_JA,
                                    "composer": app.COMPOSERS_JA, "genre": "Soundtrack",
                                    "track": str(number)}
                            assert not app.verify_output(file, tags, True)
                        hashes.append([pcm_hash(file) for file in files])
                    assert hashes[0] == hashes[1], "Parallel PCM mismatch"
                    results.append({"region": region, "format": fmt, "workers": [1, 3],
                                    "tracks": 3, "tags_and_cover": True, "pcm_equal": True})
            # Exercise loop expansion on a short synthetic signal through the same loop code.
            from array import array
            samples = array("h", range(1000))
            expanded, stats = app.loop_expand.expand(samples, 1, 1000, 250,
                repeats=3, fade_seconds=0, seam_ms=0, mode="expand")
            assert len(expanded) == 250 + 3 * 750
        finally:
            root.destroy()
    return {"ok": True, "gui_conversions": results, "loop_frame_check": True, "native_available": app.native_gti.NATIVE_AVAILABLE}


def run_full_alac():
    """Full local packaged GUI regression, no game or audio included in reports."""
    work = Path(os.environ["PMD_GTI_TEST_WORK"])
    regions = [(name, Path(os.environ["PMD_GTI_TEST_" + name])) for name in ("JP", "NA")]
    result = []
    with tempfile.TemporaryDirectory(prefix="gti-full-", dir=work) as td:
        temp=Path(td)
        os.environ["PMD_GTI_SETTINGS_DIR"]=str(temp/"settings")
        root=app.tk.Tk();root.withdraw()
        ui=app.App(root)
        def no_dialog(kind,title,message):
            raise AssertionError("Unexpected GUI dialog: "+str(title))
        ui._show_message=no_dialog
        try:
            assert app.native_gti.NATIVE_AVAILABLE, app.native_gti.NATIVE_LOAD_ERROR
            assert ui.workers_var.get()=="4"
            ui.mode_var.set(next(label for label,k in app.UI_OUTPUT_MODES if k=="expand"))
            ui.loop_control_var.set("manual")
            ui.repeats_var.set(2)
            ui.fade_var.set(5)
            ui.seam_var.set(0)
            ui.workers_var.set("4")
            ui.format_key_var.set("Apple Lossless (ALAC)")
            for region,stream in regions:
                ui.folder_var.set(str(stream))
                ui.unused_var.set(True)
                ui.refresh_tracks()
                assert len(ui.track_rows)==111
                for path,value in ui.track_rows:value.set(True)
                dest=temp/region
                ui.output_parent_var.set(str(dest))
                t0=time.monotonic()
                ui.start()
                deadline=t0+240
                while ui.worker and ui.worker.is_alive():
                    root.update()
                    if time.monotonic()>deadline:
                        ui.stop();raise TimeoutError("full GUI ALAC timeout")
                    time.sleep(.02)
                for _ in range(4):root.update();time.sleep(.03)
                elapsed=time.monotonic()-t0
                files=sorted((dest/"output").glob("*.m4a"))
                assert len(files)==111,(region,len(files))
                rows=[]
                for file in files:
                    number=int(file.name[1:4])
                    record=next(r for r in app.gti_catalog.records() if r["number"]==number)
                    tags={"title":record["titles"]["ja"],"artist":app.GAME_ARTIST,
                          "albumartist":app.GAME_ARTIST,"album":app.ALBUM_JA,
                          "composer":app.COMPOSERS_JA,"genre":"Soundtrack","track":str(number)}
                    assert not app.verify_output(file,tags,None)
                    rows.append({"number":number,"name":file.name,"sha256":hashlib.sha256(file.read_bytes()).hexdigest()})
                assert [x["number"] for x in rows]==list(range(1,112))
                result.append({"region":region,"tracks":len(rows),"wall_seconds":elapsed,"rows":rows})
        finally:
            root.destroy()
    return {"ok":True,"native_available":True,"regions":result,"workers":4}
