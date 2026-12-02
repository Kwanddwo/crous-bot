from crous_bot.storage import load_state, save_state


def test_missing_file_means_first_run(tmp_path):
    assert load_state(tmp_path / "state.json") is None


def test_round_trip(tmp_path):
    path = tmp_path / "nested" / "state.json"
    save_state(path, {"693": {"name": "AMARYLLIS", "price": "261 €"}})
    assert load_state(path) == {"693": {"name": "AMARYLLIS", "price": "261 €"}}
    # No temporary file left behind.
    assert [p.name for p in path.parent.iterdir()] == ["state.json"]


def test_corrupt_file_is_treated_as_first_run(tmp_path, caplog):
    path = tmp_path / "state.json"
    path.write_text("{ not json", encoding="utf-8")
    assert load_state(path) is None
    assert "unreadable" in caplog.text


def test_old_format_is_treated_as_first_run(tmp_path):
    # Version 1 of the bot saved a bare list.
    path = tmp_path / "state.json"
    path.write_text('[{"nom": "X", "lien": "https://..."}]', encoding="utf-8")
    assert load_state(path) is None
