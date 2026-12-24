from __future__ import annotations

import json
import threading

import config


def test_defaults_and_corrupt_json_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    assert config.load_config()["MAX_PAYLOAD_SIZE_BYTES"] == 35 * 1024 * 1024
    config.CONFIG_PATH.write_text("{bad", encoding="utf-8")
    assert config.load_config()["ALLOWED_ORIGIN"] == ""


def test_atomic_write(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    assert config.save_config({"ALLOWED_ORIGIN": "https://example.test"})
    assert json.loads(config.CONFIG_PATH.read_text())["ALLOWED_ORIGIN"] == "https://example.test"
    assert not list(tmp_path.glob("*.tmp"))


def test_app_state_thread_safety(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    state = config.AppState()
    threads = [threading.Thread(target=lambda: [state.add_print_job({"job_id": str(i)}) for i in range(50)]) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(state.print_jobs()) == 20
    state.add_connection("one")
    state.mark_authenticated("one")
    assert state.connection_count == 1
    assert state.authenticated_count == 1
    state.remove_connection("one")
    assert state.connection_count == 0


def test_public_edition_and_creator_metadata():
    import version

    assert version.CREATOR == "Krishnanunni H Pillai"
    assert not hasattr(config, "LICENSE_PATH")
