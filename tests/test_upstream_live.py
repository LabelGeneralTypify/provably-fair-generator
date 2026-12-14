"""Run fresh output of this generator through the three verifier repositories.

Skipped unless PFGEN_UPSTREAM points at a folder holding clones of
provably-fair-verifier, provably-fair-algorithm and crash-game.
tools/check-upstream.sh makes the clones and runs this file. Needs Node 22.18+
(the verifier's examples are TypeScript run by Node directly) and python3.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from pfgen import core
from pfgen.cli import main

UP = os.environ.get("PFGEN_UPSTREAM")
pytestmark = pytest.mark.skipif(not UP or not shutil.which("node"), reason="set PFGEN_UPSTREAM and install Node")


def sh(*args, cwd=None, check=True):
    p = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f"{args} exited {p.returncode}\n{p.stdout}\n{p.stderr}")
    return p


def field(text, name):
    m = re.search(rf"^{re.escape(name)}\s+(.+)$", text, re.M)
    assert m, f"{name!r} not in output:\n{text}"
    return m.group(1).strip()


@pytest.fixture(scope="module")
def state(tmp_path_factory):
    d = tmp_path_factory.mktemp("live") / "state"
    runner = CliRunner()
    assert runner.invoke(main, ["init", "--dir", str(d), "--rounds", "300"]).exit_code == 0
    assert runner.invoke(main, ["salt", "--dir", str(d), "live-check-salt"]).exit_code == 0
    return d


def test_crash_game_verifies_a_generated_round(state):
    public = json.loads((state / "commitment.json").read_text())
    secret = json.loads((state / "secret.json").read_text())
    h = core.round_hash(secret["chain"]["secret"], 300, 7)
    ours = core.format_x(core.crash_hundredths(h, "live-check-salt"))
    out = sh("node", "verify.js", h, "--terminator", public["chain"]["terminator"],
             "--salt", "live-check-salt", cwd=Path(UP) / "crash-game").stdout
    assert field(out, "chain") == "OK, round 7"
    assert field(out, "crash") == ours


def test_crash_game_rejects_a_hash_from_another_chain(state):
    public = json.loads((state / "commitment.json").read_text())
    stranger = core.round_hash("not-our-secret", 300, 7)
    p = sh("node", "verify.js", stranger, "--terminator", public["chain"]["terminator"],
           "--salt", "live-check-salt", "--max", "400", cwd=Path(UP) / "crash-game", check=False)
    assert p.returncode == 1 and "FAIL" in p.stdout


def test_revealed_seed_passes_algorithm_and_verifier(state, tmp_path):
    client = "live-check-client-seed"
    r = CliRunner().invoke(main, ["rotate", "--dir", str(state), "--client-seed", client, "--last-nonce", "3"])
    assert r.exit_code == 0, r.output
    session = json.loads((state / "reveals" / "seed-0.json").read_text())
    seed = session["serverSeed"]

    # provably-fair-algorithm, Python and JavaScript, computes the results the player saw
    alg = Path(UP) / "provably-fair-algorithm"
    results = {}
    for nonce in range(4):
        py = sh(sys.executable, alg / "python" / "provably_fair.py", seed, client, nonce).stdout
        js = sh("node", alg / "js" / "cli.mjs", seed, client, nonce).stdout
        assert py == js
        assert field(py, "commitment") == session["serverSeedHash"]
        results[nonce] = py

    session["bets"] = [
        {"nonce": 0, "game": "dice", "reported": field(results[0], "dice")},
        {"nonce": 1, "game": "roulette", "reported": field(results[1], "roulette")},
        {"nonce": 2, "game": "keno", "reported": [int(x) for x in field(results[2], "keno 10/40").split(",")]},
        {"nonce": 3, "game": "mines", "mines": 3,
         "reported": [int(x) for x in field(results[3], "mines 3/25").split(",")]},
    ]
    history = tmp_path / "history.json"
    history.write_text(json.dumps(session))

    # provably-fair-verifier checks the commitment and every bet
    out = sh("node", "examples/verify-history.ts", history, cwd=Path(UP) / "provably-fair-verifier").stdout
    assert field(out, "commitment") == "match"
    assert field(out, "bets matched") == "4 of 4"
    assert field(out, "missing nonces") == "none"

    # and fails it when one reported result is changed
    session["bets"][1]["reported"] = str((int(session["bets"][1]["reported"]) + 1) % 37)
    history.write_text(json.dumps(session))
    bad = sh("node", "examples/verify-history.ts", history, cwd=Path(UP) / "provably-fair-verifier", check=False)
    assert bad.returncode == 1 and field(bad.stdout, "bets matched") == "3 of 4"
