# Development progress

**Last updated:** 2026-12-12

**Current version:** 0.0.0 — Level 1 prototype in development  
**Current milestone:** Level 1 — Camera Infrastructure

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
- Owner-run result: 600.1 seconds of live playback, 8,427 frames displayed, 0 read failures, and no observed freezes
- Average display rate: 14.0 FPS
- Time to first decoded frame: 2.42 seconds
- Shutdown: The viewer closed at the requested duration. Pressing `q` closed it with exit status `0`. Pressing Ctrl+C closed it with exit status `130`.
- Follow-up: The resource test below covers CPU and memory. End-to-end video latency is pending.

## Level 1 — Channel 1 reconnection

- Test date: 2026-12-11
- During the Mac-only Wi-Fi test, channel 1 lost the stream twice. Live low-resolution video resumed on the first retry each time.
- After recovery, pressing `q` closed the viewer with exit status `0`.
- Live retry limit verified: with the Mac’s Wi-Fi off, the viewer logged attempts 1/3, 2/3, and 3/3, then reported `Reconnect limit reached`, closed on its own, and returned exit status `1`. Wi-Fi was restored after the test.

## Level 1 — Channel 1 resource test

- Test date: 2026-12-11. Low-resolution channel 1 on the Apple M1 MacBook Pro.
- Playback: 600.2 seconds, 8,212 frames, 13.7 FPS, and 2.66 seconds to first decoded frame. There was one read failure. Playback resumed on the first retry and the viewer closed on schedule.
- Full-command CPU (`/usr/bin/time -l`): 49.36 seconds user and 17.86 seconds system, totaling 67.22 CPU seconds over 626.82 elapsed seconds, about 10.7% of one core. The elapsed time includes startup and credential entry.
- Full-command peak resident memory: 123.6 MiB (`/usr/bin/time -l`).
- Live process samples (`ps`): 16 readings at roughly 10-second intervals over the final 150.3 seconds of sampling. Observed CPU was 6.7–13.6% and resident memory was 37.8–45.2 MiB.
- End-to-end video latency remains to be measured with a stopwatch visible in the camera feed.

## 2026-12-12 — Saved-frame RF-DETR XL prototype

- Added `RFDetrDetector` in `src/rfdetr_detector.py` for L02-01, L02-03, L02-09 and L02-10. One model instance accepts successive Pillow images and returns person and motorcycle labels, confidence scores and boxes in original-image pixels. The experiment uses a 0.25 cutoff and returns raw detections.
- Tested on the 8 GB M1 using the separate Python 3.14.3 detector environment, RF-DETR 1.13.1, RF-DETR Plus 1.3.1, PyTorch 2.15.0 and the cached XL weights. Two local frames passed in one MPS process. The first yielded a person (95.7%) and a motorcycle (89.4%). The second yielded two people (85.9% and 61.3%), including after conversion from RGBA. All boxes were within the image bounds. A missing checkpoint raised an error before model loading.
- The existing viewer entry point passed `.venv/bin/python src/camera_viewer.py --help`. Live detection, background-worker shutdown, sustained resource use and stopwatch latency remain to be verified.

## 2026-12-12 — Optional Channel 1 detection

- Added `--detect` in the viewer for L02-01, L02-03, L02-09 and L02-10. RF-DETR XL runs in the existing separate Python 3.14.3 environment on MPS. It samples at most one frame per second, keeps one pending frame and expires results after two seconds or when the stream disconnects. Duplicate-box filtering remains experimental.
- The viewer CLI's saved-clip smoke test used a paced local capture on the 8 GB M1 with RF-DETR 1.13.1, RF-DETR Plus 1.3.1 and PyTorch 2.15.0. It drew both labels while playback continued. A simulated read failure cleared the overlay, and detection resumed after reconnect. The `q` path released the capture and reaped the worker. Invalid channel and address, failed open/read and redacted diagnostics also passed. The synthetic worker tests verified frame replacement, expiry and shutdown during initialization and inference.
- The macOS OpenCV window displayed a synthetic detection with the same viewer CLI at --channel 1 --detect --duration 45. The timed run drew 663 frames with zero fixture read failures and closed cleanly.
- Live Channel 1 detection, sustained resource use and stopwatch latency remain pending.

## Unknowns and blockers

- High-resolution stream support and exact channel-to-lens mapping.
- Simultaneous stream stability, stream codecs, source frame rate, bandwidth, and end-to-end latency.
- ONVIF endpoint and PTZ support (advertised profile is not proof of every capability).
- Actual detection throughput, temperature, memory usage, storage budget and long-running reliability.
- Camera credentials are intentionally not recorded in these files.

## Exact next step

Run `.venv/bin/python src/camera_viewer.py --channel 1 --detect` on the authorized camera. Walk through the view and confirm the person box updates, then press `q` to verify shutdown. Run a ten-minute follow-up with `--duration 600` and record first-frame time, display rate, read failures, stopwatch latency, CPU and memory pressure.

The Level 1 stopwatch comparison on low-resolution Channel 1 remains pending.

## Milestone acceptance checks

- One RTSP channel opens and displays video in Python without exposing credentials.
- Run an initial 10-minute stability test; document frame failures, observed latency and resource usage. Increase duration before declaring long-term reliability.
- Test graceful shutdown, then add automatic reconnection and verify with a controlled interruption that does not change router settings or affect other devices unnecessarily.
- Only after this, benchmark a lightweight detector on a sample of authorized daytime and nighttime footage.

## Session update template

- Date and version/commit:
- Milestone and feature IDs:
- Completed work:
- Tests and observed evidence:
- Failed tests / open problems:
- Architecture decisions or changes:
- Next exact action:
- Files updated:

Keep this file concise and current; preserve older milestones in CHANGELOG.md.
