# VEC1 0.6.2 — documentation link repair

## Finding

The Xtra-Large workflow index
`DF_Xtra_Large/vm/QUORUM_LCTL_MSSL_2.1.0/vm/wf/r700/input_workflow_series/00_MASTER_INDEX.md`
linked eight sibling documents through stale abbreviations of the form
`05_ENTITY_PERS~a07a0d.md`. The delivered files carry their full names
(`05_ENTITY_PERSISTENCE_AUTHORITY.md`), so every one of those links was dead.

## Applied fix

- Replaced all eight abbreviated link targets with the delivered filenames. No
  prompt text, table row or anchor changed.
- Regenerated `node/PAYLOAD_DIGEST.json`, the container `MANIFEST.json` and
  `SHA256SUMS.txt`, and the package-level release inventory and checksums.

## Result

- All relative Markdown links in the package resolve.
- The Xtra-Large G0.1 checksum, G0.2 inventory and G0.3 payload-digest gates pass.
- `VERIFY_VEC1.sh` passes; the full container VERIFY batteries remain unchanged.
