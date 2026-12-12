# Technical architecture

**Status:** Single-channel viewer and optional detection prototype implemented. Later modules are proposals.

**Date:** 2026-12-11  
**Version:** 0.0.0

## Design principles

- Local-first, modular, privacy-conscious, Apple Silicon native where practical.
- Separate video ingestion, detection, event rules, data storage, user interface and optional integrations.
- Start with one low-resolution stream. Expand to three only after testing.
- Process video locally; cloud services are optional and selected later after current limits, privacy terms and costs are reviewed.
- Use deterministic, auditable rules for security automation. AI-generated descriptions are advisory.

## Target data flow

```text
Imou RTSP channels 1 / 2 / 3 (local network)
             |
      Video ingest + reconnect
             |
      Local detector + tracker
             |
      Event rules / deduplication
             |
      SQLite + local event media
             |
      Local API + dashboard + alerts
             |
      Optional cloud metadata / selected media
             |
      On-demand vision-language reasoning / voice / home automation
```

## Proposed module boundaries

| Module | Responsibility | Earliest stage |
| --- | --- | --- |
| Configuration | Load local-only secrets and non-secret channel settings; redact sensitive values | Level 1 |
| Camera ingestion | RTSP input, frame timestamps, connection status, bounded queues, reconnect | Level 1 |
| Display | Show decoded frames; independent of future AI logic | Level 1 |
| Detection | Lightweight person/vehicle/animal detection; benchmark backends | Level 2 |
| Tracking / rules | Temporary anonymous object IDs, zones, counts, cooldowns | Level 3 |
| Events / recording | Stable event IDs, media paths, retention, integrity checks | Level 4 |
| Notifications | Deduplicated alerts with retry limits | Level 5 |
| Backend / UI | Authenticated event API, dashboard and private remote access | Level 6 |
| Reasoning / search | Evidence-linked descriptions and retrieval, uncertainty reporting | Levels 7–8 |
| Automation | Approved rules, manual override, audit log | Levels 9–10 |

## Initial technology choices (subject to testing)

- Python in a project-local `.venv`; native arm64 where possible.
- OpenCV and/or FFmpeg for RTSP decoding, selected after a real connection test.
- A lightweight YOLO-compatible model, with PyTorch MPS or Core ML evaluated on the M1. Check licensing and measured performance.
- SQLite for local event metadata before introducing cloud synchronization.
- Git for version control. No remote repository is required.
- Later candidates: FastAPI, React, Supabase/PostgreSQL, pgvector, Ollama, vision-language models, n8n, Home Assistant, MQTT and Telegram. These are candidates, not installed dependencies.

## Suggested future folder layout

Only documentation and `.gitignore` exist in the starter bundle. Add directories when needed.

```text
ai-camera-surveillance/
  README.md
  FEATURE_TRACKER.md
  PROGRESS.md
  ARCHITECTURE.md
  CHANGELOG.md
  TROUBLESHOOTING.md
  .gitignore
  src/            # planned application code
  tests/          # planned automated and manual test helpers
  config/         # non-secret examples; private config ignored
  data/           # local database and private media; ignored
  .venv/          # local Python environment; ignored
  .env            # local-only credentials if needed; ignored
```

## Data and credential protection

- Prefer runtime credential entry or macOS Keychain; if local `.env` is used, restrict file permissions and exclude it from Git.
- Never print complete RTSP URLs in logs. Redact exception messages containing credentials. Avoid command-line arguments containing secrets where practical.
- Keep private media and databases outside tracked source code. Use FileVault or appropriate encryption and authenticated access. `.gitignore` is only a safeguard against accidental staging, not encryption or access control.
- Enforce bounded storage, retention, user-authorized exports and a deletion policy before extended recording.
- Do not expose RTSP ports publicly. Use a private authenticated connection for remote viewing; validate access and keep cloud uploads off by default.
- Do not infer a person's identity, intent or dangerousness from uncertain visual evidence; do not enable unattended safety-critical actions.

## Decisions and open questions

| ID | Decision | Status |
| --- | --- | --- |
| A-001 | Start local-first, one RTSP channel and low-resolution subtype | Proposed from roadmap and owner-reported playback |
| A-002 | Use Git and isolated Python environment | Planned |
| A-003 | Use SQLite before cloud database | Proposed |
| A-004 | Defer multimodal AI and integrations until local foundations are tested | Planned |
| A-005 | Secure credentials and media locally; no public RTSP forwarding | Required |
| A-006 | Test ONVIF, PTZ and fixed-channel zones before enabling camera control | Pending hardware verification |
| A-007 | Load the local RF-DETR XL checkpoint once per detector instance in the separate AI environment. Pass Pillow images in and return original-pixel boxes, labels and scores. The viewer retains ownership of camera access. | Saved-frame adapter verified on M1 on 2026-12-12. Worker integration verified with a local clip. |
| A-008 | Send frames in memory to a separate local detector process with one pending frame and a one-second sampling interval. Expire boxes after two seconds and invalidate results when the stream drops. The viewer owns camera access and credential prompts. | Local clip and simulated reconnect verified on 2026-12-12. Live camera and sustained resource checks pending. |

Update decisions with the date, alternatives considered, rationale and actual test evidence. Avoid changing technologies just to add complexity.
