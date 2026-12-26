# Development progress

**Last updated:** 2026-12-26

**Current version:** 0.0.0 — Prototype in development
**Current milestone:** Level 1 — Camera Infrastructure and Level 2 — AI Computer Vision prototype
**Latest confirmed GitHub commit:** `bbb942a` — Channel 1 detection, tracking and zone upgrades (owner-reported push)

## Completed prerequisites (owner-reported)

| Task | Evidence | Verification scope |
| --- | --- | --- |
| Camera discovery | Owner matched local IP and MAC in network tools | Local device identified; no credential stored here |
| Network port scan | Owner reported 80, 554 and 8086 open | Port availability only |
| Local camera password | Owner found security code and successfully set a new device password | Local authentication configured; value deliberately omitted |
| RTSP playback | Owner reported channels 1, 2 and 3 working in VLC | Individual low-resolution feeds; not simultaneous Python playback |

Source: existing project roadmap and prior conversation. These tests were performed/reported by the owner, not independently repeated by the assistant.

## Documentation prepared

The six starter documents and `.gitignore` were committed locally as `a9ce810`.

The development Mac is an arm64 MacBook Pro with an M1 chip, 8 GB of RAM, macOS 27.2.1, and Apple Git 2.54.0. The single-channel viewer runs from `.venv` using native Python 3.14.3 and OpenCV 4.13.0.

## Level 1 — Channel 1 baseline

- Test date: 2026-12-11
- Stream: Channel 1, low resolution (`subtype=1`)
- Owner-run result: 600.1 seconds of live playback, 8,427 frames displayed, 0 read failures, and no observed freezes.
- Average display rate: 14.0 FPS.
- Time to first decoded frame: 2.42 seconds.
- Shutdown: The viewer closed at the requested duration. Pressing `q` closed it with exit status `0`. Pressing Ctrl+C closed it with exit status `130`.
- Follow-up: The resource test below covers CPU and memory. End-to-end video latency is pending.

## Level 1 — Channel 1 reconnection

- Test date: 2026-12-11.
- During the Mac-only Wi-Fi test, Channel 1 lost the stream twice. Live low-resolution video resumed on the first retry each time.
- After recovery, pressing `q` closed the viewer with exit status `0`.
- Live retry limit verified: with the Mac’s Wi-Fi off, the viewer logged attempts 1/3, 2/3, and 3/3, then reported `Reconnect limit reached`, closed on its own, and returned exit status `1`. Wi-Fi was restored after the test.

## Level 1 — Channel 1 resource test

- Test date: 2026-12-11. Low-resolution Channel 1 on the Apple M1 MacBook Pro.
- Playback: 600.2 seconds, 8,212 frames, 13.7 FPS, and 2.66 seconds to first decoded frame. There was one read failure. Playback resumed on the first retry and the viewer closed on schedule.
- Full-command CPU (`/usr/bin/time -l`): 49.36 seconds user and 17.86 seconds system, totaling 67.22 CPU seconds over 626.82 elapsed seconds, about 10.7% of one core. The elapsed time includes startup and credential entry.
- Full-command peak resident memory: 123.6 MiB (`/usr/bin/time -l`).
- Live process samples (`ps`): 16 readings at roughly 10-second intervals over the final 150.3 seconds of sampling. Observed CPU was 6.7–13.6% and resident memory was 37.8–45.2 MiB.
- End-to-end video latency remains to be measured with a stopwatch visible in the camera feed.

## 2026-12-12 — Saved-frame RF-DETR XL prototype

- Added `RFDetrDetector` in `src/rfdetr_detector.py` for L02-01, L02-03, L02-09 and L02-10.
- One model instance accepts successive Pillow images and returns person and motorcycle labels, confidence scores and boxes in original-image pixels.
- The experiment uses a 0.25 cutoff and returns raw detections.
- Tested on the 8 GB M1 using the separate Python 3.14.3 detector environment, RF-DETR 1.13.1, RF-DETR Plus 1.3.1, PyTorch 2.15.0 and the cached XL weights.
- Two local frames passed in one MPS process.
- The first yielded a person (95.7%) and a motorcycle (89.4%).
- The second yielded two people (85.9% and 61.3%), including after conversion from RGBA.
- All boxes were within the image bounds.
- A missing checkpoint raised an error before model loading.
- The existing viewer entry point passed `.venv/bin/python src/camera_viewer.py --help`.

## 2026-12-12 — Optional Channel 1 detection

- Added `--detect` in the viewer for L02-01, L02-03, L02-09 and L02-10.
- RF-DETR XL runs in the existing separate Python 3.14.3 environment on MPS.
- Detection runs in a separate background process.
- It samples at most one frame per second, keeps one pending frame and expires results after two seconds or when the stream disconnects.
- Duplicate-box filtering remains experimental.
- The viewer CLI's saved-clip smoke test used a paced local capture on the 8 GB M1 with RF-DETR 1.13.1, RF-DETR Plus 1.3.1 and PyTorch 2.15.0.
- It drew both labels while playback continued.
- A simulated read failure cleared the overlay, and detection resumed after reconnect.
- The `q` path released the capture and reaped the worker.
- Invalid channel and address, failed open/read and redacted diagnostics also passed.
- The synthetic worker tests verified frame replacement, expiry and shutdown during initialization and inference.
- The macOS OpenCV window displayed a synthetic detection with the same viewer CLI at `--channel 1 --detect --duration 45`.
- The timed run drew 663 frames with zero fixture read failures and closed cleanly.

## 2026-12-19 — GitHub synchronization

- Commit: `234057b`
- Message: Add RF-DETR XL live detection for Channel 1
- Branch: `main`
- Remote branch: `origin/main`
- Remote commit independently checked by the owner using `git ls-remote`.
- Local and remote commit hashes matched.
- Working tree was clean before the current documentation update.

## 2026-12-19 — Camera connection troubleshooting

- Initial attempts to open Channel 1 failed with and without AI detection enabled.
- Initial network test: 0% packet loss and approximately 11,754 ms average round-trip latency.
- Follow-up network test: 0% packet loss and approximately 154 ms average round-trip latency.
- TCP connection to RTSP port 554 succeeded.
- Standard Channel 1 playback opened successfully on retry.
- Detection-enabled playback subsequently opened successfully.
- Network instability was a possible contributing factor. The exact cause remains unconfirmed.

## 2026-12-19 — Channel 1 live AI detection stability test

### Test environment

- Device: MacBook Pro M1 (2020).
- Unified memory: 8 GB.
- Stream: Channel 1, low resolution (`subtype=1`).
- AI model: RF-DETR XL.
- Detection backend: Apple Silicon MPS.
- Detection sampling: At most one frame per second.
- Test duration requested: 600 seconds.
- Power and sleep conditions: Not recorded.

### Command

`.venv/bin/python src/camera_viewer.py --channel 1 --detect --duration 600`

### Performance results

| Metric | Result |
| --- | --- |
| Actual duration | 600.2 seconds |
| Frames displayed | 8,426 |
| Average display rate | 14.0 FPS |
| Read failures | 0 |
| Time to first decoded frame | 2.49 seconds |
| Playback smoothness | Smooth (owner-reported) |
| Requested duration reached | Yes |
| Automatic viewer shutdown | Completed |
| CPU usage with detection | Pending |
| End-to-end video latency | Pending |

### Memory observations

- Memory pressure was yellow before closing Google Chrome.
- Memory pressure returned to green after closing Google Chrome.
- Memory pressure became yellow during AI-enabled playback.
- A subsequent Activity Monitor snapshot showed memory pressure returning to green.

| Metric | Observed snapshot |
| --- | --- |
| Physical memory | 8.00 GB |
| Memory used | 6.96 GB |
| App memory | 1.04 GB |
| Wired memory | 3.35 GB |
| Compressed memory | 2.00 GB |
| Cached files | 1.00 GB |
| Swap used | 1.55 GB |

These readings represent a system-wide snapshot. Peak detector memory usage and sustained resource consumption remain unverified.

### Detection observations

- Earlier live testing confirmed detection of two people (owner-reported).
- Motorcycle detection was confirmed on saved footage.
- Person and motorcycle confidence scores were verified on saved frames.
- Continuous detection responsiveness throughout the ten-minute live run remains unverified.
- Live motorcycle detection remains pending.
- Detection accuracy under different lighting conditions remains pending.

### Test conclusion

- The ten-minute Channel 1 playback stability test passed with AI detection enabled.
- No frame read failures were recorded.
- Playback remained smooth according to the owner.
- The viewer reached the requested duration and exited automatically.
- Sustained AI performance, CPU usage, end-to-end latency and long-term reliability require additional testing.

## Channel 1 performance comparison

| Metric | Standard playback | AI-enabled playback |
| --- | --- | --- |
| Test date | 2026-12-11 | 2026-12-19 |
| Duration | 600.1 seconds | 600.2 seconds |
| Frames displayed | 8,427 | 8,426 |
| Average display FPS | 14.0 | 14.0 |
| Read failures | 0 | 0 |
| First decoded frame | 2.42 seconds | 2.49 seconds |
| Playback | Smooth | Smooth |
| Automatic shutdown | Successful | Successful |

Both individual tests achieved the same reported average display rate. Further controlled testing is required to measure the additional resource cost of AI detection.

## Current Level 2 validation status

| Feature ID | Feature | Current evidence |
| --- | --- | --- |
| L02-01 | Human detection | Live detection owner-confirmed |
| L02-03 | Motorcycle detection | Saved footage verified, live verification pending |
| L02-08 | Multiple object detection | Two people detected in earlier live testing |
| L02-09 | Bounding boxes and labels | Saved-clip and synthetic display verified |
| L02-10 | Detection confidence scores | Saved-frame results verified |
| L02-12 | False detection reduction | Experimental duplicate-box filtering |
| L02-14 | Apple Silicon hardware acceleration | MPS execution tested, comparative benchmark pending |

These observations are progress evidence. Feature completion remains subject to the acceptance criteria in `FEATURE_TRACKER.md`.

## Unknowns and blockers

- High-resolution stream support and exact channel-to-lens mapping.
- Simultaneous stream stability, stream codecs, source frame rate and bandwidth.
- End-to-end video latency measured with a visible stopwatch.
- Intermittent network latency and initial connection failures.
- ONVIF endpoint and PTZ support (advertised profile is not proof of every capability).
- Actual AI detection throughput and inference latency.
- Sustained CPU and memory consumption with detection enabled.
- Memory pressure, swap growth and thermal behavior during longer runs.
- Live motorcycle detection and detection accuracy under different lighting conditions.
- Available SSD space and future recording storage budget.
- Long-running reliability.
- Camera credentials are intentionally not recorded in these files.

## 2026-12-19 — Phase 1 multi-channel preview

- L01-01, L01-02, L01-03, L01-07, L01-08 and L06-02 remain open pending owner camera checks. The monitor uses one private login, low-resolution channels, independent readers, a combined display and per-channel status.
- MacBook Pro M1, 8 GB, macOS 27.2.1, Python 3.14.3 arm64, OpenCV 4.13.0 and NumPy 2.5.5. Offline development checks used an isolated copy of the viewer and an existing local environment. No dependencies added.
- Six offline tests passed with `python -m unittest discover -s tests -v`. Covered invalid options and public addresses, stale tiles, focus, single-channel startup, independent failures, native diagnostic suppression and cleanup.
- Synthetic entry-point tests on AC power with the display awake used moving patterns in a native OpenCV window. One, two and three feeds closed on schedule. During a 15-second three-source run each reader received 217 frames at 13.9 FPS with zero open or read failures. All readers released. These are simulated inputs.
- Separate local FFmpeg tests used generated MJPEG clips for Channels 2 and 3 individually, then two and three together. One forced Channel 2 open failure and three read failures exercised isolated retries while other channels continued.
- Pending live evidence includes camera-to-channel mapping, sustained simultaneous performance, per-channel latency, CPU, memory pressure, swap, power and thermal behavior, and shutdown. Existing AI functionality is limited to single-channel operation.

## 2026-12-26 — Stream interruptions and recovery

- Owner reported simultaneous smooth playback and click-to-focus on all three channels after earlier connection failures. First frames arrived at 9.35, 3.10 and 6.29 seconds respectively. Average decoded FPS was 8.7, 10.5 and 8.8. There were four failed opens and four failed reads across the run. The waiting screen appeared intermittently and playback resumed.
- L01-07 and L01-08. The combined viewer now displays the last frame and its age during stalls and retries. Native macOS smoke test with generated feeds with Python 3.14.3 and OpenCV 4.13.0 ran for nine seconds. Channel 2 stalled for 3.8 seconds, failed one read, then returned to live on retry 1/5. Channels 1 and 3 each averaged 13.9 decoded FPS with zero failures. All captures closed. Eight offline regression tests passed.
- The upgraded viewer still needs an authorized live ten-minute check. The original interruption cause remains undetermined.

## 2026-12-26 — Phase 2 shared AI preview

- The owner confirmed smooth simultaneous playback and focus controls. After the timeout change the three feeds opened at 4.96, 2.49 and 8.64 seconds. Their decoded rates were 9.3, 9.4 and 6.7 FPS, with one failed open overall and one failed read on each feed. A ten-minute stability run is still pending.
- Added opt-in shared detection for L02-01 through L02-06 and L02-08 through L02-11 in the combined monitor. A single model processes fresh images in turn. Each channel has its own tracker and result expiry.
- Eleven offline tests passed using Python 3.14.3 arm64 and OpenCV 4.13.0. Synthetic protocol tests exercised one process, frame replacement, channel routing, focus, isolation, unavailable detection and shutdown.
- A 40-second native OpenCV run using the cached RF-DETR XL model on three moving synthetic patterns returned 24, 25 and 25 fresh inference results. Longest accepted sample gaps were 1.14, 1.08 and 1.08 seconds. Decoded rates were 13.9, 13.9 and 14.0 FPS. All three captures and the single detector process closed cleanly. Fresh results include empty predictions. Camera accuracy was outside this check.
- Live shared AI performance, resource pressure and accuracy remain pending.

### 2026-12-26 — L03-01 combined viewer prototype

- Added local named areas, exclusions and two-way lines for fixed views. No change to the single-channel rectangle.
- Python 3.14.3 and OpenCV 4.13.0 passed 17 offline checks with `.venv/bin/python -B -m unittest discover -s tests`. Synthetic frames exercised focus, letterboxing, editing, isolation, stale data and reconnects. The CLI smoke check used a simulated login and display.
- The owner deferred live tests. L03-01 remains open. After the playback and shared AI checks below, run `.venv/bin/python src/camera_viewer.py --all --detect --zones`. Verify each view, reload, exclusions and both crossing directions. Check memory pressure and clean shutdown.

### 2026-12-26 — Advisory rules prototype

- L03-02, L03-03, L03-06, L03-07 and L03-16 remain open. Added optional per-camera entry, exit, loiter and line alerts. No recording or external actions.
- 26 offline checks passed with Python 3.14.3 and OpenCV 4.13.0 using `.venv/bin/python -B -m unittest discover -s tests`. The synthetic three-camera check used identical track IDs and verified focused and grid banners. CLI checks used simulated inputs.
- Live checks deferred by owner. After the existing playback, detection and zone checks, run `.venv/bin/python src/camera_viewer.py --all --detect --rules`. Verify entry, exit, both line directions, dwell, cooldown and reconnect recovery separately on each authorized feed. Check sample gaps, CPU, memory pressure, latency and shutdown.

### 2026-12-26 — Local alert timeline

- L04-06 through L04-09 have an opt-in SQLite prototype across all three channels. Live acceptance remains pending. No media capture was added.
- Python 3.14.3 with SQLite 3.52.0 passed 32 offline tests via `.venv/bin/python -B -m unittest discover -s tests`. Temporary databases verified synthetic three-channel entry, suppression, shutdown, search, private permissions, capacity, retention and unavailable storage.
- Owner deferred live checks. After playback and rule checks, add `--save-events` to the three-channel rule command. Verify one authorized event per camera using `.venv/bin/python src/event_history.py`, then restart and verify persistence. Keep private results local. Check viewer latency, memory and clean shutdown.

### 2026-12-26 — Optional event media

- L04-01, L04-03 to L04-05 and L04-12 to L04-13 remain open pending live verification. Added private full-view JPEGs, short silent clips and per-event lookup. At setup about 3 GiB was free and memory_pressure -Q reported 56 percent free. These are idle observations.
- Python 3.14.3 and OpenCV 4.13.0 passed 38 offline checks with `.venv/bin/python -B -m unittest discover -s tests`. Synthetic tests covered channel routing, history migration, low disk, retention, reconnect and shutdown. An additional temporary 640x360 moving-pattern run saved three JPEGs and three AVI files with 29 decodable frames each. No live camera or sustained performance test.
- After the owner-deferred playback, rule and history checks, add `--snapshots --clips` on a pair then all three channels. Verify exact source images, playback timing, recovery, cleanup and private lookup. Measure latency, sample gaps, CPU, memory pressure, swap, free space and shutdown before extended use.

### 2026-12-26 — Local security dashboard

- Added opt-in three-camera dashboard and standalone read-only history review. L06-01, L06-02, L06-12 and L06-15 remain open for live verification.
- Python 3.14.3 and OpenCV 4.13.0 passed 44 offline checks via `.venv/bin/python -B -m unittest discover -s tests`. Temporary data covered filtering, paging, missing and invalid files, playback, seeking, focus, CLI validation and camera-free review.
- A brief native OpenCV dashboard smoke test used three generated feeds and a temporary local clip. Each feed decoded 71 frames at roughly 14 FPS, playback advanced and all readers released. This did not test real RTSP, AI throughput or sustained performance.
- Live checks deferred by owner. After the pending playback and event checks, run `.venv/bin/python src/camera_viewer.py --dashboard`. Verify focus, health and review. With authorized recording enabled, verify one match per channel, media reload, seek and return to live. Record CPU, memory pressure, latency and shutdown locally.

### 2026-12-26 — Phases 8 to 12, local prototypes

- Added L06-09 to L06-11 and L06-13 to L06-14 analytics and resource samples. L05 delivery includes a separate opt-in Telegram relay with priority controls, optional media and reports. The scene checks for L03-08 to L03-14 use approximate cues. L01-04 to L01-06 and L01-09 to L01-11 add main-stream selection, local capture and manual ONVIF commands. L04-02 and L04-10 to L04-15 cover rotating segments, calendar, local export, protected copies and index recovery. See GUIDE.md.
- On the M1, the initial free-space check returned about 4.7 GiB and memory_pressure -Q reported 44 percent free. Free space fluctuated during the session. The existing 128 MiB rolling limit and 2 GiB free-space reserve remain. Check actual storage before enabling capture.
- Python 3.14.3, SQLite 3.52.0 and OpenCV 4.13.0. 63 offline tests passed via `.venv/bin/python -B -m unittest discover -s tests`. Tests used private temporary databases, synthetic images and simulated transports. No new dependency.
- A brief native Mac window test with generated inputs, simulated detections and a temporary index exercised analytics, calendar, manual still, continuous capture, playback and clean exit. All sources released, with 148, 149 and 148 frames at about 13.9 FPS. Seven temporary captures were indexed. This is a functional smoke check only.
- Still pending: owner camera checks, fixed-view accuracy in day and night scenes, sustained M1 load, high-resolution compatibility, confirmed device support and real notification delivery. No external disk, camera credentials or bot credentials were used. Do not advance verification status on synthetic evidence alone.

### 2026-12-26 — Phases 13 to 16, local prototypes

- Added responsive web review, authenticated three-channel previews, analytics, session detection filters and an optional private HTTPS endpoint via a separate proxy. L06-01 to L06-05, L06-17 and L06-19 remain open for on-device checks.
- Added opt-in encrypted library snapshots and private retrieval for L06-06 to L06-08 and L06-18. This provides one-way copies of a filtered database and selected media. No online database or automatic sync service is active.
- Added on-demand local visual analysis, sampled clip descriptions, an independent search index, optional dense vectors, time comparisons and evidence links for the L07 prototype. Consult WEB.md, AI.md and SYNC.md.
- On the 8 GB M1 with Python 3.14.3, OpenCV 4.13.0 and SQLite 3.52.0, `.venv/bin/python -B -m unittest discover -s tests` passed 95 offline checks. A short viewer run with three simulated streams and mocked detection decoded 166 frames per channel at approximately 13.9 FPS, checked browser frames and capture state, created seven temporary captures and released every reader. This is a functional check only.
- Isolated Chrome checks passed sign-in, three generated feeds, focus, event review, playback, analysis, filters, analytics, cited search and logout. All five pages fit a 390-pixel emulated phone viewport. A separate review-only run checked empty history, zero matches, disabled detection settings and automatic sign-out using simulated elapsed time.
- Verified the official Ollama 0.40.26 archive and Mac signature, plus Qwen3-VL 2B manifest and layer checksums. Installed privately outside Git with cloud features off. A real on-device HTTP test with disposable inputs described a blue square in 10.59 s and a red circle moving right in a six-second clip in 10.86 s. Two questions retrieved the correct event IDs from metadata and the saved caption in 8.06 s and 8.31 s. The test signed out and stopped the private runtime. Earlier prompts exhausted their budget and confused blank padding. Short structured captions and independent pixel measurements improved this example. These timings do not establish human activity accuracy or simultaneous detector capacity.
- A checksum-verified temporary ARM64 rclone 1.76.1 utility passed a local encrypted round trip with three synthetic events. The recovered ZIP matched byte for byte. No production configuration, provider or account was used.
- Remaining verification includes authorized camera playback, day and night accuracy, sustained M1 load, real phone and private HTTPS access, revocation and any opted-in provider transfer and recovery. Keep feature gates open. No camera feeds or personal event data were used in these checks.

### 2026-12-26 — Three-channel browser preview (L06-02)

- Owner confirmed all three browser feeds, enlargement and return to grid. The desktop stayed smooth. Both browser views were choppy and the grid showed “Updating…” for about one second after closing a camera.
- Replaced the 420 ms polling timer and both grid resets. Each channel requests its next available frame independently. The enlarged view shares its camera's decoded frame. A slow client skips old images. No change to camera ingestion, recording or external access.
- M1, 8 GB, Python 3.14.3 arm64, OpenCV 4.13.0. All 98 Python checks passed using a temporary paired-socket transport for the HTTP handler because this workspace cannot bind a loopback port. Node 24.14.0 passed five client tests via `node --test tests/web_preview.test.js`, including 30 rapid focus cycles, timeout, stale data, late decoding and sign-out. These use simulated browser elements.
- Two 14-second `camera_viewer.main()` runs with `--web` used three generated 640×360 inputs, simulated display calls and authenticated HTTP over paired sockets. Three test clients received all 187 distinct display frames each at 13.35 FPS. At mixed speeds they received all 126, 128 and 92 published frames respectively at 9.04, 9.18 and 6.58 FPS. Readers released, no failed reads and post-logout access was denied. These measure delivery to test clients. Actual browser rendering, live latency, sustained load and real camera behavior after the change remain unverified. Keep L06-02 open.

## Exact next step

Stop the previous desktop viewer with **q** if still running. Launch `.venv/bin/python src/camera_viewer.py --web`, refresh the dashboard and sign in for this run. Compare movement with the desktop, enlarge each camera and return by close button and Escape. Check whether all live tiles remain visible immediately and note any real stale warnings or resource pressure. Then continue the formal baseline below.

Run `.venv/bin/python src/camera_viewer.py --all --duration 600` on the authorized LAN. Observe warning age and recovery, including in focus view. Record first frames, FPS, failures, latency, CPU, memory pressure, swap, power and sleep conditions. Verify shutdown. After the playback check passes, test `--channels 1 2 --detect` and then `--all --detect`. Measure per-channel AI result age, processed samples, gaps, playback speed, memory pressure and shutdown. Keep simultaneous AI verification open until all three feeds deliver fresh results.

### Channel 1 measurements

### Step 1 — Standard playback latency test

- Run `.venv/bin/python src/camera_viewer.py --channel 1`.
- Place a running stopwatch where the authorized camera can see it clearly.
- Compare the real stopwatch with its displayed value in the viewer.
- Record at least five latency observations.
- Calculate minimum, maximum and average observed latency.
- Press `q` and verify clean shutdown.

### Step 2 — AI-enabled resource and latency test

- Record power connection, sleep conditions and initial memory pressure.
- Run `.venv/bin/python src/camera_viewer.py --channel 1 --detect --duration 600`.
- Repeat the stopwatch comparison with detection enabled.
- Monitor CPU usage for the viewer and detection worker.
- Monitor memory pressure, compressed memory and swap usage.
- Confirm that person bounding boxes update during movement.
- Confirm that labels and confidence scores are displayed correctly.
- Observe whether detection results disappear when the person leaves the view.
- Record playback statistics and verify viewer and worker shutdown.

### Step 3 — Review results

- Compare standard playback and AI-enabled playback.
- Evaluate additional CPU, memory and latency costs.
- Identify performance bottlenecks.
- Decide whether detection optimization is needed before increasing the workload.
- Update `PROGRESS.md`, `CHANGELOG.md` and relevant troubleshooting evidence.
- Update `FEATURE_TRACKER.md` only when the applicable acceptance criteria have been verified.

## Milestone acceptance checks

- One RTSP channel opens and displays video in Python without exposing credentials.
- Run an initial 10-minute stability test and document frame failures, observed latency and resource usage.
- Increase duration before declaring long-term reliability.
- Test graceful shutdown, then add automatic reconnection and verify with a controlled interruption that does not change router settings or affect other devices unnecessarily.
- Benchmark a lightweight detector on a sample of authorized daytime and nighttime footage after the prerequisite checks are complete.
- Verify resource consumption on the 8 GB M1 before increasing resolution, frame rate or simultaneous stream count.

## Session update template

- Date and version/commit:
- Milestone and feature IDs:
- Completed work:
- Tests and observed evidence:
- Failed tests / open problems:
- Architecture decisions or changes:
- Next exact action:
- Files updated:

Keep this file concise and current. Preserve older milestones in CHANGELOG.md.
