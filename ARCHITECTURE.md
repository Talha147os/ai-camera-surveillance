# Technical architecture

**Status:** Combined local preview and single-channel detection implemented. Live multi-channel testing is pending.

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
| A-009 | 2026-12-19. Use one capture thread and one replaceable frame per low-resolution channel. Keep rendering and input on the main thread so a blocked read cannot block other previews. A shared stop event interrupts retry waits. Keep native error suppression active through capture release and thread joins. | Synthetic GUI and decoder checks passed. Verify concurrent RTSP playback before multi-camera inference. |
| A-010 | 2026-12-26. Keep the existing single-frame slot through temporary stalls and retries. Display the age using monotonic time. Drop the frame on terminal failure. | Grid and focus tests passed with synthetic data. Live verification pending. |
| A-011 | 2026-12-26. Shared detection is opt-in. A single child serves an ordered queue with one replaceable frame per camera. Only one exchange is in flight. Each channel has its own tracker, reconnect generation and two-second result expiry. The viewer retains all connection data. | Offline tests passed. Measure per-camera result gaps on the M1 before enabling event rules. |

Update decisions with the date, alternatives considered, rationale and actual test evidence. Avoid changing technologies just to add complexity.

### Combined viewer zones

The main thread maps clicks through the displayed image rectangle and stores normalized shapes by channel in a local, atomically replaced file with mode 0600. Capture and inference receive no geometry. The display filters results by box bottom center and counts a track only when its path crosses the finite line. Each fresh sample is evaluated once per configuration. Stale input, lost tracks, reconnects and edits break continuity. Totals remain in memory. No physical actions are triggered.

### Local rule evaluation

The viewer evaluates only fresh filtered tracks using the same area membership and finite line crossings as the counters. Rules are optional entries in the local shape settings. Mutable state is isolated by channel, shape and rule, then by class and temporary track ID for continuity. Cooldown survives a reconnect. Only the current batch of banners is retained per camera. The capture threads and model process are unchanged.

### Event metadata

After cooldown, each enabled match submits a structured record timestamped at alert generation to a 256-slot non-blocking queue. A single background thread owns SQLite, batches up to 64 records per transaction and drains on clean exit. If the queue fills, new events are dropped with a visible warning. A failed writer disables saving for the session. The terminal timeline uses parameterized read-only queries and orders equal timestamps by event ID. The owner-only database lives outside Git. Retention is 30 days and 10,000 rows. No camera input or images enter the writer.

### Event media worker

Media flags require history and rules. When enabled the detector retains the source frame alongside its latest prediction. Matching alerts share a random per-sample key in a nullable SQLite column. Prior history remains searchable. The database thread receives only metadata. A separate thread handles JPEG compression, per-camera pre-roll, file cleanup and silent MJPEG encoding. Its 12-item input queue never waits on the display thread. Each camera holds up to 48 compressed samples and 12 pending clip requests. A generation change finalizes pending clips and isolates reconnects. Short clips are finalized on clean shutdown.

The recorder uses a private directory lock and publishes via a temporary file. History and media writes are independent. A failed save may leave metadata without media or a file without a matching row. File retention runs independently of the database. Keep only one media-enabled viewer running.

### Dashboard and review

The desktop dashboard reuses the existing three readers, main-thread OpenCV window and optional detector. Review changes the display while live processing continues. Standalone review branches before credential prompts. One background worker reads SQLite in read-only mode and loads selected media. History queries are parameterized, paged and limited to the existing retention window. A selected event can reference only its channel's generated media key and owner-only local files. The player decodes up to 32 frames at 640 by 360 with the OpenCV MJPEG backend. No network listener, remote API or additional package is required.

### Local analytics, integrations and storage

The dashboard reads aggregate history and samples macOS resources on the review executor. Per-feed heatmap cells are accumulated once per fresh post-exclusion result and expire with the session. Advanced scene checks use bounded low-resolution appearance and tracking state. Contrast enhancement affects only the detector input. Camera outages are indexed independently of configured shape rules when event saving is enabled.

The optional Telegram relay reads new rows using a separate process. It receives neither camera login data nor arbitrary paths from event rows. Media delivery requires additional flags. The separate ONVIF utility uses a single specified private address, same-host services, SOAP UsernameToken authentication, verified TLS by default and explicit operator approval for movements. No automation or inbound listener is added.

Manual and continuous capture use the existing private recorder worker and shared rolling quota. Capture taps raw frames before overlays and functions without detection. Files are indexed after publication. The index keeps at most 1,000 capture entries in addition to 10,000 alerts. Recovery uses verified SQLite copies and requires the viewer and related tools to be closed. External volumes keep an independent library. Protected and exported files have a separate lifetime.

### Browser and remote access

Only `--web` starts the loopback HTTP server. The desktop monitor publishes its latest display states to a short-lived adapter. The browser requests bounded JPEGs with one cached encoding per channel and never receives an RTSP address. Slow clients cannot block camera reads. Status distinguishes active manual or rotating capture, armed event media and storage warnings. Detection settings filter all channels before zone processing and alert generation. Hardware and recording controls remain outside the HTTP interface.

Up to 12 request workers serve bundled assets and a fixed API. Saved media playback and AI each have a single work slot. Camera-free review uses the same retained history. Authentication uses a random salt, scrypt, a five-failure cooldown and at most six in-memory sessions. The service checks Host and Origin, requires JSON and a custom header on writes, disables caching and suppresses request logging. The browser locks after 15 idle minutes. Server sessions expire after 15 minutes without requests or four hours total. The optional exact tailnet host requires an independent trusted HTTPS proxy, strict HTTPS origin on writes and Secure cookies. The viewer never binds a public or LAN address.

#### 2026-12-26 · Live preview delivery

Each camera publishes its latest frame counter and image through the existing desktop display path. An authenticated frame request can supply `after` with the last displayed counter. The server waits up to 350 ms for a change, releasing the publication lock while it waits. It returns the latest JPEG and `X-Frame-Id`, or HTTP 204 if the feed is live and unchanged. Stale or unavailable frames are withheld. The server checks the session again before returning an image. Up to nine preview requests can run across the twelve workers.

The browser keeps one pending request per camera. It spaces request starts by at least 40 ms, matching the desktop wait interval. It draws each decoded bitmap to a reusable canvas and mirrors the selected frame into the dialog. All three tiles continue updating. Closing the dialog drops only its own surface. Leaving Live, hiding the tab or locking the session cancels requests and clears pixels. A 2.4-second request timeout discards delayed results. Preview work can increase CPU and bandwidth compared with the old 420 ms timer. Measure the real browser on the development Mac before scaling up.

### Local event intelligence

The optional private Ollama process binds to loopback with cloud features disabled. It uses a separate data directory, one model at a time and a short context. It stops with the viewer. A separate, explicitly selected local runtime is also supported. No model is fetched at runtime. One contact sheet can contain four ordered clip samples and one still. Image analysis is advisory and can miss activity. A model failure leaves local metadata and measurements available.

A separate owner-only SQLite index stores event signatures, sparse concepts, successful observations and optional dense vectors. It is rebuilt or pruned from retained event rows. Event IDs, time and channel constraints are resolved before ranking. The model can nominate a record among the top four retrieved candidates. Code verifies the selection and supplies event citations, counts and times. A saved caption remains a model interpretation. The event database remains read-only during review.

### Encrypted snapshots

The separate backup command reconstructs a minimal database and adds only selected, validated files within a 128 MiB budget. It checks a configured rclone crypt destination and requires interactive confirmation to transfer. Each snapshot is immutable from the tool's perspective. Read-back verifies the copy. Recovery checks the local decrypted archive and refuses to overwrite existing downloads. A remote provider needs its own retention policy. No synchronization task starts with the viewer.
