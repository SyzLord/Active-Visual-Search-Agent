# Active Visual Search Agent

[简体中文](README.zh-CN.md)

**Budget-aware active visual search for document evidence.** AVSA takes PDFs or
scans, chooses what to read under a global pixel cap, and returns an answer with
source-page coordinates. If two pages show different values for the same audited
field, AVSA returns `status: "conflict"` and `answer: null` and retains both
citations.

```mermaid
flowchart TD
    A["PDF or scan"] --> B["Route and crop"]
    B --> C["Pixel Ledger"]
    C --> D["OCR or OpenAI-compatible VLM"]
    D --> E["Project evidence to source coordinates"]
    E --> F["Cross-page conflict audit"]
    F --> G["Answer or abstention with evidence"]
```

The ledger counts the actual crop width × height for each read attempt and stores
the page, source box and input SHA-256. VLM reads also record latency, HTTP status
and available token usage. A timeout or HTTP error still consumes that attempt's
pixels. Missing provider token counts appear as `null`. A failed audited read
can leave the result unresolved or require review. For image-only documents,
conflict coverage is limited to the observed regions.

## Install and test

Use Python 3.11 or later. `avsa` is the single CLI for `query`, `serve`, `batch`
and `benchmark`. `python -m avsa` invokes the same CLI.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\avsa.exe --help
```

**Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/avsa --help
```

For an already provisioned environment, the editable install also supports
`python -m pip install --no-index --no-deps --no-build-isolation -e .`. Tests use
local fixtures and a loopback mock server for VLM calls. They require neither
an API key, an external VLM service, nor a Node.js OCR installation.

## Run a query

For the default compatibility OCR, see the
[archived OCR setup](archive/studies/README.md). The following examples return
an audited conflict and then resolve it by scoping the field to the second page.

```sh
avsa query --example conflict
avsa query --example scoped-conflict
avsa batch run examples/batch/quickstart.json --state local-run/quickstart.sqlite
avsa serve
```

The batch command uses SQLite for transactional checkpoints. Rerun the same
manifest with the same state path to resume interrupted work. The receipt-stamp
policies live in the independent [stamp plugin](avsa/plugins/stamp.py).

To use a compatible local VLM, set `AVSA_VLM_BASE_URL` to the server's base URL
and `AVSA_VLM_MODEL` to its served model name. An endpoint that requires
authentication can use `AVSA_VLM_API_KEY`. For example, with a server already
running on loopback:

```powershell
$env:AVSA_VLM_BASE_URL = "http://127.0.0.1:8000/v1"
$env:AVSA_VLM_MODEL = "your-local-model"
avsa query --reader vlm --example conflict
```

## Frozen benchmarks

These are historical results from the pinned baseline. Original inputs, results,
SQLite state and experiment scripts can be restored and checked byte for byte
using the [archive manifest and restoration guide](archive/studies/README.md).
The VLM tests above validate the interface, accounting and conflict behavior.
The `vlm-hybrid` live result is pending a local GPU run.

| Historical dataset or acceptance case | Configuration | Recorded result |
| --- | --- | --- |
| Independent rasterized documents, 29 tasks | 1.6M pixels, audited vs scan-audit | 6/29 → 16/29 strict pass |
| Same 29 tasks | 2.6M pixels, audited vs scan-audit | 21/29 → 20/29 strict pass |
| Synthetic two-page conflict cases | Cross-page audit vs baseline | 12/12 vs 4/12 |
| SQLite crash acceptance | Forced process termination | Committed result SHA-256 preserved and interrupted work retried |

| New benchmark strategy | Live strict pass rate | Pixels used | Latency |
| --- | --- | --- | --- |
| `vlm-hybrid` | | | |
