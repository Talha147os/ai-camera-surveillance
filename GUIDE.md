# Camera system · Phases 8 to 12

Use the VS Code terminal in the project checkout. Keep private prompts, camera details, media and history on your Mac. All examples assume the existing local Python environments. Start with the substream. None of these features requires a public web server.

## 8 · Analytics

```sh
.venv/bin/python src/camera_viewer.py --review
.venv/bin/python src/camera_viewer.py --dashboard --detect
```

Run one command at a time. Review needs no camera login. From the grid or review, press lowercase **a** for activity and **c** for the calendar. Press the same key again to return. In a focused camera, return to the grid with **0** first.

- Choose Today, 7 days or 30 days and click the camera selector to cycle channels. Bars count alert rows by local hour today or local date across the selected period. The peak hour combines matching alert rows by hour of day. Multiple rules can fire on one object.
- The three heatmaps show per-camera sample density during this session. They use the bottom center of each visible person and vehicle box after exclusions. Current counts are objects in the latest sample. A stationary subject can contribute many samples. The maps are normalized separately and cleared on exit. Review alone has no live counts.
- The bottom strip samples system CPU, available Apple GPU counters, approximate RAM (active, wired and compressed pages) and free space. Allow a second refresh for CPU. A missing counter displays --. Cross-check sustained load with Activity Monitor.

## 9 · Telegram and reports

Saving alerts is optional. Start the viewer with `--dashboard --detect --rules --save-events`, configure rules with **r** in a focused view, then run the separate relay in another terminal only if authorized to share alerts. It sends new events from this session to a single chat. Manual and continuous capture rows are excluded. No bot listener runs.

```sh
.venv/bin/python src/mobile_alerts.py --minimum important
```

Use a private chat that has started your bot. Enter the bot token and numeric destination ID at the hidden prompts. Confirm with SEND only after checking the destination. No token is written to disk. Stop with Ctrl-C. Messages include local time, channel, zone, event number, category and object. Use non-sensitive zone labels. Telegram receives this data outside the Mac.

- The default threshold is routine. Important includes entry, loitering, possible delivery, night activity, fast movement and unusual activity. Urgent includes camera outages, possible falls, obstruction and removal. Routine messages are silent. Matching channel, zone, event and object combinations have a 30-second cooldown.
- To allow attachments separately, add `--photos` and/or `--clips` to the relay. The viewer must also save the corresponding media. Images and silent AVI documents contain the full scene, including excluded areas. Media can arrive later or be unavailable. The relay waits up to 25 seconds for a file. Enabling alerts alone does not authorize file transfers.
- Use `--report daily` or `--report weekly` for a one-time summary. Use `--reports` to run the relay with a local 21:00 summary and an additional seven-day summary on Sunday. The Mac and relay must remain awake. Reports include the current partial day. Failed sends are reported locally. No historical backlog or guaranteed delivery.
- Offline and recovery events come from a running viewer with event saving enabled. Loss of the Mac, network or viewer can prevent delivery.

## 10 · Experimental scene alerts

```sh
.venv/bin/python src/camera_viewer.py --dashboard --detect --advanced --night --save-events
```

Advanced enables the zone and rule tools. Add `--snapshots --clips` to save event media. Even without a saved area, scene checks operate across the fixed view. Set exclusions for irrelevant regions. Exclusion polygons filter object centers and mask change detection, but never hide pixels in saved media.

| Signal | Evidence used |
| --- | --- |
| Running candidate | Repeated fast motion scaled by apparent person height |
| Fall candidate | A tall box becomes lower and wider and remains horizontal |
| Object placed or removed | One compact change stays for at least eight seconds or the original view returns for four seconds |
| Possible delivery | A recent nearby person plus a persistent scene change |
| Unusual activity | Four or more people for five seconds or one continuous track for 90 seconds |
| Obstruction | A nearly uniform or very low-detail frame for five seconds |
| Night presence | Person detected from 21:00 to 06:00 local time |

Each scene signal has a per-camera 60-second cooldown. The optional `--night` switch improves contrast on dim inference inputs. Original frames remain unchanged. These are approximate cues. Shadows, zoom, rain, tracking errors, gaps and camera movement can cause misses and false alarms. Delivery does not imply parcel identification. A fall alert requires human review. Never rely on this prototype for emergency response. Test daylight, night, false positives and missed events before relying on it.

## 11 · Camera controls

- `--main-stream` requests subtype 0 for the selected feed(s). First try one channel without AI after confirming available resources. Actual resolution depends on the camera. Detector inputs above 1920 by 1080 pixels in area exceed the current detector budget. Recording remains limited to 640 by 360. Prefer the default substream on the 8 GB Mac.
- To enable manual controls, run `.venv/bin/python src/camera_viewer.py --dashboard --manual`. Enlarge a camera and press **s** for a still or **v** to start or stop recording for that camera. Exit any editor first. The capture writer saves a private index independently of detection. Recording continues when switching views. Check the REC indicator. **q** closes and finalizes.
- Use `.venv/bin/python src/camera_control.py profiles` to check a known camera only. This separately prompts for a private IPv4 address and ONVIF credentials. Use the camera's configured service port with `--port`. HTTPS with certificate verification is the default. Only if explicitly choosing unencrypted transport on a trusted LAN, supply `--lan-http`. The client accepts same-host service responses only.
- For confirmed compatible profiles replace `profiles` with `presets`, `left`, `right`, `up`, `down`, `in`, `out`, `save`, `goto` or `stop`. Use the device's listed profile numbers, which can differ from camera channel numbers. Motion and preset creation require local confirmation. Stop is immediate after profile selection. Only generic relative steps are requested. Stop fixed-view monitoring before moving a camera. Review the field of view, privacy boundaries and all zones before resuming.

## 12 · Recording and recovery

```sh
.venv/bin/python src/camera_viewer.py --dashboard --continuous --manual
```

This explicitly enables rotating video on all three feeds. Use **v** on an enlarged view to stop or restart that feed. Frames are sampled up to four times per second in silent segments of about seven seconds. Stalls, disconnects, shutdown or load can shorten clips or cause gaps. This is a rolling preview recorder. All managed media share 128 MiB, a 24-hour cleanup window and a 2 GiB free-space reserve. Three feeds may consume the quota in minutes. New files evict oldest managed files. Check free space first and avoid long runs on limited internal storage.

For external storage, append `--storage "/Volumes/DriveName"` to the viewer, review, event history, relay and library commands. Select a mounted private volume supporting Unix permissions, preferably encrypted APFS. The index and media are separate per volume in AI Camera Surveillance. Existing files stay in place. Zones remain local. Stop all tools before ejecting a drive.

Press **c** for the recording calendar. Click a date to search that day across cameras. Counts reflect indexed media rows, including expired files and shared keys. The index retains up to 1,000 manual or continuous capture rows and 10,000 alert rows for up to 30 days. The calendar lists saved metadata, so not every row has a playable file.

```sh
.venv/bin/python src/recording_library.py --calendar 2026-12 --channel 1
.venv/bin/python src/event_history.py --media
.venv/bin/python src/recording_library.py --protect 12
.venv/bin/python src/recording_library.py --export 12
.venv/bin/python src/recording_library.py --backup
```

Replace 12 with the event ID. Wait for video finalization before copying. Protect copies available files and event metadata into a separate private protected folder capped at 128 MiB. Export creates a private folder in Downloads/Camera exports. Open copies in a compatible local player. These copies survive rolling cleanup. Delete unneeded copies manually, including exports, and keep them out of version control.

Backups cover the SQLite index only. Five verified backup files are allowed before manual cleanup. To recover, close the viewer, history tools and relay. Run `.venv/bin/python src/recording_library.py --restore BACKUP_FILENAME` using a filename produced by the backup command. Only restore trusted local backups. The tool checks SQLite integrity, preserves the previous index and requires RESTORE before replacement. The original media and zone settings are separate. Remove obsolete backups and before-restore copies manually.
