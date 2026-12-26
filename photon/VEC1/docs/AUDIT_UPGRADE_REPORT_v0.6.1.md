# VEC1 0.6.1 — corpus restoration and cross-platform integrity repair

## Findings

1. **Truncated delivery.** The extracted `VEC1_Design_Photon_v0.6.0_WindowsSafe-r1` directory contained 357 of 7,383 ZIP files. Whole products (`DF_Small`, `DF_Medium`, `DF_Xtra_Large`, `VEC1`) and 794 files of the `DF_Large` payload were absent. Every present file matched the ZIP byte-for-byte, so the archive was authoritative.
2. **Payload and core digests depended on filesystem walk order.** `payload_digest()` hashed `os.walk` order (files before subdirectories) while the pinned inventories used lexical path order. The digest failed even with an intact payload.
3. **Windows process profiles failed.** `multi_process_deterministic` and `multi_process_throughput` called `multiprocessing.get_context("fork")`, which Windows does not provide. Gates F5 and F6 raised `ValueError: cannot find context for 'fork'`.
4. **Missing prerequisites crashed instead of skipping.** The Xtra-Large preflight did not check `make`/`sh`/`sha256sum`; N1 raised `FileNotFoundError` when `make` was absent.
5. **Generated run output was inventoried.** `_runs` and `_scratch` were machine artefacts but were compared as release content by the VEC1 release verifier.

## Applied fixes

- Restored all 7,026 missing files from the release ZIP; all 893 payload files now match `node/PAYLOAD_DIGEST.json`.
- `payload_digest()` sorts by full relative POSIX path and `check_payload()` evaluates the pinned document's own order, so both historical pins reproduce.
- Process execution prefers `fork` and falls back to `spawn`; the core fix is applied to all five containers and the core digest is repinned.
- Preflight reports missing `make`, `sh` or `sha256sum`; `sh()` converts a missing executable into exit 127 with a diagnostic.
- `_runs`, `_scratch`, `__pycache__`, `.build` and `*.pyc` are dynamic exclusions, recorded in the release manifest contract.
- Every container MANIFEST/SHA256SUMS, `fabric/NODES.json` pins, `PACORE_DIGEST.json`, the release inventory and the package checksum file were regenerated from delivered bytes.

## Result

- `DF_Small` 8/8 gates PASS, `DF_Medium` 8/8, `DF_Large` 8/8, `DF_Xtra_Large` 17/17, `DF_Fabric` 13/13 (toolchain-dependent gates SKIP with named reasons on this host).
- VEC1 unit/integration suite: 80/80 PASS.
- Release integrity: all files present, no unexpected file, all checksums match.

## Retained limits

No C toolchain, JDK or network was available here. Native VM builds, the JVM column verifier, physical/cross-machine execution and Windows-native qualification remain unexecuted and unclaimed.
