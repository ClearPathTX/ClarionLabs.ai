"""Application-wide constants (Epic 12 Phase 2 pre-work).

Central home for the literal `INTERNAL_ORG_ID` used to identify the
ClearPath Solutions / internal organization throughout the codebase.

Historically this UUID was duplicated as a hardcoded string in dozens
of places — model server_default strings, registry sentinel values,
migration backfill clauses, etc. Most of the model `server_default`
literals are preserved as-is (changing them touches no production
schema, just future model definitions), but any new Python code that
needs to reference the internal org's identity should import the
constant from here.

If the internal org ID ever changes, this file is the canonical
single-source — the model server_defaults would still bake the old
value into any newly-generated DDL, but for new code, callers,
migrations, and registry lookups, the constant here governs.
"""

INTERNAL_ORG_ID: str = "00000000-0000-4000-a000-000000000001"
