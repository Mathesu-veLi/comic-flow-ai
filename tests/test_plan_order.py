"""Tests for scripts/plan_order.py — input block building and RESULT handling."""

from scripts import plan_order as po


def test_build_input_place_lists_cbzs_and_targets(tmp_path):
    cbz = tmp_path / "a.cbz"
    args = po.argparse.Namespace(
        input="", mode="place", cbz=[str(cbz)], targets=["batman", "superman"],
        track="", until="", from_="", to="", proposal=str(tmp_path / "p.json"))
    block = po.build_input(args)
    assert "TARGETS=batman,superman" in block
    assert f"CBZ={cbz.resolve()}" in block
    assert f"PROPOSAL={(tmp_path / 'p.json').resolve()}" in block


def test_build_input_place_without_targets_says_none(tmp_path):
    args = po.argparse.Namespace(
        input="", mode="place", cbz=[], targets=[],
        track="", until="", from_="", to="", proposal=str(tmp_path / "p.json"))
    assert "TARGETS=none" in po.build_input(args)


def test_build_input_backfill_requires_track_and_until(tmp_path):
    args = po.argparse.Namespace(
        input="", mode="backfill", cbz=[], targets=[],
        track="superman", until="", from_="", to="", proposal=str(tmp_path / "p.json"))
    try:
        po.build_input(args)
        raise AssertionError("expected SystemExit")
    except SystemExit as exc:
        assert "--until" in str(exc)


def test_build_input_extend_includes_optional_to(tmp_path):
    args = po.argparse.Namespace(
        input="", mode="extend", cbz=[], targets=["x"],
        track="batman", until="", from_="u-1", to="2027-01",
        proposal=str(tmp_path / "p.json"))
    block = po.build_input(args)
    assert "MODE=extend" in block and "FROM=u-1" in block and "TO=2027-01" in block


def test_build_input_reads_block_file(tmp_path):
    block = tmp_path / "block.txt"
    block.write_text("MODE=backfill\nTRACK=x\nPROPOSAL=/tmp/p.json\n")
    args = po.argparse.Namespace(
        input=str(block), mode="place", cbz=[], targets=[],
        track="", until="", from_="", to="", proposal="")
    assert po.build_input(args).startswith("MODE=backfill")


def test_result_of_parses_first_line():
    assert po.result_of("RESULT: OK\nPROPOSAL: /x") == "OK"
    assert po.result_of("RESULT: ALREADY_PLACED\nX") == "ALREADY_PLACED"
    assert po.result_of("no result") == ""


def test_main_requires_proposal_or_input(capsys):
    assert po.main([]) == 1
    assert "Usage" in capsys.readouterr().err


def test_main_success_with_proposal(tmp_path, monkeypatch, capsys):
    proposal = tmp_path / "p.json"
    proposal.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(po.agent, "run",
                        lambda **kw: "RESULT: OK\nPROPOSAL: /p.json\nNEW_UNITS: 1")
    assert po.main(["--cbz", str(tmp_path / "a.cbz"), "--proposal", str(proposal)]) == 0
    assert "RESULT: OK" in capsys.readouterr().out


def test_main_fails_when_ok_without_file(tmp_path, monkeypatch):
    monkeypatch.setattr(po.agent, "run", lambda **kw: "RESULT: OK")
    proposal = tmp_path / "missing.json"
    assert po.main(["--cbz", str(tmp_path / "a.cbz"), "--proposal", str(proposal)]) == 2


def test_main_fails_on_error_result(tmp_path, monkeypatch):
    monkeypatch.setattr(po.agent, "run", lambda **kw: "RESULT: ERROR\nDOUBTS: x")
    proposal = tmp_path / "p.json"
    proposal.write_text("{}", encoding="utf-8")
    assert po.main(["--cbz", str(tmp_path / "a.cbz"), "--proposal", str(proposal)]) == 2


def test_main_fails_on_agent_error(tmp_path, monkeypatch):
    def boom(**kw):
        raise po.agent.AgentError("step limit")
    monkeypatch.setattr(po.agent, "run", boom)
    assert po.main(["--cbz", str(tmp_path / "a.cbz"),
                    "--proposal", str(tmp_path / "p.json")]) == 2
