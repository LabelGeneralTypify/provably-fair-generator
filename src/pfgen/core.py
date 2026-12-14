"""Operator-side primitives: server seeds, commitments, SHA-256 hash chains.

Everything here uses the Python standard library. Randomness comes from the
`secrets` module, which reads the operating system's CSPRNG.

Two schemes are covered, written so that independent verifiers can check them:

Seed pairs
    commitment = hex(SHA-256(UTF-8 bytes of the server seed text))
    digest     = HMAC-SHA256(key = UTF-8 server seed, message = "clientSeed:nonce:cursor")
    The server seed is a hex string, but it is hashed and used as a key as
    text, not decoded to bytes.

Hash chains (crash-style rounds)
    h0 = SHA-256(UTF-8 secret), h(i) = SHA-256(raw 32 bytes of h(i-1))
    h(rounds) is the terminator, published before round 1.
    Round n plays h(rounds - n). Its digest is HMAC-SHA256(key = raw bytes of
    the round hash, message = UTF-8 salt), and r = first 52 bits of it.
    crash = max(100, floor((10000 - edge) * 2^52 / (100 * (2^52 - r)))) hundredths
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

TWO_52 = 1 << 52
MIN_SEED_BYTES = 16          # 128 bits, below this a seed could be brute-forced offline
DEFAULT_SEED_BYTES = 32      # 256 bits, the size of a SHA-256 digest
MAX_ROUNDS = 10_000_000      # a verifier has to walk this many hashes in the worst case


# ---------------------------------------------------------------- seed pairs

def new_server_seed(nbytes: int = DEFAULT_SEED_BYTES) -> str:
    """A fresh server seed: `nbytes` from the OS CSPRNG, as lowercase hex."""
    if nbytes < MIN_SEED_BYTES:
        raise ValueError(f"a server seed needs at least {MIN_SEED_BYTES} bytes, got {nbytes}")
    return secrets.token_hex(nbytes)


def new_client_seed(nbytes: int = 8) -> str:
    """A default client seed for players who do not set their own."""
    return secrets.token_hex(nbytes)


def commitment(server_seed: str) -> str:
    """SHA-256 of the server seed text. This is what gets published before play."""
    return hashlib.sha256(server_seed.encode("utf-8")).hexdigest()


def bet_digest(server_seed: str, client_seed: str, nonce: int, cursor: int = 0) -> bytes:
    """HMAC-SHA256 digest of one bet step, the bytes a game reads its result from."""
    if nonce < 0 or cursor < 0:
        raise ValueError("nonce and cursor start at 0")
    message = f"{client_seed}:{nonce}:{cursor}".encode("utf-8")
    return hmac.new(server_seed.encode("utf-8"), message, hashlib.sha256).digest()


def first_uint32(server_seed: str, client_seed: str, nonce: int) -> int:
    """First 4 bytes of the bet's digest as a big-endian integer, 0 to 2^32 - 1."""
    return int.from_bytes(bet_digest(server_seed, client_seed, nonce)[:4], "big")


# --------------------------------------------------------------- hash chains

def new_chain_secret(nbytes: int = DEFAULT_SEED_BYTES) -> str:
    if nbytes < MIN_SEED_BYTES:
        raise ValueError(f"a chain secret needs at least {MIN_SEED_BYTES} bytes, got {nbytes}")
    return secrets.token_hex(nbytes)


def _check_rounds(rounds: int) -> None:
    if not isinstance(rounds, int) or rounds < 1:
        raise ValueError("rounds must be a positive integer")
    if rounds > MAX_ROUNDS:
        raise ValueError(f"rounds above {MAX_ROUNDS:,} make every check too slow")


def chain_start(secret: str) -> bytes:
    """h0 = SHA-256 of the UTF-8 secret."""
    return hashlib.sha256(secret.encode("utf-8")).digest()


def chain_link(secret: str, index: int) -> bytes:
    """h(index), found by hashing forward from h0."""
    h = chain_start(secret)
    for _ in range(index):
        h = hashlib.sha256(h).digest()
    return h


def terminator(secret: str, rounds: int) -> str:
    """h(rounds), the value published before round 1."""
    _check_rounds(rounds)
    return chain_link(secret, rounds).hex()


def build_chain(secret: str, rounds: int) -> list[str]:
    """All links h0 .. h(rounds) as hex. Memory grows with rounds; use for short chains."""
    _check_rounds(rounds)
    out = []
    h = chain_start(secret)
    out.append(h.hex())
    for _ in range(rounds):
        h = hashlib.sha256(h).digest()
        out.append(h.hex())
    return out


def round_hash(secret: str, rounds: int, n: int) -> str:
    """Hash played in round n (1-based): h(rounds - n)."""
    _check_rounds(rounds)
    if not 1 <= n <= rounds:
        raise ValueError(f"round must be between 1 and {rounds}, got {n}")
    return chain_link(secret, rounds - n).hex()


def round_number(round_hash_hex: str, terminator_hex: str, max_steps: int = MAX_ROUNDS) -> int | None:
    """How many SHA-256 steps take the round hash to the terminator, or None."""
    h = bytes.fromhex(round_hash_hex)
    target = bytes.fromhex(terminator_hex)
    for n in range(1, max_steps + 1):
        h = hashlib.sha256(h).digest()
        if h == target:
            return n
    return None


def round_digest(round_hash_hex: str, salt: str) -> str:
    return hmac.new(bytes.fromhex(round_hash_hex), salt.encode("utf-8"), hashlib.sha256).hexdigest()


def crash_hundredths(round_hash_hex: str, salt: str, edge_bp: int = 100) -> int:
    """Crash point in hundredths (198 means 1.98x). edge_bp is the edge in basis points."""
    return crash_from_digest(round_digest(round_hash_hex, salt), edge_bp)


def crash_from_digest(digest_hex: str, edge_bp: int = 100) -> int:
    """Crash point in hundredths from any hex digest, using its first 52 bits."""
    if not 0 <= edge_bp < 10000:
        raise ValueError("edge_bp must be from 0 to 9999")
    r = int(digest_hex[:13], 16)
    value = (10000 - edge_bp) * TWO_52 // (100 * (TWO_52 - r))
    return max(100, value)


def format_x(hundredths: int) -> str:
    return f"{hundredths // 100}.{hundredths % 100:02d}x"
