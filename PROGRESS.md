# Development progress

**Last updated:** 2026-12-19

**Current version:** 0.0.0 — Prototype in development
**Current milestone:** Level 1 — Camera Infrastructure and Level 2 — AI Computer Vision prototype
**Latest confirmed GitHub commit:** `234057b` — Add RF-DETR XL live detection for Channel 1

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

## Exact next step

Measure Channel 1 end-to-end video latency and AI resource consumption before expanding the system.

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