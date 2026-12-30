"""GUI entry point. --self-test runs a hidden, isolated startup check."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import traceback

import app


def self_test(report):
    result = {"ok": False}
    try:
        with tempfile.TemporaryDirectory(prefix="gti_gui_test_") as td:
            os.environ["PMD_GTI_SETTINGS_DIR"] = td
            root = app.tk.Tk()
            root.withdraw()
            ui = app.App(root)
            assert root.title() == "PMD GTI-Music Paradise Converter V1.2.1"
            if getattr(__import__("sys"), "frozen", False):
                assert app.native_gti.NATIVE_AVAILABLE, app.native_gti.NATIVE_LOAD_ERROR
            assert not hasattr(ui, "game_box")
            assert ui._metadata_values()["composer"] == app.COMPOSERS_JA
            assert ui.composer_choice_var.get() == app.COMPOSERS_JA
            assert ui._title_language_code() == "ja"
            assert not ui.unused_var.get()
            assert len(app.gti_catalog.rules_for("ja", ui.unused_var.get())) == 110
            ui.unused_var.set(True)
            assert len(app.gti_catalog.rules_for("ja", ui.unused_var.get())) == 111
            ui.unused_var.set(False)
            for lang in app.gti_catalog.LANGUAGES:
                ui.language_var.set(app.naming.language_label(lang))
                assert ui._title_language_code() == lang
                assert len(app.gti_catalog.rules_for(lang)) == 110
            ui.language_var.set(app.naming.language_label("en"))
            for kind, presets in (("artist", app.ARTIST_PRESETS), ("album", app.ALBUM_PRESETS)):
                for key, value in presets.items():
                    assert ui._metadata_choice_id(value, kind) == key
            for label, code in app.GUI_LANGUAGE_CODES.items():
                ui.gui_language_var.set(label)
                ui._switch_gui_language()
                root.update_idletasks()
                assert ui.gui_language_code == code
                assert ui._title_language_code() == "en"
            ui._save_user_settings()
            saved = app.load_user_settings()
            assert saved["gui_language"] == "zh-TW"
            assert saved["track_language"] == "en"
            root.destroy()
            root = app.tk.Tk()
            root.withdraw()
            restored = app.App(root)
            assert restored.gui_language_code == "zh-TW"
            assert restored._title_language_code() == "en"
            root.destroy()
        result["ok"] = True
        result["native_available"] = app.native_gti.NATIVE_AVAILABLE
    except Exception:
        result["error"] = traceback.format_exc()
    if report:
        Path(report).write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                encoding="utf-8")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--self-test-report")
    parser.add_argument("--release-test-report", help=argparse.SUPPRESS)
    parser.add_argument("--open-loop-tab", action="store_true", help=argparse.SUPPRESS)
    args, _ = parser.parse_known_args()
    if args.release_test_report:
        try:
            import release_probe
            result = release_probe.run()
        except Exception:
            result = {"ok": False, "error": traceback.format_exc()}
        Path(args.release_test_report).write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                                  encoding="utf-8")
        raise SystemExit(0 if result["ok"] else 1)
    if args.self_test:
        raise SystemExit(self_test(args.self_test_report))
    app.main(initial_tab=1 if args.open_loop_tab else 0)
