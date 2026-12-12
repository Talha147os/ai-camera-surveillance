# AI Camera Surveillance & Intelligent Home Assistant

**Version:** 0.0.0 (development prototype)

**Status:** Single-channel RTSP viewer with optional person and motorcycle detection.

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

## Workflow for every development session

1. Read PROGRESS.md, FEATURE_TRACKER.md and ARCHITECTURE.md before changing code.
2. Work on one milestone; use small, reversible changes and Git commits.
3. Test the new feature and previously working functionality. Record evidence, dates and limitations without exposing private footage or credentials.
4. Update the feature tracker, progress, changelog, README (if setup changes), architecture (if design changes), and troubleshooting (if relevant).
5. Keep the Git repository as the canonical source. Upload refreshed, sanitized copies of the six Markdown files to the ChatGPT project when needed, removing stale duplicate references. The copies are not automatically synchronized.

## Privacy and safety

Monitor authorized areas, minimize capture and retention, protect recordings and local credentials, and never expose RTSP ports directly to the internet. Use private authenticated access for remote viewing. Cloud upload of media is opt-in. AI alerts are advisory, not verified facts or a replacement for dedicated safety sensors. Sensitive physical actions require human approval.

See PROGRESS.md for the exact next step.
