# Frozen baseline

The baseline inventory records the exact paths, Git object IDs, file modes, byte
counts and SHA-256 digests of commit
[`ffd67b5`](https://github.com/SyzLord/Active-Visual-Search-Agent/tree/ffd67b52b9ea3a2c16398ff2194f744a22727aad).
All original experiment files, SQLite databases, inputs and scripts are available
at that revision. Historical scores and recordings retain their original contents.

From a clone containing the commit, restore the original directory layout offline.

```sh
python tools/fetch_archive_assets.py
python tools/fetch_archive_assets.py --check
```

For a partial restore or a shallow checkout, pass `--select` or provide the
[official baseline ZIP](https://github.com/SyzLord/Active-Visual-Search-Agent/archive/ffd67b52b9ea3a2c16398ff2194f744a22727aad.zip)
with `--source`. The script verifies every selected member before publishing
the restored directory. The default destination is `archive/studies/materialized`.

For live compatibility OCR, point `AVSA_TESSERACT_MODEL` at the archived
`outputs/document-evidence-agent-v3.2/data/ocr/eng.traineddata` if it is outside
the default restored layout. Provide Tesseract.js 7 and its core via `NODE_PATH`.
Installation, core tests, the SQLite acceptance test and offline replay require
neither Node.js nor the model.
