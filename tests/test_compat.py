"""Values published by provably-fair-verifier, provably-fair-algorithm and crash-game.

The fixtures are copied from those repositories (tools/make_fixtures.py). If the
generator ever hashed, keyed or chained differently, a seed or chain it makes
would stop verifying there, and one of these tests would fail first.
"""
import json
from pathlib import Path

import pytest

from pfgen import core

FIX = json.loads((Path(__file__).parent / "fixtures" / "upstream.json").read_text())
VER = FIX["provably-fair-verifier"]
ALG = FIX["provably-fair-algorithm"]
CRASH = FIX["crash-game"]


@pytest.mark.parametrize("row", VER["sha256"], ids=lambda r: r["input"])
def test_commitment_matches_verifier(row):
    assert core.commitment(row["input"]) == row["hex"]


@pytest.mark.parametrize("row", ALG["commitments"], ids=lambda r: r["serverSeed"])
def test_commitment_matches_algorithm(row):
    assert core.commitment(row["serverSeed"]) == row["sha256"]


@pytest.mark.parametrize("bet", VER["bets"], ids=lambda b: f"{b['serverSeed']}#{b['nonce']}")
def test_first_number_matches_verifier(bet):
    assert core.first_uint32(bet["serverSeed"], bet["clientSeed"], bet["nonce"]) == bet["firstUint32"]


@pytest.mark.parametrize("bet", ALG["bets"], ids=lambda b: f"{b['serverSeed']}#{b['nonce']}")
def test_digest_and_crash_edges_match_algorithm(bet):
    d = core.bet_digest(bet["serverSeed"], bet["clientSeed"], bet["nonce"]).hex()
    assert d == bet["digest0"]
    assert core.first_uint32(bet["serverSeed"], bet["clientSeed"], bet["nonce"]) == bet["firstUint32"]
    assert core.format_x(core.crash_from_digest(d, 100)) == bet["crashEdge1"] + "x"
    assert core.format_x(core.crash_from_digest(d, 300)) == bet["crashEdge3"] + "x"


def test_chain_matches_crash_game_demo():
    assert core.terminator(CRASH["secret"], CRASH["rounds"]) == CRASH["terminator"]
    for r in CRASH["firstRounds"]:
        h = core.round_hash(CRASH["secret"], CRASH["rounds"], r["round"])
        assert h == r["hash"]
        assert core.format_x(core.crash_hundredths(h, CRASH["salt"])) == r["crash"]
        assert core.round_number(h, CRASH["terminator"], CRASH["rounds"]) == r["round"]
