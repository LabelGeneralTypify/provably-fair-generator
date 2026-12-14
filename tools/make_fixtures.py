"""Rebuild tests/fixtures/upstream.json from local clones of the three verifier repositories.

    git clone https://github.com/LabelGeneralTypify/provably-fair-verifier.git
    git clone https://github.com/LabelGeneralTypify/provably-fair-algorithm.git
    git clone https://github.com/LabelGeneralTypify/crash-game.git
    python3 tools/make_fixtures.py <folder with the three clones>
"""
import json
import re
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else "upstream")
out = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "upstream.json"


def commit(repo):
    return subprocess.check_output(["git", "-C", str(root / repo), "rev-parse", "HEAD"], text=True).strip()


ver = json.loads((root / "provably-fair-verifier/test/vectors.json").read_text())
alg = json.loads((root / "provably-fair-algorithm/vectors/vectors.json").read_text())
readme = (root / "crash-game/README.md").read_text()

demo = re.search(r"secret `([^`]+)`, ([\d,]+) rounds, salt `([^`]+)`", readme)
term = re.search(r"terminator ([0-9a-f]{64})", readme).group(1)
rounds = [{"round": int(n), "crash": c, "hash": h}
          for n, c, h in re.findall(r"^round (\d+)\s+([\d.]+x)\s+([0-9a-f]{64})$", readme, re.M)]

data = {
    "note": "Copied from the MIT-licensed repositories named below. Rebuild with tools/make_fixtures.py.",
    "provably-fair-verifier": {
        "commit": commit("provably-fair-verifier"),
        "file": "test/vectors.json",
        "sha256": [x for x in ver["sha256"] if x["input"] != "abc"],
        "bets": [{k: b[k] for k in ("serverSeed", "clientSeed", "nonce", "firstUint32")} for b in ver["bets"]],
    },
    "provably-fair-algorithm": {
        "commit": commit("provably-fair-algorithm"),
        "file": "vectors/vectors.json",
        "commitments": alg["commitments"],
        "bets": [{k: b[k] for k in ("serverSeed", "clientSeed", "nonce", "digest0", "firstUint32",
                                     "crashEdge1", "crashEdge3")} for b in alg["bets"]],
    },
    "crash-game": {
        "commit": commit("crash-game"),
        "file": "README.md, demo chain",
        "secret": demo.group(1),
        "rounds": int(demo.group(2).replace(",", "")),
        "salt": demo.group(3),
        "terminator": term,
        "firstRounds": rounds,
    },
}
out.write_text(json.dumps(data, indent=2) + "\n")
print(f"wrote {out}: {len(data['provably-fair-verifier']['bets'])} + {len(data['provably-fair-algorithm']['bets'])} bets, "
      f"{len(rounds)} chain rounds")
