#!/usr/bin/env python3
"""`clew bundle {keygen,export,verify,rerun}` — the evidence exchange format.

See :mod:`scitex_clew._exchange`. ``verify`` and ``rerun`` are store-free:
they read only the bundle file and the checkout. Which checkout is decided by
:mod:`scitex_clew._exchange._root` (the bundle's own project, which must agree
with the working directory's) and is printed by every verb; an ambiguous
choice is a usage error (exit 2), never a guess. ``rerun`` EXECUTES the
project's code — run it inside an isolated container.

Exit codes: ``0`` = ok; ``1`` = the bundle did not verify / reproduce (the
JSON output says why); ``10`` = it holds nothing to check or run; ``2`` = usage error; ``30`` (CITATION_ABSENT) =
``rerun --strict`` only: it reproduced, but a cited reference is absent.
"""

from __future__ import annotations

import json as _json
import sys
from pathlib import Path

import click
from scitex_dev.ecosystem import CliHelp, Example, SpecCommand, SpecGroup

from ._exit_codes import UNVERIFIED

_NO_RUN = (
    "the bundle holds no run; export it from the project whose store holds the runs"
)
_ROOT_OPTION = click.option(
    "--project-root",
    "project_root",
    default=None,
    type=click.Path(file_okay=False, exists=True),
    help=(
        "The project checkout (its root directory). Default: the bundle's own "
        "project (<root>/.scitex/clew/..., else its git work tree), which must "
        "be the working directory's project; if they differ the command fails "
        "rather than guess."
    ),
)
_JSON_OPTION = click.option(
    "--json", "as_json", is_flag=True, help="Emit JSON (also accepted at top level)."
)
_YES_OPTION = click.option(
    "-y",
    "--yes",
    "yes",
    is_flag=True,
    help="Confirmation flag retained for §2 audit-cli compliance (never prompts).",
)


def _json_mode(ctx: click.Context, as_json: bool) -> bool:
    while ctx is not None:
        if ctx.obj and ctx.obj.get("json"):
            return True
        ctx = ctx.parent
    return as_json


def _echo_json(payload) -> None:
    click.echo(_json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _resolve_root(bundle_path, project_root) -> dict:
    """The tree to check / export, or a usage error (exit 2) when ambiguous."""
    from .._exchange import ProjectRootAmbiguous, resolve_bundle_root

    try:
        return resolve_bundle_root(bundle_path, project_root)
    except ProjectRootAmbiguous as exc:
        raise click.UsageError(str(exc)) from exc
    except ValueError as exc:
        raise click.BadParameter(str(exc), param_hint="--project-root") from exc


def _root_line(where: dict) -> str:
    """``project root: <path> (<rule>)`` — printed by every bundle verb."""
    line = f"project root: {where['project_root']} ({where['project_root_source']})"
    home = where.get("bundle_home")
    if home and home != where["project_root"]:
        line += f"; NOTE the bundle itself lives in {home}"
    return line


@click.group(
    "bundle",
    cls=SpecGroup,
    help_spec=CliHelp(
        summary="Portable, signed evidence bundle: export, verify, rerun without a store.",
        examples=(
            Example("{prog} bundle export --sign-key ~/.scitex/clew/bundle.key"),
            Example("{prog} bundle verify .scitex/clew/evidence-bundle.json --json"),
            Example("{prog} bundle rerun .scitex/clew/evidence-bundle.json --json"),
        ),
    ),
)
def bundle() -> None:
    """Portable, signed evidence bundle (scitex-clew.evidence-bundle 1.0.0)."""


@bundle.command(
    "keygen",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Write a new Ed25519 private key file (mode 0600) for signing bundles.",
        examples=(Example("{prog} bundle keygen --out ~/.scitex/clew/bundle.key"),),
    ),
)
@click.option("--out", "out", required=True, type=click.Path(dir_okay=False),
              help="Private key path to create (never overwritten).")  # fmt: skip
@click.option("--dry-run", "dry_run", is_flag=True, help="Show what would be written.")
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def keygen(ctx, out: str, dry_run: bool, yes: bool, as_json: bool) -> None:
    """Generate an Ed25519 signing key; print its key_id and public key."""
    del yes
    import base64

    from .._exchange._signing import SigningUnavailable, generate_private_key_file

    path = Path(out).expanduser().resolve()
    if path.exists():
        raise click.ClickException(
            f"{path} already exists; refusing to overwrite a key (bundles "
            "signed with it would no longer be re-signable). Choose another --out."
        )
    if dry_run:
        payload = {"dry_run": True, "out": str(path), "alg": "ed25519"}
        _echo_json(payload) if _json_mode(ctx, as_json) else click.echo(
            f"DRY RUN — would write an Ed25519 private key (0600) to {path}"
        )
        return
    try:
        signer = generate_private_key_file(path)
    except SigningUnavailable as exc:
        raise click.ClickException(str(exc)) from exc
    payload = {
        "path": str(path),
        "alg": signer.alg,
        "key_id": signer.key_id,
        "public_key": base64.b64encode(signer.public_key).decode("ascii"),
    }
    if _json_mode(ctx, as_json):
        _echo_json(payload)
    else:
        click.echo(f"[KEY] {payload['alg']} key_id={payload['key_id']} -> {path}")
        click.echo(f"public_key={payload['public_key']}")
        click.echo("Keep the private key OFF the repository tree.")


@bundle.command(
    "export",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Build this project's evidence bundle from the store.",
        examples=(
            Example("{prog} bundle export"),
            Example("{prog} bundle export --sign-key ~/.scitex/clew/bundle.key --json"),
            Example("{prog} bundle export --out - --dry-run"),
        ),
    ),
)
@_ROOT_OPTION
@click.option("--out", "out", default=None,
              help="Bundle path (default <root>/.scitex/clew/evidence-bundle.json; '-' = stdout).")  # fmt: skip
@click.option("--sign-key", "sign_key", default=None, type=click.Path(exists=True, dir_okay=False),
              help="Ed25519 private key file (from `clew bundle keygen`) to sign with.")  # fmt: skip
@click.option("--all-runs", "all_runs", is_flag=True,
              help="Export every recorded run, not only those that produced the files on disk.")  # fmt: skip
@click.option(
    "--include-source-references",
    is_flag=True,
    help="Include project-relative source evidence paths and selectors for explicit sharing.",
)
@click.option(
    "--dry-run",
    "dry_run",
    is_flag=True,
    help="Show what would be written; write nothing.",
)
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def export(
    ctx, project_root, out, sign_key, all_runs, include_source_references, dry_run, yes, as_json
) -> None:
    """Export this project's runs and claims as a portable evidence bundle."""
    del yes
    from .._exchange import (
        BUNDLE_SCHEMA,
        BUNDLE_SCHEMA_VERSION,
        build_bundle,
        default_bundle_path,
        sign_document,
        write_bundle,
    )
    from .._exchange._signing import SigningUnavailable, load_signer

    json_mode = _json_mode(ctx, as_json)
    if out not in (None, "-"):
        where = _resolve_root(out, project_root)
    elif project_root is not None:
        where = {"project_root": str(Path(project_root).resolve()),
                 "project_root_source": "argument", "bundle_home": None}  # fmt: skip
    else:
        from .._core._project_root import resolve_project_root

        try:
            found = resolve_project_root(None)
        except ValueError as exc:
            raise click.UsageError(str(exc)) from exc
        where = {"project_root": found["project_root"],
                 "project_root_source": found["project_root_source"],
                 "bundle_home": None}  # fmt: skip
    root = Path(where["project_root"])
    target = None if out == "-" else Path(out or default_bundle_path(root)).resolve()
    if dry_run:
        payload = {"dry_run": True, "project_root": str(root),
                   "project_root_source": where["project_root_source"],
                   "out": str(target) if target else "-", "signed": bool(sign_key),
                   "schema": BUNDLE_SCHEMA, "schema_version": BUNDLE_SCHEMA_VERSION}  # fmt: skip
        if include_source_references:
            payload["include_source_references"] = True
        _echo_json(payload) if json_mode else click.echo(
            f"DRY RUN — would write {BUNDLE_SCHEMA} {BUNDLE_SCHEMA_VERSION} -> "
            f"{payload['out']}\n  {_root_line(where)}"
        )
        return
    try:
        signer = load_signer(sign_key) if sign_key else None
    except (SigningUnavailable, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc
    document = build_bundle(
        root, all_runs=all_runs, include_source_references=include_source_references
    )
    if signer is not None:
        document = sign_document(document, signer)
    if target is None:
        click.echo(_json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False))
        click.echo(f"clew bundle export: {_root_line(where)}", err=True)
        return
    write_bundle(document, target)
    payload = {
        "path": str(target),
        "project_root": str(root),
        "project_root_source": where["project_root_source"],
        "runs": len(document["runs"]),
        "claims": len(document["claims"]),
        "signed": "signature" in document,
        "key_id": (document.get("signature") or {}).get("key_id"),
    }
    if json_mode:
        _echo_json(payload)
    else:
        sig = f", signed by {payload['key_id']}" if payload["signed"] else ", unsigned"
        click.echo(
            f"[EXPORTED] {payload['runs']} run(s), {payload['claims']} claim(s){sig} -> {target}"
        )
        click.echo(f"  {_root_line(where)}")


@bundle.command(
    "verify",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Check a bundle's schema, signature and file hashes against a project tree.",
        examples=(
            Example("{prog} bundle verify .scitex/clew/evidence-bundle.json --json"),
            Example(
                "{prog} bundle verify bundle.json --project-root repo --expect-key-id 0123456789abcdef"
            ),
        ),
    ),
)
@click.argument("path", type=click.Path(dir_okay=False))
@_ROOT_OPTION
@click.option("--expect-key-id", "expect_key_id", default=None,
              help="Require a signature by this key id (16 hex).")  # fmt: skip
@click.option("--allow-missing", "allow_missing", is_flag=True,
              help="Report recorded files absent from the checkout as warnings, not failures.")  # fmt: skip
@_JSON_OPTION
@click.pass_context
def verify(ctx, path, project_root, expect_key_id, allow_missing, as_json) -> None:
    """Verify an evidence bundle (store-free).

    Exit 0: it checks out. 1: it has findings. 10: it records no file to check.
    """
    from .._exchange import verify_bundle

    where = _resolve_root(path, project_root)
    result = verify_bundle(path, where["project_root"], expected_key_id=expect_key_id,
                           allow_missing=allow_missing)  # fmt: skip
    result["project_root_source"] = where["project_root_source"]
    result["bundle_home"] = where["bundle_home"]
    empty = result["ok"] and not result["files"]["checked"]
    result["message"] = f"nothing was checked: {_NO_RUN}" if empty else None
    if _json_mode(ctx, as_json):
        _echo_json(result)
    else:
        files = result["files"]
        sig = result["signature"] or {}
        verdict = "NOTHING WAS CHECKED" if empty else "OK" if result["ok"] else "FAIL"
        click.echo(f"[{verdict}] {path}")
        click.echo(f"  {_root_line(where)}")
        click.echo(f"  schema: {'valid' if result['schema_valid'] else 'INVALID'}")
        click.echo(f"  signature: {sig.get('reason', 'n/a')}")
        click.echo(f"  files: {files['matched']}/{files['checked']} match, "
                   f"{len(files['mismatched'])} differ, {len(files['missing'])} missing")  # fmt: skip
        for finding in result["findings"]:
            click.echo(f"  - {finding['code']}: {finding['message']}")
        if empty:
            click.echo(result["message"], err=True)
    sys.exit(UNVERIFIED if empty else 0 if result["ok"] else 1)


@bundle.command(
    "rerun",
    cls=SpecCommand,
    help_spec=CliHelp(
        summary="Re-execute a bundle's runs in a temp copy; compare outputs and claims.",
        description=(
            (
                "EXECUTES THE PROJECT'S CODE: run it only inside an isolated container. "
                "The project root is copied, never written; no store is reachable from the runs. "
                "Every cited DOI in the bundle is looked up again (present / absent / "
                "unavailable / exception / no_doi). Without --strict that is only "
                "reported; with --strict an absent citation exits 30 "
                "(CITATION_ABSENT; tune with verify.severity.citation_absent)."
            ),
        ),
        examples=(
            Example("{prog} bundle rerun .scitex/clew/evidence-bundle.json --json"),
            Example(
                "{prog} bundle rerun bundle.json --project-root repo --timeout 1800 --out report.json"
            ),
            Example("{prog} bundle rerun bundle.json --dry-run"),
            Example("{prog} bundle rerun bundle.json --resolver crossref-local"),
            Example("{prog} bundle rerun bundle.json --no-recheck-citations"),
            Example("{prog} bundle rerun bundle.json --strict --json"),
        ),
    ),
)
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@_ROOT_OPTION
@click.option("--timeout", "timeout", default=600.0, show_default=True, type=float,
              help="Seconds allowed per run.")  # fmt: skip
@click.option("--python", "python", default=None,
              help="Interpreter for the runs (default: the one running clew).")  # fmt: skip
@click.option("--out", "out", default=None, type=click.Path(dir_okay=False),
              help="Also write the rerun report to this file.")  # fmt: skip
@click.option("--work-dir", "work_dir", default=None, type=click.Path(file_okay=False),
              help="Replay into this directory (absent or empty) and KEEP it, so the "
                   "replayed files can be hashed afterwards (default: a temp dir, removed).")  # fmt: skip
@click.option("--recheck-citations/--no-recheck-citations", "recheck", default=True,
              show_default=True,
              help="Look every cited DOI up again: is the cited work still there?")  # fmt: skip
@click.option("--resolver", "resolver", default=None,
              help="DOI resolver for the re-check: auto | offline | crossref-local,"
                   "openalex-local,crossref,pubmed,datacite | <snapshot>.json (default: "
                   "$SCITEX_CLEW_CITATION_RESOLVER, else auto).")  # fmt: skip
@click.option("--strict", "strict", is_flag=True,
              help="Fail (exit 30, CITATION_ABSENT) when a cited reference is absent: the "
                   "resolver answered but the record is gone, moved to another DOI or "
                   "changed. 'unavailable' (resolver unreachable) never fails: it is not "
                   "evidence of absence; 'exception' and 'no_doi' never fail either. "
                   "Lower it per project with verify.severity.citation_absent.")  # fmt: skip
@click.option(
    "--dry-run",
    "dry_run",
    is_flag=True,
    help="List the runs that would be executed; execute nothing.",
)
@_YES_OPTION
@_JSON_OPTION
@click.pass_context
def rerun(
    ctx, path, project_root, timeout, python, out, work_dir, recheck, resolver,
    strict, dry_run, yes, as_json,
) -> None:  # fmt: skip
    """Re-run an evidence bundle's runs and recompute its claims.

    Exit 0: all reproduce (and, with --strict, no cited reference is absent).
    1: something did not. 10: the bundle holds no run. 30: --strict and a cited
    reference is absent.
    """
    del yes
    from .._exchange import load_bundle, rerun_bundle
    from .._exchange._citations import citation_line
    from .._exchange._rerun import topological_runs

    json_mode = _json_mode(ctx, as_json)
    where = _resolve_root(path, project_root)
    if dry_run:
        doc, _raw = load_bundle(path)
        runs = [r for r in doc.get("runs") or [] if isinstance(r, dict)]
        plan = [{"run_id": r["run_id"], "cwd": r.get("cwd"), "argv": r.get("argv")}
                for r in topological_runs(runs, doc.get("edges") or [])]  # fmt: skip
        payload = {
            "dry_run": True,
            "project_root": where["project_root"],
            "project_root_source": where["project_root_source"],
            "runs": plan,
            "claims": len(doc.get("claims") or []),
            "citations": len(doc.get("citations") or []),
            "recheck_citations": recheck,
            "strict": strict,
        }
        if json_mode:
            _echo_json(payload)
        else:
            click.echo(f"DRY RUN — {_root_line(where)}")
            for step in plan:
                click.echo(
                    f"DRY RUN — {step['run_id']}: (cd {step['cwd']}) python {' '.join(step['argv'] or [])}"
                )
        return
    try:
        report = rerun_bundle(
            path,
            where["project_root"],
            timeout=timeout,
            python=python,
            work_dir=work_dir,
            recheck_citations=recheck,
            resolver=resolver,
            strict=strict,
        )
    except FileExistsError as exc:
        raise click.UsageError(str(exc)) from exc
    nothing = report["exit_code"] == UNVERIFIED
    report["message"] = f"nothing was run: {_NO_RUN}" if nothing else None
    if out:
        Path(out).write_text(
            _json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    if json_mode:
        # The report's schema (rerun-report 1.x) has no root field: name the
        # replayed tree on stderr so it is never left implicit.
        click.echo(f"clew bundle rerun: {_root_line(where)}", err=True)
        _echo_json(report)
    else:
        name = report["exit_name"]
        status = {
            "OK": "REPRODUCED",
            "NOT_REPRODUCED": "NOT REPRODUCED",
            "UNVERIFIED": "NOTHING WAS RUN",
        }.get(name, f"REPRODUCED, {name} under --strict")
        click.echo(f"[{status}] {path}")
        click.echo(f"  {_root_line(where)}")
        for run in report["runs"]:
            click.echo(f"  run {run['run_id']}: {run['status']}"
                       + (f" ({run['reason']})" if run.get("reason") else ""))  # fmt: skip
        for claim in report["claims"]:
            click.echo(f"  claim {claim['claim_id']}: {claim['status']}")
        click.echo(f"  {citation_line(report)}")
        if nothing:
            click.echo(report["message"], err=True)
    sys.exit(report["exit_code"])


# EOF
