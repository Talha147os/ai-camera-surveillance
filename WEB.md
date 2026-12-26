# Camera desk · Phases 13 to 16

## Start here on the Mac

In the VS Code terminal at the project root, start a private browser session with local visual analysis.

```sh
.venv/bin/python src/camera_viewer.py --review --web --local-ai
```

1. Choose a new dashboard passphrase of 12 to 128 characters and enter it twice at the hidden prompts. Keep it separate from your camera login. The dashboard asks for it again on each launch.
2. Open [Camera desk on this Mac](http://127.0.0.1:8765/) and sign in. Use the address printed in Terminal if you chose a different port with `--web-port`.
3. **Events** starts with the newest saved records. Select a camera, filter by event type or search by zone, object or date. Open an event for its snapshot or clip. Use the clip controls to pause, play or seek.
4. Choose **Analyze event** to examine available media on this Mac. Read the method label. A local measurement reports timing or pixel changes. A local vision result adds a model observation. Confirm observations against the original media.
5. In **AI search**, try “People entering on channel 1 yesterday” or “Compare today versus yesterday”. Open a related event to check the cited ID. Visual details are searchable only after analysis. [Search and indexing](AI.md) explains how to process a small batch.
6. Sign out, then press Ctrl-C in the original terminal to stop review and its model service. Closing a tab alone leaves the viewer running.

Review opens no camera. If you have no saved events, the list will be empty. Search and analysis can maintain a separate private index without editing the event history. Omit `--local-ai` to use the dashboard with metadata search, previously indexed observations and simple clip measurements alone.

## Monitor all three channels

Run one viewer at a time. After checking the three-channel baseline, start the web preview.

```sh
.venv/bin/python src/camera_viewer.py --web
```

Enter the camera details privately at the Terminal prompts. Choose the dashboard passphrase when prompted. The desktop viewer runs alongside the web page. Each tile asks for the latest available image independently. The FPS indicator measures decoding on the Mac. A delayed, stale or offline feed clears in the browser.

Click a camera to enlarge it. The other tiles keep receiving fresh frames. Use the close button or Escape to return to the grid immediately. Hiding the tab or leaving Live stops preview requests and clears the images. Press **q** in the desktop viewer to stop. Closing the browser leaves the viewer running.

After a dashboard update, stop the previous viewer with **q**, start the command above again, refresh the browser and sign in with the new session's passphrase. The viewer loads its web files at startup. Compare motion in the desktop and browser views, then switch between each camera and the grid. Report any stale or unavailable status without sharing camera images or credentials.

- Add `--detect` to use shared RF-DETR detection. **Settings** filters people, vehicles and animals and sets a minimum confidence of 25 to 95 percent. The detector’s existing class-specific minimums still apply. Settings apply to every channel and signed-in device until the viewer exits. They affect displayed detections, zone alerts and statistics. Applying them resets current zone observations. For an 8 GB Mac, use the vision model in a separate review session first.
- **Analytics** shows alert rows by hour or day, the peak hour, object totals and available resource measurements. Multiple alerts can come from one object. Manual and rotating recordings are excluded.
- **Recording** indicates an active manual or continuous session on a live channel. **Event capture** means configured rule matches can save media. A storage warning means some data may be incomplete. Recording, notification delivery and uploads each require separate opt-in. See [the operating guide](GUIDE.md) and [the capture instructions](README.md#automatic-event-snapshots-and-clips).
- Browser previews and stored media can show the entire camera image, including any excluded zones. Only use authorized views. The browser cannot move a camera, enable capture, change destinations or upload files.

## Private access from a second device

Default access is limited to this Mac. Never expose the viewer, RTSP or the model service through public port forwarding. No private network service is installed or enabled by the viewer. Use an existing private network that you control and restrict access to trusted devices. Anyone with access and the dashboard passphrase can see retained media and change active detection filters.

For a phone on your private Tailscale network, review [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) and your access policy first. Use a private, HTTPS-enabled host with no conflicting Serve or Funnel configuration. Replace the example with your own exact lowercase HTTPS host name. Keep it out of chat. Start with review.

```sh
.venv/bin/python src/camera_viewer.py --review --web --tailnet camera.example.ts.net
```

On the same Mac, in another terminal, start the private HTTPS proxy.

```sh
tailscale serve http://127.0.0.1:8765
```

Verify the output limits access to your tailnet and matches the authorized host before opening its HTTPS address on your phone. The proxy must preserve the browser host and origin. Stop if a certificate or host warning appears. Keep Funnel off. Sign out on the phone, stop the foreground proxy with Ctrl-C and verify `tailscale serve status`. Stop the viewer too. Test private access and revocation with non-sensitive material before live use.

## Privacy and storage

The browser uses local assets and a session cookie. Sign-out revokes the current session. The browser locks after 15 minutes without user input. The server also expires a session after 15 minutes without authenticated requests or four hours total. Restarting the viewer clears sessions. Lock your Mac when unattended. Use a trusted browser without untrusted extensions.

[Encrypted library snapshots](SYNC.md) describes the optional one-way backup and recovery tool. It runs separately from the dashboard. No account, data transfer or external provider is needed for local review. [Troubleshooting](TROUBLESHOOTING.md) covers startup, stale previews and missing AI results.
