# Master feature tracker
Last updated: 2026-12-11 | Project version: 0.0.0 (planning baseline)

## Tracking rules
- [x] means completion criteria have been met and evidence recorded. User-reported prerequisite tests are explicitly identified.
- [ ] means not yet implemented or not yet verified. Use PROGRESS.md for in-progress and blocked work.
- Keep stable feature IDs. Do not mark a roadmap feature done solely because VLC can play a stream.
- Update this file, PROGRESS.md, CHANGELOG.md and relevant test/architecture records together.

## Status summary
Application roadmap: **0 / 172** verified features. Camera connection prerequisites below are user-reported successes, not independent application tests.

## Prerequisites (user-reported)
- [x] P-01 Identify camera IP address and verify MAC address.
- [x] P-02 Scan local camera ports.
- [x] P-03 Retrieve security code and set local device password.
- [x] P-04 Authenticate to RTSP and play channels 1, 2 and 3 individually in VLC (low-resolution stream).
- [ ] P-05 Confirm macOS version, RAM, Python version and Git availability.
- [ ] P-06 Initialize local Git repository and commit documentation baseline.

## First release checklist — Version 1.0
This is a release gate, not an additional feature count. Several items overlap the numbered roadmap.
- [ ] Check MacBook specs and installed development tools (P-05).
- [ ] Create and initialize project folder and Git (P-06).
- [ ] Create isolated Python environment and install only essential dependencies.
- [ ] Connect one RTSP stream to Python, display live video and test stability (L01-01, L01-02 partial).
- [ ] Install a lightweight detector, test person and vehicle detection, and benchmark CPU/GPU/RAM (L02).
- [ ] Run all three streams concurrently and test stability (L01-01, L01-02).
- [ ] Save event photos and write timestamped records to SQLite (L04-05, L04-06).
- [ ] Test automatic reconnection (L01-08).
- [ ] Send a mobile notification (L05-01).
- [ ] Complete documented integration and regression tests before tagging v1.0.0.

## Level 1 — Camera infrastructure (11 features)

- [ ] L01-01 — Connect all three RTSP channels to the application.
- [ ] L01-02 — Display simultaneous live feeds.
- [ ] L01-03 — Assign camera names and locations.
- [ ] L01-04 — High- and low-resolution streaming.
- [ ] L01-05 — Manual photography and screenshots.
- [ ] L01-06 — Manual video recording.
- [ ] L01-07 — Camera connection status.
- [ ] L01-08 — Automatic reconnection.
- [ ] L01-09 — ONVIF integration.
- [ ] L01-10 — Pan, tilt and zoom control where supported.
- [ ] L01-11 — Camera position presets.

## Level 2 — AI computer vision (14 features)

- [ ] L02-01 — Human detection.
- [ ] L02-02 — Car detection.
- [ ] L02-03 — Motorcycle detection.
- [ ] L02-04 — Bicycle detection.
- [ ] L02-05 — Truck detection.
- [ ] L02-06 — Animal detection.
- [ ] L02-07 — Common object recognition.
- [ ] L02-08 — Multiple object detection.
- [ ] L02-09 — Bounding boxes and labels.
- [ ] L02-10 — Detection confidence scores.
- [ ] L02-11 — Anonymous object tracking within camera views.
- [ ] L02-12 — False detection reduction.
- [ ] L02-13 — Daytime and nighttime detection optimization.
- [ ] L02-14 — Apple Silicon hardware acceleration.

## Level 3 — Intelligent security (17 features)

- [ ] L03-01 — Virtual security zones.
- [ ] L03-02 — Restricted-area entry detection.
- [ ] L03-03 — Entry and exit detection.
- [ ] L03-04 — People counting.
- [ ] L03-05 — Vehicle counting.
- [ ] L03-06 — Direction-of-movement detection.
- [ ] L03-07 — Prolonged presence detection.
- [ ] L03-08 — Running detection.
- [ ] L03-09 — Fall detection.
- [ ] L03-10 — Package delivery detection.
- [ ] L03-11 — Object placement and removal detection.
- [ ] L03-12 — Nighttime security monitoring.
- [ ] L03-13 — Camera obstruction detection.
- [ ] L03-14 — Camera connection failure detection.
- [ ] L03-15 — Scheduled security modes.
- [ ] L03-16 — Configurable security rules.
- [ ] L03-17 — Event prioritization.

## Level 4 — Recording and long-term memory (15 features)

- [ ] L04-01 — Automatic event-based recording.
- [ ] L04-02 — Optional continuous recording.
- [ ] L04-03 — Pre-event recording buffer.
- [ ] L04-04 — Post-event recording.
- [ ] L04-05 — Automatic event photographs.
- [ ] L04-06 — Timestamped event database.
- [ ] L04-07 — Event categorization.
- [ ] L04-08 — Search by date, time, camera and event type.
- [ ] L04-09 — Historical activity timeline.
- [ ] L04-10 — Calendar-based recording history.
- [ ] L04-11 — Downloadable recordings.
- [ ] L04-12 — Automatic storage management.
- [ ] L04-13 — Recording retention policies.
- [ ] L04-14 — Protected important recordings.
- [ ] L04-15 — Database backup and recovery.

## Level 5 — Intelligent notifications (12 features)

- [ ] L05-01 — Mobile security notifications.
- [ ] L05-02 — Telegram bot integration.
- [ ] L05-03 — Photographs attached to alerts.
- [ ] L05-04 — Short video clips attached to alerts.
- [ ] L05-05 — AI-generated alert descriptions.
- [ ] L05-06 — Different notification priorities.
- [ ] L05-07 — Custom notification rules.
- [ ] L05-08 — Duplicate alert prevention.
- [ ] L05-09 — Notification cooldown periods.
- [ ] L05-10 — Daily security reports.
- [ ] L05-11 — Weekly security reports.
- [ ] L05-12 — System failure notifications.

## Level 6 — Professional dashboard and cloud infrastructure (19 features)

- [ ] L06-01 — Modern surveillance dashboard.
- [ ] L06-02 — Three-channel live monitoring interface.
- [ ] L06-03 — Mobile-responsive website.
- [ ] L06-04 — Secure authentication.
- [ ] L06-05 — Remote access.
- [ ] L06-06 — Cloud event database.
- [ ] L06-07 — Cloud photograph storage.
- [ ] L06-08 — Optional cloud video storage.
- [ ] L06-09 — People and vehicle statistics.
- [ ] L06-10 — Activity heatmaps.
- [ ] L06-11 — Daily, weekly and monthly graphs.
- [ ] L06-12 — Camera health monitoring.
- [ ] L06-13 — CPU, GPU and RAM monitoring.
- [ ] L06-14 — Storage consumption monitoring.
- [ ] L06-15 — Searchable event history.
- [ ] L06-16 — Notification management.
- [ ] L06-17 — Configurable detection settings.
- [ ] L06-18 — Cloud synchronization.
- [ ] L06-19 — Encrypted communication.

## Level 7 — Advanced multimodal AI (17 features)

- [ ] L07-01 — Vision-language model integration.
- [ ] L07-02 — AI-generated image descriptions.
- [ ] L07-03 — AI-generated event descriptions.
- [ ] L07-04 — Video clip understanding.
- [ ] L07-05 — Human activity recognition.
- [ ] L07-06 — Video summarization.
- [ ] L07-07 — Natural-language video search.
- [ ] L07-08 — Video RAG.
- [ ] L07-09 — Semantic event search.
- [ ] L07-10 — Vector database integration.
- [ ] L07-11 — Unusual activity detection.
- [ ] L07-12 — Activity pattern analysis.
- [ ] L07-13 — Comparisons between different days.
- [ ] L07-14 — Context-aware event interpretation.
- [ ] L07-15 — Detailed automated security reports.
- [ ] L07-16 — Evidence-based answers linked to recordings.
- [ ] L07-17 — Local and cloud AI model integration.

## Level 8 — Personal JARVIS-style AI assistant (14 features)

- [ ] L08-01 — Intelligent chat interface.
- [ ] L08-02 — Voice-controlled assistant.
- [ ] L08-03 — Speech-to-text.
- [ ] L08-04 — Text-to-speech.
- [ ] L08-05 — English and Urdu interaction.
- [ ] L08-06 — Questions about current camera activity.
- [ ] L08-07 — Questions about historical camera footage.
- [ ] L08-08 — Voice-controlled camera selection.
- [ ] L08-09 — Voice-controlled recording retrieval.
- [ ] L08-10 — Voice-controlled supported camera movements.
- [ ] L08-11 — Daily activity briefings.
- [ ] L08-12 — Contextual conversational memory.
- [ ] L08-13 — AI tool calling.
- [ ] L08-14 — User preference management.

## Level 9 — Physical AI and smart home automation (18 features)

- [ ] L09-01 — Smart light integration.
- [ ] L09-02 — Smart plug integration.
- [ ] L09-03 — Smart speaker integration.
- [ ] L09-04 — Automatic outdoor lighting.
- [ ] L09-05 — Visitor announcements.
- [ ] L09-06 — Vehicle-triggered lighting.
- [ ] L09-07 — Occupancy-based automation.
- [ ] L09-08 — Delivery-triggered actions.
- [ ] L09-09 — Home, away and sleep modes.
- [ ] L09-10 — Time-based automation.
- [ ] L09-11 — Camera and sensor fusion.
- [ ] L09-12 — Door sensor integration.
- [ ] L09-13 — Environmental sensor integration.
- [ ] L09-14 — Home Assistant integration.
- [ ] L09-15 — MQTT communication.
- [ ] L09-16 — n8n workflow integration.
- [ ] L09-17 — Manual override of automated actions.
- [ ] L09-18 — Human confirmation for sensitive actions.

## Level 10 — Autonomous agentic AI (19 features)

- [ ] L10-01 — Event-driven AI agents.
- [ ] L10-02 — AI agent orchestration.
- [ ] L10-03 — Vision analysis agent.
- [ ] L10-04 — Security event analysis agent.
- [ ] L10-05 — Memory retrieval agent.
- [ ] L10-06 — Reporting agent.
- [ ] L10-07 — System health agent.
- [ ] L10-08 — Smart home automation agent.
- [ ] L10-09 — Multi-step reasoning.
- [ ] L10-10 — Context-aware decision-making.
- [ ] L10-11 — Long-term event memory.
- [ ] L10-12 — Automated reports.
- [ ] L10-13 — Automated system health checks.
- [ ] L10-14 — Recovery from software failures.
- [ ] L10-15 — Resource-aware AI processing.
- [ ] L10-16 — Dynamic selection of local and cloud models.
- [ ] L10-17 — Offline operation where possible.
- [ ] L10-18 — Human approval for sensitive decisions.
- [ ] L10-19 — AI decision audit logs.

## Level 11 — Future experimental upgrades (16 features)

Experimental only; defer until the core system is stable.

- [ ] L11-01 — Advanced pose estimation.
- [ ] L11-02 — Improved activity recognition.
- [ ] L11-03 — Visible smoke and fire detection as supplementary alerts.
- [ ] L11-04 — Privacy-preserving occupancy analysis.
- [ ] L11-05 — Open-vocabulary object detection.
- [ ] L11-06 — Custom-trained computer vision models.
- [ ] L11-07 — Camera scene change analysis.
- [ ] L11-08 — Digital representation of monitored areas.
- [ ] L11-09 — Integration with additional IoT sensors.
- [ ] L11-10 — Advanced environmental understanding.
- [ ] L11-11 — Event prediction experiments.
- [ ] L11-12 — Dedicated low-power AI server.
- [ ] L11-13 — Hardware accelerator integration.
- [ ] L11-14 — Scalable multi-camera architecture.
- [ ] L11-15 — Advanced edge-cloud processing.
- [ ] L11-16 — Local AI model fine-tuning where practical.
