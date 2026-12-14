import json
import os
import stat

from click.testing import CliRunner

from pfgen import core
from pfgen.cli import main


def run(*args):
    result = CliRunner().invoke(main, [str(a) for a in args])
    return result


def test_seed_prints_a_seed_and_its_hash():
    r = run("seed", "--json")
    assert r.exit_code == 0
    data = json.loads(r.output)
    assert core.commitment(data["serverSeed"]) == data["serverSeedHash"]
    assert run("seed", "--bytes", 8).exit_code != 0


def test_full_operator_cycle(tmp_path):
    d = tmp_path / "state"
    assert run("init", "--dir", d, "--rounds", 200).exit_code == 0
    secret = json.loads((d / "secret.json").read_text())
    public = json.loads((d / "commitment.json").read_text())

    # the public file holds hashes only
    text = (d / "commitment.json").read_text()
    assert secret["serverSeeds"][0]["serverSeed"] not in text
    assert secret["chain"]["secret"] not in text
    assert stat.S_IMODE(os.stat(d / "secret.json").st_mode) == 0o600
    assert run("init", "--dir", d).exit_code != 0          # no overwrite

    # rounds have no crash point until the salt is set, and the salt is set once
    assert "set the salt first" in run("round", "--dir", d, 1).output
    assert run("salt", "--dir", d, "block-hash-or-other-late-value").exit_code == 0
    assert run("salt", "--dir", d, "another").exit_code != 0
    out = run("round", "--dir", d, 3).output
    h = out.split("hash")[1].split()[0]
    assert core.round_number(h, public["chain"]["terminator"], 200) == 3

    # rotation reveals seed 0, commits seed 1 and writes a verifier session file
    first_seed = secret["serverSeeds"][0]["serverSeed"]
    r = run("rotate", "--dir", d, "--client-seed", "player-seed", "--last-nonce", 41)
    assert r.exit_code == 0, r.output
    session = json.loads((d / "reveals" / "seed-0.json").read_text())
    assert session["serverSeed"] == first_seed
    assert session["serverSeedHash"] == public["seeds"]["active"]["serverSeedHash"]
    assert session["clientSeed"] == "player-seed" and session["bets"] == []
    public2 = json.loads((d / "commitment.json").read_text())
    assert public2["seeds"]["active"]["index"] == 1
    assert public2["seeds"]["active"]["serverSeedHash"] != session["serverSeedHash"]

    ok = run("check", d / "commitment.json", "--round-hash", h)
    assert ok.exit_code == 0 and "round 3" in ok.output


def test_check_catches_a_swapped_seed(tmp_path):
    d = tmp_path / "state"
    run("init", "--dir", d, "--rounds", 10)
    run("rotate", "--dir", d, "--client-seed", "c", "--last-nonce", 0)
    pub = json.loads((d / "commitment.json").read_text())
    pub["seeds"]["revealed"][0]["serverSeed"] = core.new_server_seed()
    (d / "commitment.json").write_text(json.dumps(pub))
    bad = run("check", d / "commitment.json")
    assert bad.exit_code == 1 and "MISMATCH" in bad.output
    assert run("check", d / "commitment.json", "--round-hash", "00" * 32).exit_code == 1
