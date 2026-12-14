import hashlib

import pytest

from pfgen import core


def test_sha256_matches_fips_180_4_abc_example():
    assert hashlib.sha256(b"abc").hexdigest() == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


def test_server_seed_is_64_hex_chars_and_never_repeats():
    seeds = {core.new_server_seed() for _ in range(1000)}
    assert len(seeds) == 1000
    assert all(len(s) == 64 and int(s, 16) >= 0 for s in seeds)


def test_short_seeds_are_refused():
    with pytest.raises(ValueError):
        core.new_server_seed(15)
    assert len(core.new_server_seed(16)) == 32


def test_commitment_hashes_the_seed_text_not_its_bytes():
    seed = "4f1c0a9e3b7d52c86e0f9a1b2c3d4e5f"
    assert core.commitment(seed) == hashlib.sha256(seed.encode()).hexdigest()
    assert core.commitment(seed) != hashlib.sha256(bytes.fromhex(seed)).hexdigest()


def test_each_link_is_sha256_of_the_previous_raw_bytes():
    links = core.build_chain("unit-test-secret", 50)
    assert links[0] == hashlib.sha256(b"unit-test-secret").hexdigest()
    for a, b in zip(links, links[1:]):
        assert hashlib.sha256(bytes.fromhex(a)).hexdigest() == b
    assert core.terminator("unit-test-secret", 50) == links[50]


def test_rounds_walk_the_chain_backwards_and_verify():
    links = core.build_chain("unit-test-secret", 50)
    for n in (1, 2, 25, 50):
        h = core.round_hash("unit-test-secret", 50, n)
        assert h == links[50 - n]
        assert core.round_number(h, links[50], 50) == n
    assert core.round_number(links[50], links[50], 50) is None
    with pytest.raises(ValueError):
        core.round_hash("unit-test-secret", 50, 51)


def test_round_limits():
    with pytest.raises(ValueError):
        core.terminator("x", 0)
    with pytest.raises(ValueError):
        core.terminator("x", core.MAX_ROUNDS + 1)


def test_crash_formula_at_fixed_points():
    # r = 0 -> 0.99 -> floored to 1.00x; r = 2^51 -> 1.98x; r = 2^52 - 1 -> huge
    assert core.crash_from_digest("0" * 13) == 100
    assert core.crash_from_digest("8000000000000") == 198
    assert core.crash_from_digest("8000000000000", edge_bp=0) == 200
    assert core.crash_from_digest("fffffffffffff") == 99 * (1 << 52) // 1
    with pytest.raises(ValueError):
        core.crash_from_digest("0" * 13, edge_bp=10000)


def test_salt_changes_the_crash_point():
    h = core.round_hash("unit-test-secret", 50, 1)
    points = {core.crash_hundredths(h, f"salt-{i}") for i in range(20)}
    assert len(points) > 10


def test_format():
    assert core.format_x(100) == "1.00x"
    assert core.format_x(453) == "4.53x"
