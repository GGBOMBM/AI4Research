# PDF parser sandbox

Optional parser image used when `AGENT_PARSER_SANDBOX_ENABLED=true`.

Build:

```powershell
docker build -t ai4research-pdf-parser:local agent/parser
```

At runtime the Agent starts one temporary container per PDF by default:

- stdin: PDF bytes; stdout: extracted text
- `--network none`
- `--read-only` root filesystem with a small `tmpfs` at `/tmp`
- `--cap-drop ALL`, `no-new-privileges`, non-root UID/GID `65534:65534`
- memory and PID limits
- `ai4r.user_id` and `ai4r.task_id` labels

With `AGENT_PARSER_POOL_ENABLED=true`, the Agent keeps one container per user
alive and reuses it. In that mode `PARSER_PROTOCOL=frames` uses a binary
length-prefixed request/response protocol over stdin/stdout; the container is
labeled with the user id and `ai4r.parser_pool=per_user`. It is removed on EOF
when the Agent shuts down or after the configured idle timeout. The container
pool falls back to the one-shot path if a pooled container cannot be used.

The image contains Python 3.12 Alpine, pypdf, Poppler, Tesseract and English
OCR data. The pypdf wheel is vendored under `wheels/` so build does not need
PyPI access. OCR runs only when `AGENT_OCR_ENABLED=true` is forwarded as
`PARSER_OCR_ENABLED=1`; the Agent passes the OCR languages, page count, DPI and
timeout into the container. Only English Tesseract data is installed by
default; add the required `tesseract-ocr-data-*` packages to the image for
other languages. GROBID remains a separate shared structured-parsing service.
