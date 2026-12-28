from __future__ import annotations

from pathlib import Path

import pytest

from ngpvan_mcp.cli import main
from ngpvan_mcp.config import Config, ConfigError
from ngpvan_mcp.secrets import MissingKeyError, load_api_key, with_mode


def test_defaults_are_read_only_and_initials():
    c = Config()
    assert c.names == "initial"
    assert not c.write_enabled("record_roster_decision")


def test_loads_example_file():
    c = Config.load("ngpvan-mcp.example.toml")
    assert not c.write_enabled("record_roster_decision")
    assert c.limits.requests_per_second > 0
    assert c.programs[0].name == "Your Program" and c.programs[0].door_contact_types == ("Walk", "Paid Walk")
    assert c.pull.first_window_days == 89 and c.pull.optional_columns["team_id"] == "TeamID"


def test_the_cloud_run_sketch_is_refused_with_one_plain_line_as_its_notes_say(capsys):
    """This fails once the sketch is made to work, so the notes change with it."""
    file = Path("deploy/cloudrun.toml")
    assert Config.load(file).audit_log == "stderr"
    assert main(["--config", str(file), "--transport", "http"]) == 2
    assert capsys.readouterr().err == "ngpvan-mcp: no [[programs]] in the config; add at least one\n"
    notes = " ".join(Path("infra/README.md").read_text().split())
    assert "can't be deployed as it is" in notes and "no [[programs]] in the config; add at least one" in notes
    assert "can't be deployed as it is" in file.read_text()


def test_api_key_in_config_is_refused():
    with pytest.raises(ConfigError, match="VAN_API_KEY"):
        Config.from_mapping({"van": {"api_key": "abc|1"}})


def test_unknown_write_tool_is_refused():
    with pytest.raises(ConfigError, match="apply_canvass_response"):
        Config.from_mapping({"writes": {"apply_canvass_response": True}})


def test_program_entries_are_checked():
    with pytest.raises(ConfigError, match="committee_id"):
        Config.from_mapping({"programs": [{"name": "A"}]})
    two = [{"name": "A", "committee_id": 1, "offices": ["North"]}, {"name": "B", "committee_id": 1, "offices": ["North"]}]
    with pytest.raises(ConfigError, match="North"):
        Config.from_mapping({"programs": two})
    with pytest.raises(ConfigError, match="unique"):
        Config.from_mapping({"programs": [two[0], two[0]]})


def test_bad_policy_and_mode():
    with pytest.raises(ConfigError):
        Config.from_mapping({"privacy": {"names": "everything"}})
    with pytest.raises(ConfigError):
        Config.from_mapping({"van": {"database_mode": 2}})


def test_with_mode_adds_or_checks_suffix():
    assert with_mode("abc", 1) == "abc|1"
    assert with_mode("abc|0", 0) == "abc|0"
    with pytest.raises(MissingKeyError, match="database mode"):
        with_mode("abc|0", 1)
    with pytest.raises(MissingKeyError):
        with_mode("abc|7", 1)


def test_key_from_env():
    assert load_api_key(1, env={"VAN_API_KEY": "abc"}).reveal() == "abc|1"


def test_key_from_secret_manager():
    seen = []

    def fetch(name):
        seen.append(name)
        return "from-secret"

    name = "projects/p/secrets/van-api-key/versions/latest"
    key = load_api_key(1, env={"VAN_API_KEY_SECRET": name}, fetch_secret=fetch)
    assert key.reveal() == "from-secret|1" and seen == [name]


def test_missing_key_points_to_demo():
    with pytest.raises(MissingKeyError, match="--demo"):
        load_api_key(1, env={})
