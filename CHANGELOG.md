# Changelog

Record actual project changes here. Use version numbers for working releases only; the initial documentation baseline is not an application release.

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
