# Supply-chain review and failure boundaries

Only maintainers should change the workflow, policy, converter lock or publication scripts.
There is no pull_request_target workflow and no automatic execution of rules as code.
Rules are treated as untrusted UTF-8 data, with size, grammar, count and duplicate checks.

## Reviewed external sources

- Official HaGeZi input: `hagezi/dns-blocklists/wildcard/pro.mini-onlydomains.txt`.
  Reviewed bootstrap commit `69abb8a7ca47674d1ca952a556d514eab21dcde3`.
  Original license at that same commit: GPL v3, SHA-256
  `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`.
  Future licenses must match this reviewed hash; changes fail closed.
- Converter: official `MetaCubeX/mihomo` release **v1.19.34**, source commit
  `0455d0d28c4526937380505153e65a843d8612e8`.
  Reviewed `main.go` conversion-mode early return and
  `rules/provider/{mrs_converter,mrs_reader,domain_strategy}.go`:
  the conversion path reads local source, writes the requested output, uses the
  domain strategy and MRS/zstd encoding; domain export combines exact + suffix
  entries into `+.domain`. The provider can otherwise skip invalid input, so
  this project rejects malformed data before conversion and checks every rule
  after conversion rather than trusting exit status alone.
- Compressed executable hashes are copied from the **official GitHub release
  asset API digest** over TLS and committed in `converter.lock.json` before use.
  Both amd64 and arm64 assets are locked. An asset moved/replaced under the same
  version fails hash validation. The binary is not installed on users' devices.
- Actions from the official `actions` organization, with action definitions and
  published tag-to-commit mapping inspected; all execution uses full SHA pins:
  - checkout v4.2.2: `11bd71901bbe5b1630ceea73d27597364c9af683`
  - upload-artifact v4.6.2: `ea165f8d65b6e75b540449e92b4886f43607fa02`
  - download-artifact v4.3.0: `d3f86a106a0bac45b974a628896c90dbdf5c8093`

This is a targeted source/path and provenance review, **not** an exhaustive audit
of every transitive Go/JS dependency, a reproducible-binary comparison, or an
independent signed attestation. GitHub-hosted `ubuntu-24.04` and its Python are
managed runner dependencies and not immutable image digests. No third-party
mirror, unpinned installation script, or package-manager dependency is used.

## Privilege separation

Top-level permissions are empty. Build gets contents:read only. The converter is
run with a small clean environment, no inherited token variables and no config
or service startup. Publish is a fresh job/checkout with contents:write only; it
never executes the converter or source data. It verifies a strict filename
allowlist, hashes, sizes, count, roundtrip marker, exact code commit and repository.
It refuses unknown existing dist files. Only a regular non-force Git push to
refs/heads/dist is permitted by the script. No PAT is needed by Actions.

All inputs from workflow_dispatch arrive through environment variables, never
interpolated into shell source. Reviewed large-change approvals are bound to the
exact upstream commit, source hash, full diff hash, count and explanation. Failed
runs do not overwrite the last good dist commit. See README for the review flow.

## Operational limits

The subscription is public data over HTTPS. SHA256SUMS detects mismatched files,
not a malicious maintainer replacing both files and hashes. The consumer must
validate network reachability; existing caches do not prove an HTTP download.
Daily scheduling is best effort. Retained dist Git history supports source
comparison and rollback. The workflow never removes history by force-pushing.
