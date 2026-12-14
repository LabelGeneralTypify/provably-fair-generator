"""Command line interface: `pfgen --help`."""
from __future__ import annotations

import json

import click

from . import __version__, core
from .store import PUBLIC_FILE, Operator, audit

DIR_OPTION = click.option("--dir", "directory", default="pf-state", show_default=True,
                          type=click.Path(file_okay=False), help="Folder with secret.json and commitment.json.")


@click.group()
@click.version_option(__version__, prog_name="pfgen")
def main() -> None:
    """Generate server seeds, SHA-256 hash chains and commitment files."""


@main.command()
@click.option("--bytes", "nbytes", default=core.DEFAULT_SEED_BYTES, show_default=True,
              help="Random bytes in the seed (at least 16).")
@click.option("--json", "as_json", is_flag=True, help="Print JSON instead of text.")
def seed(nbytes: int, as_json: bool) -> None:
    """Print a new server seed and its SHA-256 commitment."""
    try:
        s = core.new_server_seed(nbytes)
    except ValueError as e:
        raise click.UsageError(str(e))
    h = core.commitment(s)
    if as_json:
        click.echo(json.dumps({"serverSeed": s, "serverSeedHash": h}, indent=2))
    else:
        click.echo(f"server seed  {s}")
        click.echo(f"commitment   {h}")


@main.command()
@click.option("--rounds", type=int, required=True, help="Number of rounds the chain covers.")
@click.option("--secret", default=None, help="Chain secret. Leave out for a random one; set it only for demos.")
@click.option("--salt", default=None, help="Public salt. With it, crash points are printed too.")
@click.option("--edge-bp", default=100, show_default=True, help="House edge in basis points for crash points.")
@click.option("--show", default=5, show_default=True, help="How many of the first rounds to print.")
def chain(rounds: int, secret: str | None, salt: str | None, edge_bp: int, show: int) -> None:
    """Build a SHA-256 hash chain and print its terminator and first rounds."""
    random_secret = secret is None
    secret = secret or core.new_chain_secret()
    try:
        links = core.build_chain(secret, rounds)
    except ValueError as e:
        raise click.UsageError(str(e))
    if random_secret:
        click.echo(f"secret      {secret}   (keep private)")
    click.echo(f"terminator  {links[rounds]}")
    if salt is not None:
        click.echo(f"salt        {salt}")
    for n in range(1, min(show, rounds) + 1):
        h = links[rounds - n]
        crash = f"{core.format_x(core.crash_hundredths(h, salt, edge_bp)):>9}  " if salt is not None else ""
        click.echo(f"round {n:<5} {crash}{h}")


@main.command()
@DIR_OPTION
@click.option("--rounds", type=int, default=10000, show_default=True, help="Chain length.")
@click.option("--edge-bp", default=100, show_default=True, help="House edge for crash rounds, in basis points.")
@click.option("--seed-bytes", default=core.DEFAULT_SEED_BYTES, show_default=True)
def init(directory: str, rounds: int, edge_bp: int, seed_bytes: int) -> None:
    """Create secret.json and commitment.json: first server seed and a hash chain."""
    try:
        op = Operator.init(directory, rounds, edge_bp=edge_bp, seed_bytes=seed_bytes)
    except (FileExistsError, ValueError) as e:
        raise click.UsageError(str(e))
    pub = op.public
    click.echo(f"wrote        {op.secret_path} (private, mode 600)")
    click.echo(f"wrote        {op.public_path} (publish this)")
    click.echo(f"seed hash    {pub['seeds']['active']['serverSeedHash']}")
    click.echo(f"terminator   {pub['chain']['terminator']}")
    click.echo(f"rounds       {pub['chain']['rounds']}")
    click.echo("next         publish commitment.json, then run: pfgen salt --dir " + directory + " <salt>")


@main.command()
@DIR_OPTION
@click.argument("salt")
def salt(directory: str, salt: str) -> None:
    """Record the public salt, chosen after the terminator was published."""
    op = Operator.load(directory)
    try:
        op.set_salt(salt)
    except (RuntimeError, ValueError) as e:
        raise click.UsageError(str(e))
    click.echo(f"salt         {salt}")
    click.echo(f"set at       {op.public['chain']['saltSetAt']}")


@main.command("round")
@DIR_OPTION
@click.argument("n", type=int)
def round_cmd(directory: str, n: int) -> None:
    """Print the hash (and crash point, once salted) of round N. Operator side."""
    op = Operator.load(directory)
    try:
        r = op.round(n)
    except ValueError as e:
        raise click.UsageError(str(e))
    click.echo(f"round        {r['round']}")
    click.echo(f"hash         {r['hash']}")
    if "crash" in r:
        click.echo(f"crash        {core.format_x(r['crash'])}")
    else:
        click.echo("crash        set the salt first")


@main.command()
@DIR_OPTION
@click.option("--client-seed", required=True, help="Client seed that was paired with the active server seed.")
@click.option("--last-nonce", type=int, required=True, help="Nonce of the last bet played on it, -1 if none.")
def rotate(directory: str, client_seed: str, last_nonce: int) -> None:
    """Reveal the active server seed and commit to the next one."""
    op = Operator.load(directory)
    try:
        session, path = op.rotate(client_seed, last_nonce)
    except (RuntimeError, ValueError) as e:
        raise click.UsageError(str(e))
    click.echo(f"revealed     {session['serverSeed']}")
    click.echo(f"its hash     {session['serverSeedHash']}")
    click.echo(f"nonces       {session['nonceFrom']} to {session['nonceTo']}")
    click.echo(f"session file {path}")
    click.echo(f"next hash    {op.public['seeds']['active']['serverSeedHash']}")


@main.command()
@click.argument("public_file", type=click.Path(exists=True, dir_okay=False), default=PUBLIC_FILE)
@click.option("--round-hash", default=None, help="A revealed round hash to place on the chain.")
def check(public_file: str, round_hash: str | None) -> None:
    """Re-check a published commitment.json: revealed seeds and, optionally, a round hash."""
    with open(public_file, encoding="utf-8") as f:
        public = json.load(f)
    rows = audit(public, round_hash)
    if not rows:
        click.echo("nothing revealed yet")
    for name, ok, detail in rows:
        click.echo(f"{name:<8} {'OK  ' if ok else 'FAIL'} {detail}")
    if not all(ok for _, ok, _ in rows):
        raise SystemExit(1)
