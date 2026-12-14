"""The two files an operator keeps: secret.json (private) and commitment.json (public).

secret.json holds the active server seed, every earlier one and the chain
secret. It is written with mode 0600 and must never be published.

commitment.json holds only hashes until a seed is revealed. Publish it before
the first bet and again after every rotation, so players can compare the
revealed seed with the hash they saw earlier.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, core

SECRET_FILE = "secret.json"
PUBLIC_FILE = "commitment.json"
REVEAL_DIR = "reveals"

SEED_SCHEME = (
    "commitment = SHA-256(UTF-8 server seed); "
    "digest = HMAC-SHA256(key = UTF-8 server seed, message = clientSeed:nonce:cursor); "
    "nonce starts at 0"
)
CHAIN_SCHEME = (
    "h0 = SHA-256(UTF-8 secret); h(i) = SHA-256(raw bytes of h(i-1)); "
    "round n plays h(rounds - n); digest = HMAC-SHA256(key = raw round hash, message = UTF-8 salt); "
    "crash = max(1, floor((10000 - edgeBp) * 2^52 / (100 * (2^52 - r))) / 100), r = first 52 bits"
)


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _write_json(path: Path, data: dict, private: bool = False) -> None:
    tmp = path.with_name(path.name + ".tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(tmp, flags, 0o600 if private else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    if private:
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _read_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Operator:
    """Loads, changes and saves the secret and public files in one directory."""

    def __init__(self, directory: str | os.PathLike):
        self.dir = Path(directory)
        self.secret_path = self.dir / SECRET_FILE
        self.public_path = self.dir / PUBLIC_FILE
        self.secret: dict = {}
        self.public: dict = {}

    # -------------------------------------------------------------- set up
    @classmethod
    def init(cls, directory, rounds: int, edge_bp: int = 100, seed_bytes: int = core.DEFAULT_SEED_BYTES,
             server_seed: str | None = None, chain_secret: str | None = None) -> "Operator":
        op = cls(directory)
        op.dir.mkdir(parents=True, exist_ok=True)
        if op.secret_path.exists() or op.public_path.exists():
            raise FileExistsError(f"{op.dir} already holds a commitment, refusing to overwrite it")
        server_seed = server_seed or core.new_server_seed(seed_bytes)
        chain_secret = chain_secret or core.new_chain_secret(seed_bytes)
        stamp = now()
        op.secret = {
            "version": 1,
            "warning": "PRIVATE. Never publish this file.",
            "serverSeeds": [{"index": 0, "serverSeed": server_seed, "createdAt": stamp}],
            "chain": {"secret": chain_secret, "rounds": rounds},
        }
        op.public = {
            "version": 1,
            "generator": f"provably-fair-generator {__version__}",
            "createdAt": stamp,
            "seeds": {
                "scheme": SEED_SCHEME,
                "active": {"index": 0, "serverSeedHash": core.commitment(server_seed), "committedAt": stamp},
                "revealed": [],
            },
            "chain": {
                "scheme": CHAIN_SCHEME,
                "rounds": rounds,
                "edgeBp": edge_bp,
                "terminator": core.terminator(chain_secret, rounds),
                "salt": None,
                "saltSetAt": None,
            },
        }
        op.save()
        return op

    @classmethod
    def load(cls, directory) -> "Operator":
        op = cls(directory)
        op.secret = _read_json(op.secret_path)
        op.public = _read_json(op.public_path)
        return op

    def save(self) -> None:
        _write_json(self.secret_path, self.secret, private=True)
        _write_json(self.public_path, self.public)

    # ------------------------------------------------------------ seed pairs
    @property
    def active_seed(self) -> str:
        return self.secret["serverSeeds"][-1]["serverSeed"]

    def rotate(self, client_seed: str, last_nonce: int, seed_bytes: int = core.DEFAULT_SEED_BYTES,
               next_seed: str | None = None) -> tuple[dict, Path]:
        """Reveal the active server seed and commit to a new one.

        Writes reveals/seed-<index>.json in the session layout that
        provably-fair-verifier reads, with an empty bets list for the player
        to fill from their history.
        """
        if last_nonce < -1:
            raise ValueError("last nonce is -1 (no bets) or higher")
        old = self.secret["serverSeeds"][-1]
        active = self.public["seeds"]["active"]
        if core.commitment(old["serverSeed"]) != active["serverSeedHash"]:
            raise RuntimeError("secret.json and commitment.json disagree, stop and investigate")
        stamp = now()
        session = {
            "serverSeed": old["serverSeed"],
            "serverSeedHash": active["serverSeedHash"],
            "clientSeed": client_seed,
            "nonceFrom": 0,
            "nonceTo": last_nonce,
            "committedAt": active["committedAt"],
            "revealedAt": stamp,
            "bets": [],
        }
        self.public["seeds"]["revealed"].append({"index": old["index"], **{k: session[k] for k in (
            "serverSeed", "serverSeedHash", "clientSeed", "nonceFrom", "nonceTo", "committedAt", "revealedAt")}})

        new_seed = next_seed or core.new_server_seed(seed_bytes)
        index = old["index"] + 1
        self.secret["serverSeeds"].append({"index": index, "serverSeed": new_seed, "createdAt": stamp})
        self.public["seeds"]["active"] = {"index": index, "serverSeedHash": core.commitment(new_seed),
                                          "committedAt": stamp}
        reveal_dir = self.dir / REVEAL_DIR
        reveal_dir.mkdir(exist_ok=True)
        reveal_path = reveal_dir / f"seed-{old['index']}.json"
        _write_json(reveal_path, session)
        self.save()
        return session, reveal_path

    # ------------------------------------------------------------ hash chain
    def set_salt(self, salt: str) -> None:
        chain = self.public["chain"]
        if chain["salt"] is not None:
            raise RuntimeError("the salt is already set; changing it would change every round")
        if not salt:
            raise ValueError("the salt must not be empty")
        chain["salt"] = salt
        chain["saltSetAt"] = now()
        self.save()

    def round(self, n: int) -> dict:
        chain = self.public["chain"]
        h = core.round_hash(self.secret["chain"]["secret"], chain["rounds"], n)
        out = {"round": n, "hash": h}
        if chain["salt"] is not None:
            out["crash"] = core.crash_hundredths(h, chain["salt"], chain["edgeBp"])
        return out


def audit(public: dict, round_hash_hex: str | None = None) -> list[tuple[str, bool, str]]:
    """Checks a player can run on the public file alone."""
    rows = []
    for rev in public["seeds"]["revealed"]:
        ok = core.commitment(rev["serverSeed"]) == rev["serverSeedHash"]
        rows.append((f"seed {rev['index']}", ok, "SHA-256 of revealed seed matches" if ok else "hash MISMATCH"))
    chain = public["chain"]
    if round_hash_hex:
        n = core.round_number(round_hash_hex, chain["terminator"], chain["rounds"])
        if n is None:
            rows.append(("round", False, "hash does not reach the terminator"))
        else:
            detail = f"round {n}"
            if chain["salt"] is not None:
                detail += " crash " + core.format_x(core.crash_hundredths(round_hash_hex, chain["salt"], chain["edgeBp"]))
            rows.append(("round", True, detail))
    return rows
