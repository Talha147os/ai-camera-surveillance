# Troubleshooting and test evidence

**Last updated:** 2026-12-26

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

## T-006 — A monitor tile stops updating

- **Reproduced with synthetic sources on 2026-12-19.** A controlled Channel 2 interruption caused independent open and read retries. The other channels kept decoding. All captures were released on exit.
- **2026-12-26 update.** The former waiting screen now keeps the last frame visible, with an amber age warning after three seconds or immediately during a retry. A fresh frame clears the warning and resets the five-retry budget. The retries are spaced two seconds apart. If a tile goes offline after exhausting retries, relaunch the monitor. A timed synthetic stall and failed read recovered on the first retry.
- **Still 10s+.** The reader is receiving frames but sampled pixels appear identical for ten seconds. A quiet scene can also cause this. Confirm with visible movement or a stopwatch.
- **Next check.** Try the affected channel individually using its number. Keep addresses and account information out of diagnostics.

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

### Zone settings could not load

Omit `--zones` to continue playback. Check access and formatting of `~/Library/Application Support/AI Camera Surveillance/zones.json`. Preserve a private backup before correcting invalid settings. A missing area count (`--`) means no current sample. Check camera and AI status before interpreting counts.

### Missing rule banner

Check that `--rules` was supplied and press `r` in the enlarged view to inspect that camera's saved rules. Confirm a fresh AI result and stable track ID. Check exclusions, direction and cooldown. An object already present at startup does not generate entry. If gaps reach two seconds, continuous loiter time restarts.

### History unavailable or incomplete

Check disk space and owner-only permissions for events.sqlite3. Saving stops on a database error. A full queue drops new records. Playback continues. Close the viewer and restart with `--save-events` after fixing storage. If no rows appear, check that rules exist, cooldown has elapsed and the requested local time range includes the alert. Avoid sharing the database or terminal results.

### Event saved without a snapshot or clip

Check the selected media flags, rule cooldown, camera health and the media indicator. Clips finalize after the post-event window or shutdown. Low space, an overloaded queue, writer failure or an existing recorder can prevent saving. Free space must exceed the 2 GiB reserve plus staging space. Check owner-only folder permissions and local MJPEG support. Expired or evicted files disappear from lookup while event metadata can remain. Keep images, paths and private logs local.

### Dashboard review

No saved history yet means the local event database was not found. The dashboard alone does not enable recording. Check rule configuration and saving options, clear filters and refresh the list. For a recent event, try Reload media after the post-event interval. Missing, expired or unsupported media can leave only event details. The player expects private JPEG or MJPEG AVI files created by this recorder. Keep the desktop and history private. The dashboard can stay open when all readers are offline. Restart after restoring the LAN connection if retries are exhausted.

### Optional tools for Phases 8 to 12

- A blank live map means no accepted person or vehicle boxes this session. CPU needs a second sample. Missing GPU counters depend on OS support. Analytics count alert rows, which can differ from distinct visitors.
- For Telegram, check that the viewer saves new alerts, the relay watches the same volume and the chosen priority allows the event. Never paste a token, destination or private media into chat.
- If main resolution stalls, omit `--main-stream`. Keep the substream for sustained checks. Review possible activity alerts manually. Return the camera to its original view after movement or redraw fixed zones.
- If ONVIF fails, check the device clock, private address, certificate, configured port and supported profile. An RTSP feed alone does not establish PTZ support.
- If recording is incomplete, check storage permissions, available space and active recorder sessions. Continuous capture is a small rolling buffer. Wait for a segment to finalize. Only use mounted volumes with private filesystem permissions. See [the operating guide](GUIDE.md) for backup and recovery.

### Browser, search and backup

**Video jumps or all three tiles say “Updating…” on return.** The owner saw this in both grid and enlarged views while desktop playback continued. The old dashboard polled every 420 ms and cleared the grid twice on each round trip. The revised dashboard keeps the three previews running and mirrors the selected camera. Stop the old desktop viewer with **q**, relaunch `.venv/bin/python src/camera_viewer.py --web`, reload the page and sign in again. Recheck motion and return from each enlarged view. The displayed FPS is the source decode rate. A genuine stale feed, failed request or lost session can still clear an image. Compare the desktop status before diagnosing a camera fault.

In a synthetic check on the M1, the initial model settings returned measurements with no completed caption. Increasing the token allowance alone still left the clip incomplete. The private Qwen integration now requests a short, structured description and discards malformed or truncated output. A clip summary can confuse repeated views, motion and blank space. Verify it against playback.

- If sign-in fails, use the exact address printed by this run. A new launch needs a new dashboard passphrase. After five failures, wait one minute. A private proxy must preserve the exact configured HTTPS host. Keep the proxy private and do not disable origin or certificate checks.
- If a browser feed clears, inspect the desktop status. Offline and stale frames are withheld. A history-only session opens on Events. Start `--web --detect` to enable live detection filters. A storage warning means history or media writes may have failed or fallen behind.
- If local vision cannot start, check that the private installation is complete and port 11434 is available. Use `--review --web` for metadata alone. With a trusted existing local server use `--vision-model` in place of `--local-ai`. Try one saved event with the live detector stopped. The app reports measurements if a model times out. Review the method label and verify captions against the evidence.
- No matches can mean an empty history, an expired file, a restrictive time window or a visual detail that has not been indexed. Try a single channel and date, then analyze a retained event. A separate model is required for optional dense embeddings.
- If encrypted backup fails, confirm the preview selection, local reserve, installed rclone and crypt configuration in [SYNC.md](SYNC.md). Check the provider for an incomplete copy before retrying. Never post configuration output, passphrases, private addresses, media or model logs.
