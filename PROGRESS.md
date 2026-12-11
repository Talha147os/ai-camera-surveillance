# Development progress

**Last updated:** 2026-12-11  
**Current version:** 0.0.0 — documentation baseline; no application built  
**Current milestone:** Level 1 preparation / Version 1.0 foundation

## Completed prerequisites (owner-reported)

| Task | Evidence | Verification scope |
| --- | --- | --- |
| Camera discovery | Owner matched local IP and MAC in network tools | Local device identified; no credential stored here |
| Network port scan | Owner reported 80, 554 and 8086 open | Port availability only |
| Local camera password | Owner found security code and successfully set a new device password | Local authentication configured; value deliberately omitted |
| RTSP playback | Owner reported channels 1, 2 and 3 working in VLC | Individual low-resolution feeds; not simultaneous Python playback |

Source: existing project roadmap and prior conversation. These tests were performed/reported by the owner, not independently repeated by the assistant.

## Documentation prepared

Six master Markdown documents and a `.gitignore` starter file have been prepared. The downloadable bundle is not yet confirmed to be extracted, committed or uploaded into the project by the owner. No application code has been created.

## Unknowns and blockers

- MacBook RAM, macOS version, native architecture and Python/Git availability.
- High-resolution stream support and exact channel-to-lens mapping.
- Simultaneous stream stability, codecs, frame rate, actual bandwidth and latency.
- ONVIF endpoint and PTZ support (advertised profile is not proof of every capability).
- Actual detection throughput, temperature, memory usage, storage budget and long-running reliability.
- Camera credentials are intentionally not recorded in these files.

## Exact next step

1. Extract the documentation bundle in a local project directory and open Terminal there.
2. Run the following read-only checks:

```sh
pwd
uname -m
sw_vers
sysctl -n hw.memsize
python3 --version
git --version
```

3. Share only the non-sensitive command output. RAM values are in bytes (8589934592 = 8 GiB; 17179869184 = 16 GiB).
4. Initialize and commit the documentation using the README instructions once Git is available.
5. Select a compatible native Python version, create an isolated environment, and test a single low-resolution stream using credentials entered locally. Do not introduce AI, cloud services or smart-home integrations until the basic stream is stable.

## Upcoming milestone acceptance checks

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
