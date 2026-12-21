# Underfed — working notes

Decisions, traps and the release routine. What the plugin does for a user is in the
[README](../README.md).

## Decisions

- **The signal is ingest against `crate`** in reservoarr's `delaybuf.log`: what the provider
  sends against what the picture needs. Dispatcharr's own buffering failover reads ffmpeg's
  `speed=`, which is an average since the tune, so a feed that starves an hour in never drops
  below 0.9. `/proxy/ts/status` has the bitrate but not `crate`, so the file stays the source.
- **Ingest is the `in_total` difference over 45 s** (0.3.0), not `in`: reservoarr averages
  `in` over 120 s (`RATE_WINDOW_S`), and after a sharp drop it crossed 70% only ~50 s later;
  with the 45 s confirmation the switch came ~100 s after the drop. `in_total` is whole MB, so
  the window needs at least 30 s (±0.18 Mbps); before that, after a counter that goes back (a
  new reservoarr process) and on lines without it, `in` is used. The journal's `measure` says
  which one decided.
- **Thresholds**: below 70% of `crate` with `cushion=0` for 45 s, after a 60 s warm-up, at most
  2 switches an hour per channel. A shortfall ends only after Stable after (180 s) of recovery,
  so a flickering source is still caught (0.2.0). Lines with `crate` under 0.5 Mbps are ignored.
  A 30 s confirmation was tried on the replay of the logs since 30 August 2026: about 15 s
  earlier on real starvation, but it also fired on dips that heal on their own within 15-30 s,
  healthy reference feeds included. Every switch costs a hitch and one of the two an hour, so it
  stays 45 s.
- **A source starved from its first line is switched at the second** (0.11.0, chosen by the
  operator on 21 December 2026; the number is `STARVED_START_LINES`, not a setting). The warm-up
  and the confirmation put the switch 84-86 s after the tune on the bench; it now comes at 37 s,
  measured at 25% and at 50% on Dispatcharr 0.35.0, whose own analysis arms on such a source only
  after 120 s. The dips behind the
  45 s happen mid-stream: of 453 real tunes from 12 to 21 December, two had a starving first line,
  and both viewers hopped away before the second. The first line does not enter the long rule's
  count, which triggers exactly as before. Until `in_total` spans 30 s the measure is `in`, a
  120 s average that is stale after a watcher restart, so `_counter_agrees` also wants the bytes
  between the first two lines under the threshold. Replayed on the three fixtures and on 12-21
  December 2026 (55,155 lines, 87 sources): no trigger lost, four more on 7-8 September, all
  starved, and in December only the bench's starved source.
- **The reference evening** is 7-8 September 2026 (UTC), kept in
  `tests/fixtures/delaybuf-2026-09-07-08.log.gz`: 49 triggers at Stable after 0, all on 202096,
  94281, 202121, 202099 and 542034; 83 at 180, one of them on 272355 at 17:57, which had the
  cushion empty and fed the player 1.64 of 4.6 Mbps while `in` still read 3.6 (0.2.1 found 44 and 58,
  0.10.0 45 and 79, neither with 542034). Retune only with that test and a replay of a fresh log.
  Replay counts triggers, not switches.
- **Timestamp discontinuities** (0.4.0): a source whose audio and video timestamps are far apart
  makes reservoarr's ffmpeg correct every packet, which swallows the video's gaps and leaves the
  sound behind, 7.8 s after 20 minutes on 14 September 2026. The signal is the `timestamp
  discontinuity` lines of a feed over the last 60 s: from 5 to 15 September healthy feeds never
  logged more than 7 a minute, the broken ones 648 (for 6 s) and 1,000-1,836 (for 73 minutes).
  The threshold is 100, on by default, and there is no warm-up: the storm starts with the first
  packet. A count under the threshold ends it at once. The reference is
  `tests/fixtures/delaybuf-2026-09-14.log.gz`, the telemetry and discontinuity lines from 17:30
  to 17:50 UTC: 47 triggers, all on 542059, the first at 17:35:40.
- **A storm has its own confirmation, 15 s** (0.6.0, chosen by the operator on 7 October 2026).
  Up to 0.5.0 it shared Confirm for (45 s) with the shortfall. On 6 October a fallback feed
  stormed at 324 lines a minute for 44 s and the viewer left one second before the switch.
  The shortfall keeps 45 s: the CDN delivers in bursts of about ten seconds, and there is no
  measure of shorter false alarms. On the 14 September replay the 15 s confirmation still
  triggers only on the broken feed.
- **The watcher is a detached process** without Django, talking to Dispatcharr over HTTP.
- **A leader-elected service keeps it running** (0.10.0). On Dispatcharr 0.34.0 actions and
  event hooks run in a Celery worker, where the old `restart` bound to `channel_start` always
  skipped, so the watcher never came back after a reload or a restart. `on_leader_acquired`
  starts one service, which checks every 10 s (60 s after a problem, written once to the
  journal) and starts the watcher with the arguments of the last Apply, stored in `state.json`
  as `signature`, unless their `--journal` is not the current one (moved state, 0.9.1): then
  from the saved settings. The API key comes from `context["get_settings"]()`. Losing the
  leadership does not stop the watcher, so the next leader adopts it; `stop()` kills it on
  reload, disable and delete, and `remove` clears `applied`. A service whose `plugin.json` on
  disk is newer than its own code starts nothing and leaves the start to the new one.
- **The watcher starts with `os.posix_spawn`** (0.10.0): the leader can be a uWSGI worker with
  gevent's `patch_all()`, where `fork()` can hang in gevent's atfork handler (Dispatcharr's own
  `posix_spawn_proc` says so). `POSIX_SPAWN_CLOSEFROM` from 3 keeps uWSGI's sockets out of the
  watcher, and `PYTHONSAFEPATH` replaces the `cwd` that `posix_spawn` cannot set. A process
  left as a zombie (`Z` in `/proc/<pid>/stat`) counts as gone: `terminate` from a process that
  is not its parent used to wait the whole grace period on one.
- **Manifest version 1** (0.10.0), with `persistent_service`, `subprocess` and
  `outbound_network` declared; the registry derives the minimum Dispatcharr 0.34.0 from it.
  The settings fall into a Rules section and a collapsed Advanced one.
- **The hourly limit survives a restart** (0.3.2): the watcher keeps the switches of the last
  hour in `switches.json`, not in the journal, which is trimmed to 50 lines.

- **A refusal rewrites the chain, not the session** (0.5.0). The other two failures move the
  viewer with `next_stream`; this one changes the order of the channel's sources, because the
  point is the *next* tune-in, which starts from the top again — `tried_stream_ids` dies with
  the session. The refused source goes last among the sources, never after the fallback card:
  Could Not Dispatch keeps that one at the end and would put it back anyway.
- **One refusal is enough, and it climbs back after thirty minutes** (numbers from the
  operator, on five days of logs: 192 refusal episodes, median 6 s but 140 s at the ninth
  decile; of 135 returns on the same source, 43 within ten minutes and 60 within half an hour).
- **A source that closes without data is demoted like a refusal** (0.7.0, chosen by the operator
  on 11 October 2026: one failure, thirty minutes, the same setting). The trigger is a `giving up`
  whose previous upstream line for that feed is `upstream EOF`. On 10 October, between 18:44 and
  18:51 UTC, `542034.ts` hung ~20 s and closed four times, while its MP4 placeholder and the 407s of
  its siblings made 82 more give-ups that must not count: an MP4 means nothing is on air (every
  source of a DAZN Web channel answers with it, 151 that day), a 407 or 520 is the provider or the
  VPN. The replay is `tests/fixtures/delaybuf-2026-10-10.log.gz`: one demotion, on `542034.ts`.
- **Missing picture or sound** (0.8.0, numbers chosen by the operator on 12 October 2026: 10%
  for 30 s, after the 60 s warm-up, one setting for both, the worse of the two counts). That day `542062.ts` arrived at full rate (`in=2.07 crate=2.05`)
  while dropping 4 s out of every 8: 732 audio packets and 584 frames in 49 s of output instead
  of ~1,540 and ~1,230. No other rule sees it: the PCR jumps with the content, the jumps stay
  under ffmpeg's 10 s threshold, `speed=` stays at 1.0. The signal is reservoarr's
  `vholes=N% aholes=N%` (proposed for reservoarr 6.3.9, branch `feat/holes-telemetry` of the
  fork, not released at 0.8.0; measured in the parser on the incoming PES timestamps, so the
  silence of `RESV_AUDIO_FILL_GAPS` does not hide it), not a probe of Dispatcharr's output: no
  extra client, no sampling. Healthy feeds read 0/0; the bench fixtures with 4 s in 8 missing
  read 35-52 (picture) and 46-51 (sound) per window, sound stopping reads 100. AAC decoder
  errors were looked at and left out: 36 lines in 18 days, at most 9 in a minute. Without the
  fields (older reservoarr) the rule is silent. There is no replay
  fixture yet: the first production log with `vholes=` becomes it.
- **Corrupt-packet loops** (0.9.0, issue #1 from mels0n; numbers proposed there and chosen by
  the operator on 24 October 2026: 3 loops within 5 minutes, on by default). The signal is
  reservoarr's `corrupt-loop detected in stream` line, one per forced reconnect; the `flushed
  reservoir` line that follows is not counted. A looping "channel offline" card logged six in ten
  minutes at `in` = `crate` with `disc=0`, so no other rule fired. Here it is rare: one line from
  10 to 24 October 2026, on `198329.ts`. The window includes its edge (3 loops exactly 5 minutes
  apart trigger) and the count starts over after a trigger. There is no replay fixture yet: a log
  from that provider becomes it.
- **The restore re-reads the catalogue.** With the cached copy, a chain already reordered made
  `restored_order` return "nothing to do" and the demotion was dropped without the source ever
  climbing back. The state lives in `demotions.json`, so a restart does not lose it.
- **State lives in a data folder outside the plugin folder** (0.9.1, PilaScat/could-not-dispatch#5):
  an update replaces the plugin folder, `.runtime/` included, and the watcher stayed down with
  its demotions, hourly switches and journal gone. The folder is `context["data_dir"]` when
  Dispatcharr gives it (0.34.0), else `/data/plugins/_data/underfed`, the hub's path.
  `state.migrate` moves an old `.runtime/` there on the first `run` or `stop`, only into a
  missing or empty folder; the same function is copied in Gluetun Rotate and Could Not
  Dispatch. Nothing removes it on delete: on 0.34.0 Dispatcharr asks the user. The first update
  to 0.9.1 still loses `.runtime/`, so it needs one Apply.
- **A watcher started by an older version is replaced** (0.9.2). An install from the hub does
  not stop the watcher, and with the state kept in the data folder it was found running with the
  old code. The start records `version` with `version_token`, the token of that process, so a
  pid started by code that does not know the field never passes for current. The supervisor
  replaces a watcher whose version is missing or older, never a newer one, or a process still on
  the old code would replace it back; it checks the key first and reads the state again before
  starting, and logs the replacement at INFO. Apply with unchanged settings keeps the
  watcher only if it is not older. The new watcher starts with its warm-up. `state.is_older` and
  `state.started_version` are the same as in Could Not Dispatch and Gluetun Rotate.

## Traps

- Dispatcharr passes `params` to `run()`, never in `context`, and only the events in
  `apps/connect/models.py:SUPPORTED_EVENTS` reach a plugin (20 in 0.32.0 and 0.34.0).
- From 0.34.0 every action, by hand or from an event, runs in a Celery worker of the `plugins`
  queue, not in the web process.
- From 0.34.0 Dispatcharr wraps `socket`, `subprocess`, `threading`, `requests`,
  `urllib.request` and `http.client` in every plugin module, manifest version 0 included. The
  socket proxy has no `__enter__`, so `with socket.socket()` raises `TypeError`; a replacement
  of `subprocess.Popen` is a function, not a class. Nothing here uses either.
- The tailer compares the first bytes of the log as well as `(device, inode)`: on Linux a file
  replaced in place can keep its inode.
- "Never" is `-inf`, not 0, next to `time.monotonic()`: the monotonic clock starts at boot, so
  for the first 15 minutes after a host restart a 0 looked recent and the chains were never read
  (fixed in 0.3.1).
- `next_stream` goes through even with the provider at its connection limit when the channel is
  already on that M3U profile.
- Importing a zip with `overwrite=true` replaces the plugin folder; the data folder stays.
  `POST /api/plugins/plugins/underfed/reload/` (0.34.0) reloads this plugin only; its `stop()`
  kills the watcher and the supervisor of the new code starts it again, without an Apply.

## Release

1. Version in `plugin.json`, `underfed/constants.py` and `pyproject.toml`.
2. A `CHANGELOG.md` section, written before the tag.
3. `python scripts/build_zip.py`, then an annotated tag `vX.Y.Z` named `Underfed X.Y.Z`.
4. A GitHub Release with the CHANGELOG text, the list of commits it contains, and the zip.
5. Publishing the Release starts `.github/workflows/registry-pr.yml`, which opens the PR to
   `Dispatcharr/Plugins` from the `PilaScat/Plugins` fork: the version and the description of
   `plugin.json` in `plugins/underfed/plugin.json`, with its `manifest_version`, which the
   registry wants equal to the zip's, the README next to it when it changed, and the CHANGELOG
   section as the description. It needs the `REGISTRY_PR_TOKEN` secret, a classic PAT of
   PilaScat with `public_repo` only; it can be rerun by hand with the tag. The registry
   installs the zip at `source_url`, so a README change reaches users only with a new version.
