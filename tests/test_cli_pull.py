"""`ngpvan-mcp-pull`: loading the program's own records, and refusing to pull without a key."""

from __future__ import annotations

from ngpvan_mcp.cli import pull_main
from ngpvan_mcp.store import Store


def _config(tmp_path):
    cfg = tmp_path / "cfg.toml"
    cfg.write_text(f'[store]\npath = "{tmp_path / "db.sqlite"}"\n'
                   '[[programs]]\nname = "Test Program"\ncommittee_id = 1\noffices = ["North"]\n')
    return cfg


def test_import_roster_goals_and_exclusions(tmp_path, capsys):
    cfg = _config(tmp_path)
    files = {
        "roster": "program,person,first_name,last_name,office,van_user_id,role\n"
                  "Test Program,ana-ruiz,Ana,Ruiz,North,101,canvasser\n"
                  "Test Program,ana-ruiz,Ana,Ruiz,North,103,canvasser\n"
                  "Test Program,bo-li,Bo,Li,North,,canvasser\n"
                  "Test Program,cy-ng,Cy,Ng,North,102,organizer\n",
        "goals": "program,office,date,doors\nTest Program,North,2026-10-07,120\n",
        "exclusions": "program,kind,office,date,floor,reason\nTest Program,training_day,North,2026-10-10,10,training\n",
    }
    for kind, text in files.items():
        path = tmp_path / f"{kind}.csv"
        path.write_text(text)
        assert pull_main(["--config", str(cfg), "import", kind, str(path), "--reviewer", "Gil M."]) == 0
    s = Store(tmp_path / "db.sqlite", read_only=True)
    ros = s.roster("Test Program")
    assert [a["van_user_id"] for a in ros] == [101, 102, 103]
    assert ros[0]["person_id"] == ros[2]["person_id"] and all(a["status"] == "ours" for a in ros)
    assert [p["first_name"] for p in s.people("Test Program")] == ["Ana", "Bo", "Cy"]
    d = s.one("SELECT * FROM decisions")
    assert d["action"] == "import" and d["reviewer"] == "Gil M."
    assert s.one("SELECT floor FROM exclusions")["floor"] == 10
    assert s.one("SELECT doors FROM goals")["doors"] == 120


def test_pull_without_a_key_stops_cleanly(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("VAN_API_KEY", raising=False)
    monkeypatch.delenv("VAN_API_KEY_SECRET", raising=False)
    assert pull_main(["--config", str(_config(tmp_path))]) == 2
    assert "VAN_API_KEY" in capsys.readouterr().err
