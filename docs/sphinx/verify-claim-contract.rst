The verify_claim Consumer Contract
==================================

This page is the binding call/return contract of
:func:`scitex_clew.verify_claim` for downstream consumers
(scitex-live-paper, scitex-writer). It is checked against the source of
0.71.0 (``src/scitex_clew/_claim/_verify.py`` and
``src/scitex_clew/_claim/_model.py``).

Motivation: a consumer once integrated against an imagined API —
``against=`` / ``bundle_root=`` keyword arguments, an assumed internal
git checkout, and a top-level ``result["status"]`` / ``verified_at`` —
and mismatched on all four axes. The actual contract follows.


Signature — one positional, no commit argument, no checkout
-----------------------------------------------------------

.. code-block:: python

   import scitex_clew as clew
   result = clew.verify_claim(claim_id_or_location)   # -> dict

- ``claim_id_or_location`` is a ``claim_id``, a ``"paper.tex:L42"``
  location string, or a bare file path (resolves to the first claim on
  that file).
- There is **no** ``against=``, ``bundle_root=``, or commit argument.
- ``project_root="/abs/paper"`` is the one other argument for consumers: it
  selects the project without ``chdir``. The remaining parameters are
  internal caches.
- **verify_claim never checks out a commit.** It re-hashes the claim's
  ``source_file`` on disk, at its *current* state. To verify "as of commit X", the host
  must check out X first, then call ``verify_claim``.
- Side effect: the claim row's ``status`` and ``verified_at`` are
  written back to the database on every resolved verification.


Return shape
------------

An unresolved lookup is the **only** case with a top-level ``status``:

.. code-block:: python

   {"status": "not_found", "message": "No claim found for '...'"}

A resolved claim always has these four top-level keys. More keys appear when
they apply (``chain_status``, ``value_checks``, ``environment_findings``,
``supports``, ``exceptions``, ``external_missing``, ``provenance_gap`` and
others); ignore keys you do not know.

.. list-table::
   :header-rows: 1
   :widths: 20 12 68

   * - Key
     - Type
     - Meaning
   * - ``claim``
     - dict
     - ``Claim.to_dict()``: ``claim_id``, ``file_path``, ``line_number``,
       ``claim_type``, ``claim_value``, ``source_session``,
       ``source_file``, ``source_hash``, ``registered_at``,
       ``verified_at``, ``status``, and more when set
   * - ``source_verified``
     - bool
     - stored ``source_hash`` matches the fresh re-hash of ``source_file``
   * - ``chain_verified``
     - bool
     - upstream ``@stx.session`` provenance chain verifies
   * - ``details``
     - list
     - human-readable notes (hash match/mismatch, chain run counts, errors)

Gotchas:

- ``status`` and ``verified_at`` live inside ``result["claim"]``, never
  at the top level of a resolved result.
- ``result["claim"]["status"]`` is refreshed to this pass's outcome;
  ``result["claim"]["verified_at"]`` is the value as read at resolution
  time (the DB row receives a new timestamp, the returned dict does not).
- ``resolved_status`` / ``color`` / ``display_group`` /
  ``display_color`` are **not** in this return — they are claims.json
  enrichment fields written by
  :func:`scitex_clew.export_claims_json`.


Two status vocabularies
-----------------------

**(a)** ``VerificationStatus`` enum
(``src/scitex_clew/_chain/_types.py``) — for runs, files, chains, and
DAGs: ``VERIFIED``, ``MISMATCH``, ``SUSPECT``, ``FAILED``, ``MISSING``,
``UNKNOWN``.

**(b)** Claim ``status`` strings stored on the claims row:
``registered``, ``verified``, ``suspect``, ``mismatch``, ``missing``,
``unrecorded`` — plus ``not_found`` as a lookup outcome (never stored).

.. list-table::
   :header-rows: 1
   :widths: 55 45

   * - Outcome of ``verify_claim``
     - Claim ``status``
   * - source file gone
     - ``missing``
   * - stored hash differs from current hash
     - ``mismatch``
   * - source saved while the store was unavailable, so no record
     - ``unrecorded``
   * - stated value differs from the source
     - ``mismatch``
   * - value not checked, a read not recorded, or a support fails
     - ``suspect``
   * - hash matches, chain fails
     - ``suspect``
   * - hash matches, chain verifies
     - ``verified``
   * - never verified (initial)
     - ``registered``

**v0.7.0 rename:** the claim status ``partial`` was renamed to
``suspect``. Legacy stored ``"partial"`` rows are normalized to
``"suspect"`` at read time. ``suspect`` now deliberately spans both
vocabularies — one word for "locally valid, upstream not confirmed".

Keep separate: client-side transient UI states (``verifying``,
``error``) are **not** clew statuses, and paper-level badge
vocabularies (e.g. the unified feed's ``badge_state``:
``all_verified`` / ``partial`` / ``failing``) are a separate aggregate
vocabulary.


claims.json enrichment and precedence
-------------------------------------

``export_claims_json()`` adds per claim: ``resolved_status``, ``color``
(bare 6-hex, no ``#``), ``chain_has_exception``, ``chain_has_frozen``,
``display_group``, ``display_color``, ``exception_reasons``.

``resolved_status`` follows the precedence
``mismatch``/``missing`` > ``unsourced`` > ``unrecorded`` > [**verified claims only**: ``exception`` >
``frozen``] > ``suspect`` > ``verified`` > ``registered``. Chain
overrides never promote an unverified claim — no false-green.

``claims.json`` (``schema_version`` ``"1.7"``) also lists the citations apart from
the claims (``citations``, ``citations_count``).

Canonical palette (``_CLAIM_PALETTE``, bare hex):

.. list-table::
   :header-rows: 1
   :widths: 30 25 45

   * - Status
     - Hex
     - Hue
   * - ``verified``
     - ``2da44e``
     - green
   * - ``suspect``
     - ``d29922``
     - amber
   * - ``mismatch``
     - ``cf222e``
     - red
   * - ``missing``
     - ``a40e26``
     - dark red
   * - ``registered``
     - ``6e7781``
     - grey
   * - ``exception``
     - ``8250df``
     - violet
   * - ``frozen``
     - ``0072b2``
     - blue (Okabe-Ito)
   * - ``unsourced``
     - ``b26a00``
     - burnt amber
   * - ``unrecorded``
     - ``fae17d``
     - pale yellow

4-bucket display collapse: ``verified``\ +\ ``frozen`` → **verified**;
``suspect``\ +\ ``registered``\ +\ ``unsourced``\ +\ ``unrecorded`` → **suspect**;
``mismatch``\ +\ ``missing`` → **failed**; ``exception`` →
**exception**. Do not hardcode these tables: read ``palette`` /
``display_palette`` / ``display_groups`` from the exported claims.json.


Database selection precedence
-----------------------------

``scitex_dev.store.host_store()`` resolves the store in two steps:

1. The ``SCITEX_STORE_DSN`` environment variable, if set — an explicit
   override wins outright.
2. Otherwise the per-user local PostgreSQL (``~/.scitex/store/local``)
   over a private UNIX socket, created and started on first connect.

There is deliberately no third step, no remote-host default and no
local-file fallback. clew has
no database file, no ``db_path`` argument anywhere, and no
``SCITEX_CLEW_DB_PATH`` (retired).

Host-side re-verify recipe:

.. code-block:: python

   # HOST owns git: check out the pinned commit, then re-verify.
   subprocess.run(["git", "-C", bundle_root, "checkout", pinned_commit], check=True)
   result = clew.verify_claim(claim_id)
   claim_status = result.get("claim", {}).get("status")   # not result["status"]

.. note::

   A capability this recipe lost. Before the Postgres migration a bundle
   carried its OWN database file, so a host could re-verify a bundle
   produced elsewhere by pointing clew at that file. Provenance now lives
   in the host store and a bundle carries none, so the claims re-verified
   are the ones recorded on the host doing the verifying. The file
   re-hashing above is unaffected.

See also the ``scitex-clew`` skill page
``05_verify-claim-contract.md`` for the same contract in skill form.
