# Trivy Investigation: CVE-2023-49092

## Finding

- **Image:** `tutorcrm:test`
- **uv version:** `0.14.0`
- **Severity:** MEDIUM
- **Package:** `rsa 0.9.10` (fixed in `0.10.0`)
- **Affected binaries:** `uv`, `uvx`

Both binaries contain the same vulnerable Rust dependency.

## Investigation

The vulnerability comes from a transitive dependency through `reqsign`.

Upstream fix proposed: [astral-sh/uv#24229](https://github.com/astral-sh/uv/pull/24229).

## Decision

Temporarily disable Trivy in GitHub Actions until an official uv release includes the fix.

## Resolution

After the fix is released:
1. Update uv in the Dockerfile.
2. Rebuild the image and rerun Trivy.
3. Verify both findings are resolved.
4. Restore the Trivy CI check.

**Status:** Open — awaiting upstream fix.