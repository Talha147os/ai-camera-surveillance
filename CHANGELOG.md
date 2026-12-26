# Changelog

Record actual project changes here. Use version numbers for working releases only; the initial documentation baseline is not an application release.

## Unreleased — 2026-12-26

- Replaced the 420 ms live preview timer with independent requests for new frames. Enlarging or closing a camera preserves all three running tiles. Added checks for stale frames, delayed responses, view changes and sign-out.

- Added an optional authenticated browser dashboard with responsive previews, event review, analytics and session detection controls.
- Added a private HTTPS proxy option and explicit encrypted snapshots with filtered metadata, optional media, read-back verification and isolated retrieval.
- Added optional on-device Qwen analysis, sampled clip summaries, local concept and vector search, date and channel filters, and results linked to retained evidence.

- Added dashboard analytics, per-camera live heatmaps, system metrics and calendar navigation.
- Added an opt-in Telegram alert relay with media controls and summaries. Added experimental scene alerts, low-light processing and camera outage history.
- Added main-stream selection, a separate ONVIF control utility, manual capture, rotating segments, optional external storage, protected copies, local exports and SQLite index recovery.

- Added a local three-camera dashboard and camera-free review with event search, JPEG preview, MJPEG playback and seeking.

- Added opt-in event snapshots and pre/post-alert video clips with bounded local storage and history lookup for the combined viewer.

- Added optional local SQLite alert history, filtered timeline searches and bounded metadata retention for combined playback.

- Added local configurable alerts to combined playback. Fixed hidden detection boxes on cameras without saved shapes in zone mode.

- Added opt-in saved areas, exclusions and directional crossing totals in the combined AI viewer.

- Added shared RF-DETR detection to pair and three-camera playback, with per-channel tracking, stale-result rejection, status and sampling statistics.

- Combined preview retains the last frame with a visible age warning during stalls and reconnects. Stream opens now allow 12 seconds, reads allow 6 seconds and reconnects allow five retries two seconds apart.

## Unreleased — 2026-12-19

- Added two- and three-channel local preview with one hidden login, independent reconnects, a channel health panel, optional display names and click or keyboard focus.
- Added offline regression checks for stream isolation, input validation, redaction, stale frames and cleanup. Live simultaneous playback is pending.

## Unreleased — 2026-12-12

- Added a reusable local RF-DETR XL detector for person and motorcycle boxes. Verified model reuse and original-frame box coordinates on two saved frames using the M1 GPU.

- Added optional person and motorcycle boxes for Channel 1. The local RF-DETR XL worker samples the latest frame and clears its results on stream interruption.

## 0.0.0 — 2026-12-11 — Documentation baseline

### Added

- Initial README, master 11-level feature tracker, current progress, architecture, changelog and troubleshooting records.
- `.gitignore` for common secret files, local databases, private footage, caches and generated artifacts.
- Local-first architecture proposal and first-release checklist.
- Clear next step: verify MacBook development environment before writing a one-channel RTSP prototype.

### Recorded from prior owner-reported tests

- Camera IP and MAC identified.
- Local camera device password configured.
- Channels 1, 2 and 3 played individually through VLC using the low-resolution stream format.

### Not yet implemented or verified

- Application code, Python environment, dependencies and Git initialization on the owner's Mac.
- Simultaneous camera feeds, high-quality streams, ONVIF/PTZ, AI detection, recording, event database, alerts, cloud and smart-home features.

## Future entry template

### Version / date / commit

- Added:
- Changed:
- Fixed:
- Security:
- Tests / evidence:
- Remaining limitations:

Do not claim a release is stable until its acceptance tests pass.
