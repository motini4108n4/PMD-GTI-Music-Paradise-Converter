import sys
from pathlib import Path as _Path
sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'src'))
from pathlib import Path
import json
import os
import tempfile
import wave
import app

stream = Path(os.environ["PMD_GTI_TEST_JP"])
work = Path(os.environ["PMD_GTI_TEST_WORK"])
records = app.gti_catalog.records()
with tempfile.TemporaryDirectory(prefix="gti-target-", dir=work) as td:
    temp = Path(td)
    os.environ["PMD_GTI_SETTINGS_DIR"] = str(temp / "settings")
    root = app.tk.Tk()
    root.withdraw()
    ui = app.App(root)
    try:
        ui.mode_var.set("イントロ＋ループ")
        ui.loop_control_var.set("target")
        ui.loop_minutes_var.set("1")
        ui._update_loop_state()
        assert str(ui.loop_minutes_box.cget("state")) == "normal"
        selected = {}
        for record in records:
            p = stream / record["bcstm"]
            info = app.bcstm.parse_bcstm(p.read_bytes())
            selected.setdefault(bool(info["loop_flag"]), (p, info))
            if len(selected) == 2:
                break
        assert len(selected) == 2
        checks = []
        for looping, (path, info) in selected.items():
            out = temp / str(looping)
            out.mkdir()
            cfg = {"mode": "expand", "target_minutes": 1, "repeats": 2,
                   "fade_seconds": 0, "seam_ms": 0}
            metadata = {"album": app.ALBUM_JA, "composer": app.COMPOSERS_JA}
            args = (str(path), str(stream), path.name, path.name,
                    app.gti_catalog.rules_for("ja"), ".wav", None,
                    app.runtime_tools.bundled_tool("ffmpeg"), app.GAME_ARTIST,
                    "Soundtrack", None, str(out), 111, 0, lambda _: None,
                    cfg, metadata, str(temp))
            assert ui.process_one(*args) == "ok"
            result = next(out.glob("*.wav"))
            with wave.open(str(result), "rb") as f:
                frames = f.getnframes()
            if looping:
                expected = app.target_loop_passes(info["num_samples"], info["loop_start"],
                    info["sample_rate"], "expand", 0, 1)[1]
            else:
                source_samples = app.bcstm.decode_to_samples(info)
                trimmed, _, _ = app.nonloop_edges.trim(source_samples, info["channels"], info["sample_rate"])
                expected = len(trimmed) // info["channels"]
            assert frames == expected, (frames, expected)
            before = result.read_bytes()
            assert ui.process_one(*args) == "skipped"
            assert result.read_bytes() == before
            checks.append({"loop_flag": looping, "frame_count_matches": True,
                           "existing_output_preserved": True})
    finally:
        root.destroy()
print(json.dumps({"ok": True, "target_ui": True, "checks": checks}, indent=2))
