# Private footage search and visual summaries

Search uses the selected library across all three cameras. It works without a camera login. You can ask questions in the dashboard or run the commands below from your project terminal. Keep queries, answers, IDs, paths and media on your Mac. For an external library, add the same `--storage` option you used in the viewer.

## Find events

```sh
.venv/bin/python src/vision_search.py --ask
```

Type your question at the local prompt. Examples include “Show me motorcycles that entered the gate yesterday between 6 PM and 9 PM”, “People on channel 2 this morning”, “Vehicles that left after 19:30” and “Compare today versus yesterday”. You can use an ISO date such as 2026-12-19 or a recent interval such as “last 3 hours”. Use “channels 1 and 3” for multiple cameras, “event #12” for one ID or “latest motorcycle” for newest first. Time ranges use your Mac’s local clock with an inclusive start and exclusive end. For overnight ranges, specify the date on which the range begins.

The answer reports matching **event rows**. A visitor may trigger multiple rules. The busiest hour aggregates rows by local hour across matched days. Open a cited event to verify the record. Use the existing viewer’s `--review` option to play available clips. If a file has expired, its metadata can still appear. A zero count cannot prove nothing happened.

Without a model, retrieval recognizes common object, action and zone terms, supported synonyms and time filters. It compares sparse sets of concepts by cosine similarity. It can also search previously saved AI captions. Basic analysis of a specific event reports timestamps, clip sampling and measured changes in image pixels. For sustained, consistent local changes the review also estimates which way the center of changing pixels shifted. Lighting changes, camera movement and multiple subjects can distort the estimate. The measurement cannot identify what moved. Identifying visual activity requires an installed vision model.

## Describe an event on this Mac

For browser review on this Mac, use `.venv/bin/python src/camera_viewer.py --review --web --local-ai`. The local viewer starts a private instance of [Ollama](https://github.com/ollama/ollama/blob/main/LICENSE) with [Qwen3-VL 2B](https://ollama.com/library/qwen3-vl:2b). It disables cloud features, selects one model at a time and binds to loopback. Stop the viewer with Ctrl-C. Neither the viewer nor the search utility downloads model files. The private runtime expects the native Ollama 0.40.26 executable and its libraries under `~/.local/opt/ai-camera-ollama-0.40.26/bin` with an independent `models` directory alongside it. Keep this installation outside Git.

For command-line analysis without running the browser dashboard, start `.venv/bin/python src/local_model.py` in a separate terminal and leave it open during the commands below. Stop it with Ctrl-C when done. Use a single instance at a time. For another trusted local installation already running on this Mac, see [Ollama’s local FAQ](https://docs.ollama.com/faq) for disabling cloud features. Use `--vision-model qwen3-vl:2b` instead of `--local-ai` in the browser command. Only connect to an installation you control. The client checks model capabilities, rejects remote aliases and asks the service to unload weights after each request.

```sh
.venv/bin/python src/vision_search.py --event 12 --model qwen3-vl:2b
```

Replace 12 with a retained event ID. The viewer extracts up to four frames from the saved silent clip in time order plus an available snapshot. The 2B vision model sees these as a single image of at most 648 × 552 pixels, arranged left to right and top to bottom. A standalone photo keeps its original dimensions. The local [vision request](https://docs.ollama.com/capabilities/vision) only uses the event’s assigned media files. The image can include excluded areas. Analyze only footage you are authorized to process. The model can miss fast motion between samples or misinterpret a scene. Verify its advisory summary against the source.

## Index available footage and ask about it

```sh
.venv/bin/python src/vision_search.py --index --model qwen3-vl:2b --limit 3
.venv/bin/python src/vision_search.py --ask --model qwen3-vl:2b
```

The index command refreshes metadata and captions up to three recent uncaptioned events with readable media. Repeat in small batches as needed. On an 8 GB Mac start with one event and avoid running heavy model tasks simultaneously. For relevance questions the model may select a supporting record from up to four retrieved excerpts. The app computes the counts, attaches actual event IDs and quotes the selected saved observation directly. It discards invalid selections and model-supplied citations. Requests for newest or oldest results retain timestamp order. Searches do not analyze new footage automatically. For questions about visual details such as clothing color, analyze or index the relevant events first. Search recognizes common singular and plural terms and omits some negative clauses in English. It can still miss a match or misread a complex sentence.

Optional dense semantic retrieval uses a separate **already installed** local [embedding model](https://docs.ollama.com/api/embed). Run the index with `--embed-model NAME` and pass the same option to the question command. Use `CAMERA_EMBED_MODEL` with the same installed name when starting the dashboard to query existing embeddings. The default concept search, captioning and basic media measurements do not require this extra model. A busy or unavailable model falls back to local retrieval or media measurements.

## Storage and deletion

The companion file `events.vision.sqlite3` resides next to the selected event database and uses owner-only permissions. It stores concept sets, optional AI captions and optional vectors keyed to the event identity. It stores no footage, login data or search prompts. Searches refresh the index for the retained history and remove obsolete entries. Expired data can remain on disk while the tools are stopped. Old captions may outlast the corresponding photo or video. The existing SQLite backup covers the event index separately.

To remove saved summaries and vectors, close the dashboard and all search tools, then delete the companion file. Leave `events.sqlite3` intact. Metadata search can rebuild the companion file. Keep FileVault enabled and do not sync the companion file to a shared folder.
