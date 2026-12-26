# AI Camera Surveillance & Intelligent Home Assistant

**Version:** 0.0.0 (development prototype)

**Status:** Local RTSP viewer with optional local AI on Channel 1 or a combined preview.

**Goal:** Build a private, modular, multimodal surveillance and home assistant, progressing from stable live video to local detection, event memory, remote alerts, video search, voice interaction and approved smart-home actions.

## Hardware and constraints

- MacBook Pro M1 (2020); RAM, macOS and Python version not yet recorded.
- Imou camera system with three RTSP channels; the owner reports all three play individually in VLC using subtype 1.
- Local Wi-Fi; RTSP port 554. HTTP 80 and 8086 were also reported open.
- ONVIF Profile T is advertised on packaging; actual ONVIF support, PTZ and presets have not been tested.
- Imou Life app and local device authentication are already working.
- Prefer free/open-source software and free cloud tiers. Verify compatibility, licenses, quotas and costs before choosing dependencies or cloud services.

RTSP format (placeholders only):

```text
rtsp://admin:PASSWORD@CAMERA-IP:554/cam/realmonitor?channel=1&subtype=1
```

Channels 1, 2 and 3 were reported working individually. The exact channel-to-lens mapping and high-resolution subtype 0 remain unverified. Do not commit real URLs, passwords, tokens, screenshots or footage.

## Documentation

| File | Purpose |
| --- | --- |
| README.md | Project overview and startup instructions |
| FEATURE_TRACKER.md | 11-level roadmap, prerequisite checks and release gates |
| PROGRESS.md | Current milestone, evidence and next action |
| ARCHITECTURE.md | Proposed modules, interfaces and security decisions |
| CHANGELOG.md | History of changes and releases |
| TROUBLESHOOTING.md | Symptoms, fixes and verified outcomes |
| .gitignore | Excludes common secrets, footage, local databases and generated files |

## Local setup (macOS)

Extract the starter archive and keep the folder in a local development directory (for example, `~/Developer/ai-camera-surveillance`). Open Terminal, type `cd `, drag the extracted folder into Terminal, then press Return. Confirm you are in the intended directory:

```sh
pwd
ls -la
uname -m
sw_vers
sysctl -n hw.memsize
python3 --version
git --version
```

If Git or Python triggers an Apple Command Line Tools prompt, note it; do not install unrelated dependencies yet. Once Git works and this is the intended new project directory:

```sh
git init
git add -- README.md FEATURE_TRACKER.md PROGRESS.md ARCHITECTURE.md CHANGELOG.md TROUBLESHOOTING.md .gitignore
git status --short
```

Review the staged file list before committing. It should contain only the seven starter files. Then run:

```sh
git commit -m "Initialize surveillance project documentation"
```

If Git asks for author identity, set a suitable name and email for this repository only using `git config user.name` and `git config user.email`; do not publish the repository. Git is local and does not require a GitHub account. If there is already a repository, review its status and do not overwrite or reinitialize an unrelated repository.

## Running the application

Run these commands from the checkout using the project's existing Python environment.

```sh
.venv/bin/python src/camera_viewer.py --channel 1
```

Add `--detect` to show local RF-DETR XL detection boxes and confidence scores for people and motorcycles on Channel 1.

```sh
.venv/bin/python src/camera_viewer.py --channel 1 --detect
```

The detector uses its separate Python environment at `~/Documents/ai-camera-surveillance-samples/.venv-rfdetr-xl` and the cached checkpoint at `~/.cache/roboflow/models/rf-detr-xlarge.pth`. Detection starts with the latest frame and samples at most once a second. The viewer clears the boxes when the stream drops.

Enter the camera address, username and password at the hidden terminal prompts. Press `q` in the preview window to close it. For a timed test, add `--duration 600` for ten minutes of playback.

### Combined camera monitor

Run from the checkout. All channels use the same device and one set of hidden prompts. The monitor opens the low-resolution streams with local playback and status by default.

```sh
.venv/bin/python src/camera_viewer.py --all
```

- Start with a pair using `--channels 1 2` in place of `--all`. You can select any two distinct channels.
- Optionally add `--names Gate Porch Driveway` to `--all`. Use short public labels, one per channel in display order.
- Click a tile or press its channel number to enlarge it. Click again or press `0` for the grid. Press `q` or Esc to close.
- After three seconds without a new frame, the grid and enlarged view show **STALE** and the age of the last image. A retry shows a warning immediately. The last frame clears when retries run out. Closing during a blocked operation may take longer with the 12-second open and 6-second read timeouts.
- FPS measures decoded frames. Frame age measures how long ago a frame arrived at this Mac. Use a visible stopwatch to measure end-to-end camera delay.
- `--duration 600` starts the ten-minute timer when the first feed delivers a frame. Check that all feeds are live before interpreting results. The exit summary reports each reader's time to first frame, decoded frames, average FPS and failures.
- For offline checks, run `.venv/bin/python -m unittest discover -s tests -v`.

### Private web dashboard and local AI

From the project terminal, review retained events without opening a camera.

```sh
.venv/bin/python src/camera_viewer.py --review --web --local-ai
```

Choose a separate dashboard passphrase in Terminal, then open [Camera desk](http://127.0.0.1:8765/). Omit `--local-ai` on a Mac without the optional private model installation. Use **Events** to analyze a saved event and **AI search** to open matching evidence. Stop review with Ctrl-C.

For three live channels, run `.venv/bin/python src/camera_viewer.py --web`. Add `--detect` for the shared detector and session filters. Recording stays off by default. See [browser use and private access](WEB.md), [local vision and search](AI.md) and [optional encrypted backups](SYNC.md).

### Analytics, notifications, camera controls and recording

See [the local operating guide](GUIDE.md) for setup, commands, limitations and private storage management.

- Use `.venv/bin/python src/camera_viewer.py --review` to inspect local history without camera access. Press **a** for analytics and **c** for the recording calendar.
- For the live three-camera dashboard, use `.venv/bin/python src/camera_viewer.py --dashboard --detect`. Add `--advanced --night` for experimental scene checks and low-light processing. Review all candidate alerts yourself.
- Manual capture, rotating segments, Telegram delivery, external storage and camera control require separate choices. Check the guide before enabling them. The original single-camera, grid and event recording paths remain available.

### Local security dashboard

Run `.venv/bin/python src/camera_viewer.py --dashboard` in the project terminal for all three cameras and recent events. Enter the camera login only at the hidden prompts. This mode reads existing history. It does not start AI, save alerts or record media by default.

To enable all event features for authorized views, configure rules per channel and run the following command.

```sh
.venv/bin/python src/camera_viewer.py --dashboard --detect --rules --save-events --snapshots --clips
```

Use `.venv/bin/python src/camera_viewer.py --review` by itself to browse local history without starting the cameras, detector or recording. No browser or network listener is required.

- Click a camera or press 1, 2 or 3 to enlarge it. Click again or press 0 for the grid. The focused view retains zone and rule controls when enabled.
- The fourth tile refreshes recent events every three seconds. Press H to switch between events and health. Press E or click an event to open review. Use lowercase keys.
- Click the camera or event filter repeatedly to cycle choices. Click Search or press /, type a zone, object, local date (YYYY-MM-DD) or time (HH:MM), then Enter. Esc cancels typing. Use Older and Newer to page through matches. Refresh returns to the first page.
- Click an event to preview its snapshot. Select Play or press Space to start or pause a clip. Click the progress bar to seek. Select Snapshot to return to the image. Use Reload media when a new clip finishes saving.
- Back to live or Esc returns to the grid. Live capture and any enabled recording continue during review. Q exits outside text entry. Anyone with access to the unlocked desktop can view history. Keep the screen private.

### Automatic event snapshots and clips

For authorized fixed views, configure a rule on each camera. Start both media features with the following command.

```sh
.venv/bin/python src/camera_viewer.py --all --detect --rules --save-events --snapshots --clips
```

Use either media flag alone with event saving, or omit both to leave media capture off. Only alerts that pass cooldown trigger saves. Rules matching the same camera sample share files. The JPEG shows the analyzed frame. The silent MJPEG AVI samples up to four frames per second and targets two seconds before and five seconds after that frame. Both outputs fit within 640 by 360. A clip can be shorter during startup, stalls, reconnects or shutdown. Gaps may repeat a nearby sample. The files show the **whole camera image**, including excluded areas. No overlay, audio, continuous recording or upload is added.

Find available files locally with `.venv/bin/python src/event_history.py --media`. Add `--id 12` to look up event 12. Allow time for a clip to finish. Open a listed file in a compatible local player. Paths and media are private.

Media lives under `~/Library/Application Support/AI Camera Surveillance/media`. Owner-only permissions do not encrypt files. Use FileVault. The recorder removes its oldest managed files to stay within 128 MiB of published media. It checks for 2 GiB of free space plus staging headroom before writing. Files older than 24 hours are removed on recorder startup, on publication and during periodic cleanup while enabled. They can remain while stopped. Closing the app does not erase them. To delete earlier, stop the viewer, then remove the desired JPEG or AVI files in that folder. Deleting files preserves the event rows. Metadata retention is separate.

### Searchable local alert history

Run `.venv/bin/python src/camera_viewer.py --all --detect --rules --save-events` to save alerts from all three cameras. A pair also works. Configure rules on each camera first or use the editor during playback. Only matches that pass cooldown are stored, including those on hidden tiles. Each matching rule produces its own row. Without the save flag the viewer leaves history alone.

Search in a second terminal or after playback ends. No camera login is required.

```sh
.venv/bin/python src/event_history.py
.venv/bin/python src/event_history.py --channel 2 --event entry --object person
.venv/bin/python src/event_history.py --zone gate --date 2026-12-26
.venv/bin/python src/event_history.py --since 2026-12-26T08:00 --until 2026-12-26T10:00
```

The timeline shows the newest 30 alerts first. Combine filters, use `--limit 30 --offset 30` for the next page or `--help` for choices. Use local dates and times. The start is inclusive and the end exclusive. Event types are `entry`, `exit`, `loiter`, `cross+` and `cross-`. Searches by zone use a case-insensitive substring. Object labels are individual classes.

The private file `~/Library/Application Support/AI Camera Surveillance/events.sqlite3` contains an event ID, alert time, channel number, zone name, event type, object class and any loiter threshold. Use non-sensitive zone names. The database can also hold an optional media key. It contains no frames, credentials, addresses or track IDs. Keep results private. File permissions restrict access to the owner. SQLite itself is unencrypted.

The writer keeps the latest 10,000 events for up to 30 days. Older rows are hidden from searches and purged when saving starts, on writes and hourly while running. When stopped, expired rows can remain on disk until the next saving session. To erase metadata (saved images and clips are separate), close every viewer and history search first, then remove only the events.sqlite3 database from that folder. Keep zones.json to retain rules.

### Local rule alerts

Use `.venv/bin/python src/camera_viewer.py --all --detect --rules` for three cameras. A pair also works. This includes the zone editor. Rules are off when the flag is omitted. No rules are preconfigured.

1. Enlarge one camera and save an area or line as described below. Press `r` and use `n` to select the shape.
2. Cycle `e` for area entry, exit or loitering, or line +, - or either direction. Use `t` for a class, vehicle group, animal group or any supported object. Use `s` for loiter duration and `c` for cooldown. Read the New row before saving.
3. Enter adds the rule. Reopen with `r` to review up to six per shape. Use `d` then Enter to remove the last rule from the selected shape. Esc cancels. Repeat independently per camera. Deleting a shape deletes its rules.

For example, select a driveway area, leave Entry selected, press `t` once for vehicles and press Enter. A tracked vehicle moving from outside to inside triggers a four-second banner. The latest batch shows one alert and a count of additional matches. Alerts on hidden tiles can expire while another view is enlarged. History is off unless you add `--save-events`.

Entry and exit require a continuous track on both sides. A person first seen inside can trigger loitering after continuous presence. Missed detections, exclusions, edits and gaps of two seconds or longer break continuity. Loiter fires once per visit. Cooldown suppresses subsequent matches across objects for that rule on that camera. Suppressed events are discarded. Camera edits reset its cooldowns. Treat alerts as advisory.

### Saved areas and crossing lines

Run `.venv/bin/python src/camera_viewer.py --all --detect --zones` or select a pair with `--channels 1 2` in place of `--all`. Use a fixed view. Click a camera to enlarge it.

1. Press lowercase `p` for an area, `x` for an exclusion or `l` for a line.
2. Click 3–32 polygon corners in order, or two line endpoints. Avoid crossing edges and redundant corners. Backspace undoes a point. Press Enter, type a unique short name starting with a letter or digit, then press Enter again to save. Esc cancels.
3. Press `d` then Enter to remove the last shape on that camera. Use `0` for the grid and `q` to quit outside editing.

Green areas show current object counts. Red exclusions suppress boxes and counts by bottom center. They do not hide video or prevent inference. Blue arrows show session crossings. Facing along the arrow, + goes from left to right and - goes the other way. Counts are approximate and can miss fast movement or tracker changes. Check all shapes after moving a camera.

Up to 16 shapes per channel persist in `~/Library/Application Support/AI Camera Surveillance/zones.json`. Geometry, names, channel numbers, shape types and optional rule settings are saved. Use non-sensitive labels. The existing `--zone` rectangle is separate.

### Shared detection for two or three channels

After verifying stable playback, add `--detect` to the combined monitor. Start with a pair, then check all three.

```sh
.venv/bin/python src/camera_viewer.py --channels 1 2 --detect
.venv/bin/python src/camera_viewer.py --all --detect
```

One RF-DETR XL process serves all live feeds. Each channel can submit up to one sample per second. Its last pending sample is replaced when newer frames arrive. A busy model may process fewer samples. Enlarging a camera keeps other feeds scheduled. IDs are local to each channel.

- **AI Active** shows the sample age. Empty results are valid. The tile FPS refers to video decoding.
- **Loading**, **Delayed** and **Unavailable** indicate that current detections are missing. The preview continues when the model cannot start. Check the existing detector environment and cached weights if unavailable.
- The exit summary includes fresh results and the longest gap between accepted sample timestamps per channel within a connection. A gap of zero with fewer than two samples is inconclusive.
- Motion, zones, rules and counters use the single-channel viewer. The combined view draws class labels, confidence and temporary track IDs.

## Workflow for every development session

1. Read PROGRESS.md, FEATURE_TRACKER.md and ARCHITECTURE.md before changing code.
2. Work on one milestone; use small, reversible changes and Git commits.
3. Test the new feature and previously working functionality. Record evidence, dates and limitations without exposing private footage or credentials.
4. Update the feature tracker, progress, changelog, README (if setup changes), architecture (if design changes), and troubleshooting (if relevant).
5. Keep the Git repository as the canonical source. Upload refreshed, sanitized copies of the six Markdown files to the ChatGPT project when needed, removing stale duplicate references. The copies are not automatically synchronized.

## Privacy and safety

Monitor authorized areas, minimize capture and retention, protect recordings and local credentials, and never expose RTSP ports directly to the internet. Use private authenticated access for remote viewing. Cloud upload of media is opt-in. AI alerts are advisory, not verified facts or a replacement for dedicated safety sensors. Sensitive physical actions require human approval.

See PROGRESS.md for the exact next step.
