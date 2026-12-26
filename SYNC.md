# Encrypted library snapshots

Cloud storage is off by default. `src/cloud_sync.py` makes a one-way snapshot on demand. No daemon, inbound access, scheduled transfers or remote deletion is enabled. Camera credentials, model files, live database pages, zone settings, private logs, AI annotations and protected copies stay out of the snapshot.

## Preview locally

From the project terminal, run the following to preview the last 24 hours across all three cameras. No cloud software or account is needed for this step.

```sh
.venv/bin/python src/cloud_sync.py --metadata
```

The local preview builds a temporary package, checks it, prints aggregate counts and removes the temporary directory at normal exit. The rebuilt SQLite index includes event IDs, times, channel numbers, zone names, kinds, object labels, dwell settings and keys only for included files. Treat zone names as private. The preview and upload select events by their recorded times. Add `--channel 2` to restrict scope or `--days 7` for the last seven days (1 to 30). Add `--storage "/Volumes/DriveName"` if using the viewer's external library.

Photos and videos each require explicit selection. `--photos` includes available JPEGs. `--clips` includes available AVI files, **including manual and continuous segments**. Images can show excluded areas. Review authorization and counts before sending. Shared files are copied once. Expired or unfinished media can leave metadata-only rows. Narrow the time or camera selection if the archive exceeds its 128 MiB budget. The tool requires at least 2 GiB of free space plus temporary workspace.

## Configure a private destination

1. Choose a provider you control, confirm region, retention, storage quotas, transfer costs and access permissions, and reserve a private folder. Enable a provider-side expiry policy, including versions and trash, where available. Decide when to remove snapshots manually if automatic expiry is unavailable. Local history cleanup cannot remove cloud copies.
2. Use a current trusted [rclone installation](https://rclone.org/install/) with its [configuration wizard](https://rclone.org/commands/rclone_config/) to connect the provider locally. Wrap the dedicated provider folder in an [rclone crypt remote](https://rclone.org/crypt/). Use a simple alias such as `vault`, standard filename encryption, encrypted directory names and content encryption. Keep strong encryption secrets and recovery material safely outside the project and chat. Never publish the underlying bucket or folder.
3. Use a protected local rclone configuration that the tool can read without interactive prompts. The helper uses [rclone config redacted](https://rclone.org/commands/rclone_config_redacted/) to reject ordinary remotes and disabled encryption options. Only file-backed aliases are supported. No login details belong on a command line. A provider can still observe transfer times and encrypted sizes.

## Explicit transfer and recovery

Replace `vault` with the crypt alias. The command below sends metadata only after you enter `UPLOAD` in the terminal. Omit `--push` to preview instead. For media, repeat exactly the reviewed selection flags. Never enter a provider URL or token as the alias.

```sh
.venv/bin/python src/cloud_sync.py --metadata --push --remote vault
```

Each run creates a new snapshot in `camera-v1` through the encrypted alias. A [full read-back check](https://rclone.org/commands/rclone_check/) adds download traffic. A failed transfer may leave an unverified copy. Review provider usage and remove incomplete or expired snapshots through the same encrypted alias after confirming the exact snapshot name.

List available folders, then select one name to retrieve. Listing and downloading connect to the provider.

```sh
.venv/bin/python src/cloud_sync.py --list --remote vault
.venv/bin/python src/cloud_sync.py --download SNAPSHOT_NAME --remote vault
```

The tool checks the archive structure, file checksums and aggregate manifest, then creates a private ZIP in `retrieved` beside the local event database. It never overwrites the active library or an existing download. The recovered local ZIP is decrypted. Keep FileVault enabled, inspect only your own trusted copies and delete downloads manually when no longer required. To review a snapshot, extract it to a new private directory outside Git. Open the rebuilt `events.sqlite3` with a read-only SQLite viewer and review matching files under `media`. Do not replace the live database with this partial snapshot. For local index recovery use the backup procedure in [the operating guide](GUIDE.md).

Provider authentication, remote behavior and lifecycle rules need verification with your chosen provider. The included offline tests use simulated transport and generated events. A separate local check used [rclone 1.76.1 for Apple Silicon](https://rclone.org/downloads/) under its [MIT license](https://rclone.org/licence/), with a temporary filesystem destination. No global rclone installation is assumed.
