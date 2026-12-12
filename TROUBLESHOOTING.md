# Troubleshooting and test evidence

**Last updated:** 2026-12-12

Document only observed problems and verified outcomes. Mark proposed fixes as untested. Never include passwords, full credential-bearing URLs, serial numbers, private screenshots or footage in shared logs.

## T-001 — Camera IP does not open in a web browser

- **Observed:** Opening the camera IP in Chrome kept loading.
- **Evidence:** User report. Port scan indicated 80 and 554 open; that alone does not establish a working browser interface.
- **Outcome:** RTSP video was later accessed via VLC. Browser access itself was not resolved and is not required for the initial application.
- **Status:** Workaround confirmed by owner; underlying HTTP behavior unverified.

## T-002 — VLC reports media cannot be played

- **Observed:** The bare RTSP address and initial attempted URLs did not play.
- **Workaround:** After creating a local device password, the owner used the authenticated Imou/Dahua-style stream URL with `channel=1&subtype=1`, then channels 2 and 3.
- **Outcome:** Owner reports successful playback on all three channels individually.
- **Status:** Playback workaround confirmed by owner. Exact cause of earlier failures (path, authentication, quality or another condition) is not independently established. High-quality subtype 0 remains unverified.

## T-003 — ONVIF setup Test and Save buttons disabled

- **Observed:** Onvifer form buttons remained disabled after attempted settings changes.
- **Outcome:** Switched to RTSP testing; ONVIF setup not resolved.
- **Status:** Open. Defer until basic Python playback is stable. Check device-specific documented endpoint and app form requirements; do not change router filtering or reset camera unnecessarily.

## T-004 — Unknown local camera password

- **Observed:** Imou Life asked for old device password to change it; safety code initially unavailable on box.
- **Outcome:** Owner found the security code and reported successfully setting a new device password.
- **Status:** Resolved by owner. No reset required; actual credentials omitted.

## T-005 — Preview opens before the first detection boxes

- The viewer can display frames while RF-DETR XL loads and runs its first prediction. In the saved-clip smoke test, the person and motorcycle boxes appeared after the preview began.
- If the terminal reports that detection is unavailable or stopped, check the separate detector environment and cached weights documented in README.md. Camera playback continues when the detector is unavailable.

## Future issue template

- Issue ID / date / version:
- Symptoms and exact redacted error:
- Environment (macOS, Python, package versions, channel):
- Reproduction steps:
- Hypotheses (not facts):
- Fix attempted:
- Test and observed outcome:
- Status (open / workaround / resolved):
- Regression check:

## Tests to perform once development starts

- Verify a one-channel stream with a locally entered secret and confirm no credential leakage in logs.
- Record frame availability and resource usage during a 10-minute baseline run.
- Test shutdown and reconnection after an authorized, controlled interruption.
- Test three concurrent streams with measured resource usage.
- Test detector accuracy on representative authorized footage before enabling alerts.

The single-stream viewer and optional detector prototype have local test evidence in PROGRESS.md.
