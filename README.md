# Provably Fair Generator

A provably fair generator creates the secret server seeds and SHA-256 hash chains a game commits to before play, and publishes only their hashes, so every result can be recomputed after the reveal. `pfgen` is a small Python command-line tool that does this for an operator-side demo, writes one private and one public JSON file, and is tested against three open verifiers.

![Provably fair generator: a cloud of random points condensing into a chain of hexagons that ends in a padlock, on a dark blue background](assets/banner.webp)

Checking a bet is the player's half of provably fair. This is the other half, the part that has to exist before the first bet. The output follows the layout the [provably-fair-verifier](https://github.com/LabelGeneralTypify/provably-fair-verifier), [provably-fair-algorithm](https://github.com/LabelGeneralTypify/provably-fair-algorithm) and [crash-game](https://github.com/LabelGeneralTypify/crash-game) repositories read, and a test runs fresh output through all three.

```bash
git clone https://github.com/LabelGeneralTypify/provably-fair-generator.git
cd provably-fair-generator
python3 -m pip install .        # Python 3.9+, installs click and the pfgen command
pfgen --help
```

## What the operator must commit

A commitment is a hash published before the thing it hashes is used. Once it is out, changing the secret behind it would change the hash, and anyone who saved the old one would notice. Two kinds of games need two kinds of commitment.

| Game type | Secret | Published before play | Revealed after |
|---|---|---|---|
| Per-player bets (dice, limbo, mines, keno, plinko) | server seed | SHA-256 of the server seed | the seed pair is rotated |
| Shared rounds (crash) | chain secret | the last link of a SHA-256 chain, the terminator | each round ends |

`pfgen init` creates both secrets and writes two files.

```bash
pfgen init --dir pf-state --rounds 10000
```

```text
wrote        pf-state/secret.json (private, mode 600)
wrote        pf-state/commitment.json (publish this)
seed hash    f0ce11237a666618456c6bd11aa4f08b84ac5f9206914ff7016a825b2e44d3e2
terminator   4753fd536e953e6a5ec4405d0bcc1f6a58f47a36b94882539b28808f6bd4a98f
rounds       10000
next         publish commitment.json, then run: pfgen salt --dir pf-state <salt>
```

`commitment.json` carries hashes, the exact formulas and nothing secret. The `scheme` strings spell out every step, so a player can write a verifier from the file alone.

```json
{
  "version": 1,
  "generator": "provably-fair-generator 1.0.0",
  "createdAt": "2026-12-14T14:58:22Z",
  "seeds": {
    "scheme": "commitment = SHA-256(UTF-8 server seed); digest = HMAC-SHA256(key = UTF-8 server seed, message = clientSeed:nonce:cursor); nonce starts at 0",
    "active": {
      "index": 0,
      "serverSeedHash": "f0ce11237a666618456c6bd11aa4f08b84ac5f9206914ff7016a825b2e44d3e2",
      "committedAt": "2026-12-14T14:58:22Z"
    },
    "revealed": []
  },
  "chain": {
    "scheme": "h0 = SHA-256(UTF-8 secret); h(i) = SHA-256(raw bytes of h(i-1)); round n plays h(rounds - n); ...",
    "rounds": 10000,
    "edgeBp": 100,
    "terminator": "4753fd536e953e6a5ec4405d0bcc1f6a58f47a36b94882539b28808f6bd4a98f",
    "salt": null,
    "saltSetAt": null
  }
}
```

The timestamps inside are written by the operator's own clock and prove nothing on their own. What counts is a copy of the file that someone else can date, such as a public git commit, a post, or a hash of the file placed somewhere with its own timestamp.

## Generating a server seed

```bash
pfgen seed
```

```text
server seed  d04e082a6475c4b03cdab92e1bd5c2b6f83dff24ef94aa31f0d6170a90a653f5
commitment   2f357b98fd9161ba99395ed67963f50ac94b85060aa01e158f06bde25725c3b9
```

The seed is 32 bytes from Python's [`secrets` module](https://docs.python.org/3/library/secrets.html), which reads the operating system's cryptographic random source. The module's documentation gives 32 bytes (256 bits) as sufficient for typical use. `--bytes` changes the size, and anything under 16 bytes is refused, because a short seed can be found by trying every value against the published hash.

The seed is printed as 64 hex characters, and the commitment is SHA-256 of that text in UTF-8. It is not SHA-256 of the 32 decoded bytes. The same text is the HMAC key for each bet:

```text
commitment = SHA-256("d04e08...53f5")
digest     = HMAC-SHA256(key = "d04e08...53f5", message = "clientSeed:nonce:cursor")
```

This is the layout the verifier and algorithm repositories use, and the tests check the generator against their published vectors. A site that decodes the seed from hex first gets a different hash from the same seed, so the choice has to be written down. `commitment.json` writes it down.

## Building a hash chain

A crash game needs every round fixed in advance with nothing revealed. The chain starts from a secret and hashes forward. Rounds are then played backwards.

```text
h0         = SHA-256(UTF-8 secret)
h1         = SHA-256(h0)              raw 32 bytes in, not hex text
...
h(rounds)  = terminator               published before round 1
round n    plays h(rounds - n)
```

After round n, its hash is revealed. Hashing it n times lands on the terminator, which proves it belongs to the chain, and hashing it once gives the hash of round n − 1. SHA-256 is specified in NIST [FIPS 180-4](https://csrc.nist.gov/pubs/fips/180-4/upd1/final), and nobody can compute a link from the one after it.

`pfgen chain` builds a chain on the spot. With a fixed secret it reproduces the demo chain from the crash-game README, hash for hash:

```bash
pfgen chain --rounds 1000 --secret crash-game-readme-demo --salt readme-demo-salt --show 3
```

```text
terminator  3b9df4f2e6792ae82c49132312f7f99dfa458f8121e583483b18570a97324cd8
salt        readme-demo-salt
round 1         1.01x  8947015bd5e5743378c9039e214e0ad2e32aad999f262f2edf515321aa3b0e98
round 2         4.53x  9af4f969b7dedc54347d9278f180506fdb3d8ff4a12788d91b39af2d99a52e53
round 3         3.21x  ae4e522d65e66ac4e866a21b8cc84e08da2106b7207246935abf4105e4acba62
```

Each crash point comes from `HMAC-SHA256(key = raw round hash, message = UTF-8 salt)`. The first 52 bits of that digest are r, and the crash point is max(1, floor((10000 − edge) × 2<sup>52</sup> / (100 × (2<sup>52</sup> − r))) / 100) with the edge in basis points, 100 by default. The code divides integers only, so a browser and a server cannot round differently. Our page on [the crash game algorithm, from hash chain to multiplier](https://labelgeneraltypify.github.io/provably-fair-guide/crash-game-algorithm/?utm_source=github&utm_medium=readme&utm_campaign=LabelGeneralTypify) explains why this formula returns at most 0.99 per 1 staked at every cash-out target.

The salt is what stops an operator from building a million chains and keeping the one it likes. It must be fixed after the terminator is public, for example as the hash of a block that had not been mined yet. `pfgen salt` records it once and refuses a second value, since a new salt would change every round.

```bash
pfgen salt --dir pf-state demo-salt-2026-12-14
pfgen round --dir pf-state 2
```

```text
salt         demo-salt-2026-12-14
set at       2026-12-14T14:58:23Z
round        2
hash         f4fba9952fe8acf971064c8c6144baca6cf34afc19bce8431cae35aa71b85759
crash        1.99x
```

Round 1 of the same chain came out at 1.00x, a round that ends the moment it starts. With a 1% edge about 1.98% of rounds do that. The crash-game verifier accepts the generated round without knowing where it came from:

```bash
node verify.js f4fba9952fe8acf971064c8c6144baca6cf34afc19bce8431cae35aa71b85759 \
  --terminator 4753fd536e953e6a5ec4405d0bcc1f6a58f47a36b94882539b28808f6bd4a98f \
  --salt demo-salt-2026-12-14 --list 1
```

```text
chain   OK, round 2
digest  80e48164b9f55a16032b9fdfe02995e9d56916dace86d1a2c36154cba52c766a
r       2267502588174165 (first 52 bits)
crash   1.99x

round  crash     hash
    2     1.99x  f4fba9952fe8acf971064c8c6144baca6cf34afc19bce8431cae35aa71b85759
    1     1.00x  3cd08872b52a436e2ce7c9fc6b705de58c52e7e182726b017ab559622f4c4400
```

## Revealing and rotating seeds

A server seed stays secret while bets are played on it, because anyone who knew it could compute the next result. When the player asks for a new seed pair, the old seed is revealed and a new one is committed in the same step.

```bash
pfgen rotate --dir pf-state --client-seed my-own-client-seed --last-nonce 41
```

```text
revealed     8dbeae3925cc3c4d076e285b527830a23495358e5cbeb9921d6c963c8f0f99d4
its hash     f0ce11237a666618456c6bd11aa4f08b84ac5f9206914ff7016a825b2e44d3e2
nonces       0 to 41
session file pf-state/reveals/seed-0.json
next hash    e3a98532743d3382d50341acf749f502f2a44234ec6e1847cecce018299b0079
```

The revealed seed hashes to the value committed at `init`, and `commitment.json` now lists it under `revealed` with the client seed and nonce range it served. `reveals/seed-0.json` is a session file in the shape `verifyHistory` from provably-fair-verifier reads:

```json
{
  "serverSeed": "8dbeae3925cc3c4d076e285b527830a23495358e5cbeb9921d6c963c8f0f99d4",
  "serverSeedHash": "f0ce11237a666618456c6bd11aa4f08b84ac5f9206914ff7016a825b2e44d3e2",
  "clientSeed": "my-own-client-seed",
  "nonceFrom": 0,
  "nonceTo": 41,
  "committedAt": "2026-12-14T14:58:22Z",
  "revealedAt": "2026-12-14T14:58:23Z",
  "bets": []
}
```

The player pastes their bet history into `bets` and runs `node examples/verify-history.ts` in that repository. Anyone can re-check the public file without the private one:

```bash
pfgen check pf-state/commitment.json --round-hash f4fba9952fe8acf971064c8c6144baca6cf34afc19bce8431cae35aa71b85759
```

```text
seed 0   OK   SHA-256 of revealed seed matches
round    OK   round 2 crash 1.99x
```

`check` exits with code 1 on any mismatch, so a revealed seed that was swapped in the file, or a round hash from another chain, fails a CI job. The order is what matters for the player. The client seed should be set after the server seed hash is published, or the operator could have chosen both.

| Command | What it does | Writes |
|---|---|---|
| `pfgen seed` | prints a server seed and its SHA-256 | nothing |
| `pfgen chain --rounds N` | prints a terminator and the first rounds | nothing |
| `pfgen init --dir D` | first server seed and a chain | `secret.json`, `commitment.json` |
| `pfgen salt --dir D TEXT` | fixes the chain salt, once | `commitment.json` |
| `pfgen round --dir D N` | hash and crash point of round N | nothing |
| `pfgen rotate --dir D ...` | reveals the active seed, commits the next | both files, `reveals/seed-<i>.json` |
| `pfgen check FILE` | re-checks revealed seeds and a round hash | nothing |

## Compatibility tests

```bash
python3 -m pip install -e ".[test]"
python3 -m pytest -q
```

```text
............................................sss                          [100%]
44 passed, 3 skipped in 0.20s
```

| File | What it checks | Tests |
|---|---|---|
| `test_core.py` | FIPS 180-4 "abc", seed size and uniqueness, chain links, round numbers, crash formula at fixed r | 10 |
| `test_compat.py` | published values of the three verifier repositories | 31 |
| `test_cli.py` | the full init, salt, round, rotate, check cycle, file modes, refusals, a tampered file | 3 |
| `test_upstream_live.py` | fresh output run through the three repositories, skipped offline | 3 |

`test_compat.py` holds values copied from the three repositories into `tests/fixtures/upstream.json`. It checks 6 published server seed hashes, the first 32-bit number of 24 bets, the full HMAC digest and the 1% and 3% crash points of 16 of them, and the terminator, round hashes and crash points of the crash-game demo chain. `tools/make_fixtures.py` rebuilds the file from fresh clones and records the commit each value came from.

The live test goes further. It clones the three repositories, generates a new seed and chain, and hands them over:

```bash
sh tools/check-upstream.sh       # needs git and Node 22.18+
```

```text
tests/test_upstream_live.py::test_crash_game_verifies_a_generated_round PASSED [ 33%]
tests/test_upstream_live.py::test_crash_game_rejects_a_hash_from_another_chain PASSED [ 66%]
tests/test_upstream_live.py::test_revealed_seed_passes_algorithm_and_verifier PASSED [100%]
```

The third test rotates a fresh seed, lets the Python and JavaScript implementations of provably-fair-algorithm compute a dice roll, a roulette pocket, a keno draw and a mines board from it, writes them into the session file, and has provably-fair-verifier confirm the commitment and all 4 bets. Then it changes one roulette result and expects 3 of 4.

## Security notes

- Randomness comes only from `secrets`. The `random` module is built for simulations, its documentation warns against security use, and it must never produce a seed.
- `secret.json` is created with mode 600 and is listed in `.gitignore`. It holds every seed the tool has made and the chain secret, so a leak of it exposes every round still to be played.
- `--secret` on `pfgen chain` exists to reproduce documented demos. A chain built from a guessable secret is not secret.
- A revealed server seed is finished. `rotate` always commits a new one, and the nonce must never repeat on a seed, because two bets with the same nonce read the same digest.
- The salt is fixed once and after the terminator is public. `pfgen salt` refuses to change it.
- A verifier may have to hash the whole chain to place one round, so length costs time. `pfgen` caps chains at 10,000,000 rounds, and the crash-game `verify.js` stops after 1,000,000 steps unless it is given `--max`.
- This is a demo for one machine. A live service would keep the secrets in a key store, log every commitment somewhere it cannot edit, and publish the commitment file before accepting bets.

## FAQ

### What is a provably fair generator?

It is the operator's side of provably fair. It creates the secret server seeds and hash chains that decide results, and publishes their SHA-256 hashes before any bet, so the results can be recomputed and checked once the secrets are revealed.

### How long should a server seed be?

32 random bytes, written as 64 hex characters, is the default here and matches the Python `secrets` guidance. The tool refuses anything under 16 bytes. Length only helps when the bytes come from a cryptographic random source.

### How do I verify seeds made with this generator?

Compare SHA-256 of the revealed seed text with the hash you saved, then recompute each bet as HMAC-SHA256 keyed with that text over `clientSeed:nonce:cursor`. The provably-fair-verifier and provably-fair-algorithm repositories do both. For crash rounds, hash the revealed round hash until it reaches the terminator, as crash-game's `verify.js` does. Our guide on [how provably fair works, from commitment to reveal](https://labelgeneraltypify.github.io/provably-fair-guide/how-provably-fair-works/?utm_source=github&utm_medium=readme&utm_campaign=LabelGeneralTypify) walks through the same checks from the player's chair.

### Why is the crash salt chosen after the chain is published?

Without it, an operator could build many chains in private and publish the terminator of the one with the lowest crash points. A salt nobody could know in advance, mixed into every round, makes all candidate chains equally unpredictable.

### Does a provably fair generator remove the house edge?

No. It proves the results were fixed before play and not changed afterwards. The edge sits in the formula, 1% by default for the crash points here, and the expected return stays below the stake.

## License

MIT, see [LICENSE](LICENSE). The values in `tests/fixtures/upstream.json` come from the MIT-licensed provably-fair-verifier, provably-fair-algorithm and crash-game repositories.

Updated 14 December 2026.

18+ only. A result you can verify still costs more than it pays over time, so set a limit before playing anywhere. Free, confidential help is available from [Gambling Therapy](https://gamblingtherapy.org/).
