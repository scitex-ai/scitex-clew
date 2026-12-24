"""Clew claims on a SciTeX host: the Web API and MCP tools, declared once.

Published under the ``scitex.apis`` entry point as ``clew``; any SciTeX host
serves it at ``/api/v1/clew/`` through ``scitex_sdk.app.api_serve`` and lists
the same operations as MCP tools ``clew_<resource>_<verb>``. The host never
imports Clew: it hands each call an authorized project
(``scitex_sdk.host.ProjectAccess``) and that project's private store
(``scitex_sdk.host.store_access``), and Clew does the rest in a separate
process (:mod:`scitex_clew._django.services.project_store`).

==================  ===============================================  ===================
operation           REST                                             scope
==================  ===============================================  ===================
clew_claims_list    GET  /api/v1/clew/claims?project=                clew:claims:read
clew_claims_get     GET  /api/v1/clew/claims/{claim_id}?project=     clew:claims:read
clew_claims_create  POST /api/v1/clew/claims                         clew:claims:write
clew_claims_validate  POST /api/v1/clew/claims/validate                 clew:claims:write
==================  ===============================================  ===================

``create`` registers a claim against files already in the project.
``validate`` (Clew's verify) re-checks every matching claim (strict by default), stores each
outcome, and answers per claim with Clew's outcome and code plus the
provider-neutral ``state`` Live Paper shows (``supported``,
``not_supported``, ``not_checkable``, ``no_evidence_graph``), and ``facts``:
``value`` (matches / differs / not checked), ``record`` (found / none known) and
one ``sentence`` saying what holds and what to do. Every path is
project-relative; a path or link that resolves outside the project is refused.
"""

from __future__ import annotations

try:
    from scitex_sdk.app.api_ops import ApiOperation, build_plugin
    from scitex_sdk.app.api_plugin import ApiError, ApiField
except ImportError as exc:  # the host side needs the [gui] extra
    raise ImportError('The Clew Web API needs: pip install "scitex-clew[gui]"') from exc

CLAIM_TYPES = ("statistic", "figure", "table", "text", "value")

NO_CLAIM = ApiError("clew.claim_not_found", 404, "No such claim in this project")
UNAVAILABLE = ApiError(
    "clew.store_unavailable",
    503,
    "The project's Clew records are not available yet; retry later",
)
OUTSIDE = ApiError(
    "clew.path_outside_project",
    422,
    "A recorded or requested path resolves outside the project",
)
INVALID = ApiError("clew.invalid_claim", 400, "The claim is invalid")

OPERATIONS = (
    ApiOperation(
        "clew",
        "claims",
        "list",
        "scitex_clew._rest._handlers:list_claims",
        summary=(
            "Claims registered in the project, each with its value, source "
            "and last verification status"
        ),
        params=(
            ApiField(
                "file_path", "string", False, "Only claims in this manuscript file"
            ),
            ApiField(
                "claim_type",
                "string",
                False,
                "Only claims of this type",
                enum=("statistic", "figure", "table", "text", "value"),
            ),
            ApiField(
                "status",
                "string",
                False,
                "Only claims in this stored status, e.g. verified, mismatch",
            ),
        ),
        project_scoped=True,
        paginated=True,
        default_limit=50,
        max_limit=200,
        errors=(UNAVAILABLE,),
    ),
    ApiOperation(
        "clew",
        "claims",
        "get",
        "scitex_clew._rest._handlers:get_claim",
        summary="One claim with its value, source, hash and stored status",
        project_scoped=True,
        errors=(NO_CLAIM, UNAVAILABLE),
    ),
    ApiOperation(
        "clew",
        "claims",
        "create",
        "scitex_clew._rest._handlers:create_claim",
        summary=(
            "Register a claim: a manuscript assertion linked to the file or "
            "recorded session that produced it"
        ),
        params=(
            ApiField(
                "file_path",
                "string",
                True,
                "Manuscript file the claim appears in (project-relative)",
            ),
            ApiField(
                "claim_type",
                "string",
                True,
                "Claim type",
                enum=("statistic", "figure", "table", "text", "value"),
            ),
            ApiField(
                "claim_id",
                "string",
                False,
                "Stable id; registering the same id again replaces the claim",
            ),
            ApiField("line_number", "integer", False, "Line in the manuscript"),
            ApiField("claim_value", "string", False, 'Stated value, e.g. "p = 0.003"'),
            ApiField("value", "number", False, "Stated value as a number"),
            ApiField(
                "source_file",
                "string",
                False,
                "File that produced the value (project-relative)",
            ),
            ApiField(
                "source_session", "string", False, "Recorded session that produced it"
            ),
            ApiField(
                "source_keys",
                "object",
                False,
                'Where the value sits in source_file, e.g. {"pointer": "/auc"}',
            ),
            ApiField(
                "tolerance",
                "object",
                False,
                'Allowed difference: {"abs_tol", "rel_tol"}',
            ),
            ApiField(
                "supports",
                "array",
                False,
                'Claims or files it rests on: claim ids, "cite:<key>", "file:<path>"',
            ),
            ApiField("metadata", "object", False, "Free-form data stored with it"),
        ),
        project_scoped=True,
        errors=(INVALID, OUTSIDE, UNAVAILABLE),
    ),
    ApiOperation(
        "clew",
        "claims",
        "validate",
        "scitex_clew._rest._handlers:verify_claims",
        summary=(
            "Re-check the project's claims against their sources and recorded "
            "runs; answers each claim's outcome and state"
        ),
        params=(
            ApiField(
                "file_path", "string", False, "Only claims in this manuscript file"
            ),
            ApiField(
                "claim_type",
                "string",
                False,
                "Only claims of this type",
                enum=("statistic", "figure", "table", "text", "value"),
            ),
            ApiField(
                "strict",
                "boolean",
                False,
                "Also require that a recorded run made the claim's file "
                "(default true). A file that was not written in a recorded run "
                "then ends as NO_LINEAGE with severity error, also when the "
                "value is right: read facts.value and facts.record, or send "
                "false to check the value and the file only",
            ),
        ),
        item=False,
        project_scoped=True,
        compute_cost="standard",
        errors=(OUTSIDE, UNAVAILABLE),
    ),
)

PLUGIN = build_plugin("clew", "SciTeX Clew API", "1", OPERATIONS)

__all__ = ["CLAIM_TYPES", "OPERATIONS", "PLUGIN"]

# EOF
