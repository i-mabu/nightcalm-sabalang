# 🌙 "nightcalm" in SabaLang

[English](README.md) | [日本語](README.ja.md)

nightcalm — five bots: Seito （星燈）, Kagenui （影縫）, Tsuyu
（月結）, Kotonoha （言ノ葉） and Tsumugikoto （紡言） — written in
[SabaLang](https://github.com/sabalang/sabalang) v0.40.0 and running
in production for the Yanagi guild only. The pinned core version
lives in `sabalang-version.txt` and `requirements.lock.txt`.

No secrets or real guild IDs are written in code — only
environment-variable names (never values). Bots leave guilds that
are not allow-listed or are blacklisted.

The Japanese README ([README.ja.md](README.ja.md)) carries the full
detail, including per-bot coverage and the migration notes.

## Usage

You need the [SabaLang core](https://github.com/sabalang/sabalang)
installed. Then, in this repository's folder:

```bash
saba check <file>.saba   # check only (no connection)
saba test .              # fake-Discord tests (no connection)
```

No live Discord connection has been made. For one, set tokens etc.
via environment variables as described in the core README (never
write values into code).

## Files

| File | Bot | Contents |
|---|---|---|
| `seito.saba` | Seito (general) | General-purpose bot. 10 commands + 2 schedules |
| `kagenui.saba` | Kagenui (backstage) | Admin/backstage bot. 6 commands + event automation |
| `tsuyu.saba` | Tsuyu | Site-integration notification bot. 1 command group (3 subcommands) + 3 schedules |
| `kotonoha.saba` | Kotonoha (read_aloud_a) | Read-aloud bot (A). 7 commands |
| `tsumugikoto.saba` | Tsumugikoto (read_aloud_b) | Read-aloud bot (B). Same features as Kotonoha; only the bot/display names differ |
| `parts/seito/*.saba` | Seito | Feature files imported by `seito.saba` (common / member_role / omikuji / ticket / tsukigakure / invite / recruit / staff_owner / schedules / newyear / quote) |
| `parts/kagenui/*.saba` | Kagenui | Feature files imported by `kagenui.saba` (common / log_format / log_mask / sticky / events / temp_vc / commands / schedules / ops) |
| `parts/kotonoha/*.saba`, `parts/tsumugikoto/*.saba` | Kotonoha / Tsumugikoto | Feature files imported by each entry file (common / events / voice_commands / config / dictionary_speakers / transcribe / schedules) |
| `*.test.json` | Each bot | Expected strings for `saba test` |
| `MISSING_FEATURES.md` | — | Resolved items, remaining gaps, out-of-scope items and reasons (Japanese) |

Seito, Kagenui, Kotonoha and Tsumugikoto keep only the bot
declaration, stores and imports in the entry file; the rest lives
in `parts/` as `extension` files, in the same declaration order as
before the split. Imported files are checked through the entry
file and are not standalone test targets. Kotonoha/Tsumugikoto
share the same structure but keep duplicated parts, because bot
names are embedded in footer and history-key literals; extracting
shared parts would need name parameterization. Tsuyu (404 lines,
single purpose) stays in one file.

## Highlights

- **Safe defaults**: all five bots declare `guild_leave enabled` and
  actually leave guilds that are not allow-listed or are
  blacklisted. The allow/black lists start from environment
  variables and can be adjusted at runtime via `/owner`
  (env override), shared across all five bots through the shared
  store
- **Shared store and history**: only items marked `shared` go into
  the shared SQLite store — points, records and the member blacklist
  (Seito/Kagenui/Kotonoha/Tsumugikoto), staff-role registrations (Seito, Kagenui,
  Kotonoha, Tsumugikoto) — and game history is shared, so Kagenui's
  `/game-logs` and `/game-stats` also show Seito's games
- **Seito**: all 9 commands implemented (approximations included):
  `/ping`, `/role-panel`, `/omikuji` (dedicated channel only, see `NIGHTCALM_OMIKUJI_CHANNEL_IDS`; fortune-slip display with slip number, a poem, eight fortune categories, and lucky color/item), `/ticket` (with conversation-summary records),
  `/tsukigakure`, `/invite` (with invite tracking), `/recruit` (create/panel/route: recruitment creation, panel for channels where members cannot send messages, and genre-to-channel routing),
  `/staff-roles`, `/owner`; plus heartbeat and site-inquiry intake
  schedules (both disabled with a log note when
  `YANAGI_API_BASE_URL` is unset)
- **Kagenui**: all 6 commands — autorole/logs,
  sticky messages, VC auto-creation, blacklist, ops — plus event
  automation (join/leave notices, auto-roles, audit-style logs,
  sticky reposting, empty-VC cleanup).
  Stickies repost at most every 5 messages / 30 seconds by default
  (`every_post` follows every message); reposting claims the sticky,
  deletes every earlier copy first, and skips posting if a delete
  fails, with a 5-minute reconciliation sweep, so duplicates do
  not accumulate.
  The message-delete log shows an excerpt plus attachment details
  (name, type, size, dimensions, duration), embed summaries,
  stickers and reply/mention context, and re-attaches images,
  videos and audio within limits (8 MB each, 16 MB total, max 4;
  cached at post time under `SABA_AUDIO_DIR/delete-log-cache/`,
  records expire after 3 days)
- **Tsuyu**: `/notify` sets the notification channel per guild;
  site polling and heartbeat schedules
  (1-minute interval). The endpoint host is configured; no live connection has been made
- **Kotonoha / Tsumugikoto**: 7 commands each — join/leave, `/say`
  with dictionary substitution, per-guild/per-user config,
  `/dictionary`, `/speakers` (fetched live when `SABA_TTS_URL` is
  set), and `/transcribe` (announced recording → transcription →
  posting; live only when `SABA_STT_*` is configured). Recordings
  are deleted after transcription, success or failure
- **Staff-role checks are shared**: server-setting changes and
  server-dictionary changes use the staff roles registered via
  Seito's `/staff-roles`. Transcription can be started only by a
  member in the bot's voice channel and stopped only by the
  starter, a voice-channel participant, or staff
- **Safe-side defaults**: invite links are issued by senior staff only, single-use and
  valid for 24 hours; staff/assignee roles cannot be distributed
  through role panels or auto-roles (checked both at
  setup and at grant time); the member blacklist blocks benefit
  features in general while keeping ticket/consultation routes
  open as an appeal path; read-aloud only reads messages from
  members in the bot's voice channel
- Secrets are read only through `bearer_env`; the non-secret
  settings a bot may read are declared explicitly with `env allow`,
  and token-like names cannot be read even if allowed

### Shared store startup

Pass the same file to every bot that shares it. Connecting live
without specifying it is a startup error (it never silently falls
back to a per-bot file); dry-run / `saba test` use an in-memory
shared store by default.

```bash
# 💡 Pass the same shared store to all five bots (path is an example)
SABA_SHARED_STORE_PATH=/var/lib/sabalang/nightcalm-shared.db saba run seito.saba
saba run --shared-store /var/lib/sabalang/nightcalm-shared.db kagenui.saba
# likewise for tsuyu / kotonoha / tsumugikoto
```

### Environment variables (names and meaning only)

| Variable | Used by | Meaning |
|---|---|---|
| `DISCORD_TOKEN` | All five | Bot token (core convention; never write it in code) |
| `NIGHTCALM_OWNER_IDS` | All five | Bot owner user IDs (comma/space separated); used for `/owner` identity checks |
| `NIGHTCALM_ALLOWED_GUILD_IDS` | All five | Initial allow-list of guilds; adjustable via `/owner` (env override) |
| `NIGHTCALM_BLACKLISTED_GUILD_IDS` | All five | Initial blacklist of guilds (same as above) |
| `YANAGI_API_BASE_URL` | All five bots | Site API base URL. Unset disables heartbeat, notifications and intake. The real host is set in the bot declarations' `http allow` |
| `NIGHTCALM_TSUYU_NOTIFY_CHANNEL_ID` | Tsuyu | Site-notification channel ID; used only by guilds without a per-guild setting (`/notify channel`) |
| `NIGHTCALM_SITE_CONTACT_GUILD_IDS` | Seito | Guild IDs where site-contact intake runs (comma/space separated). Other guilds never intake or write back; unset disables intake |
| `NIGHTCALM_OMIKUJI_CHANNEL_IDS` | Seito | Channel IDs where `/omikuji` can be used (comma/space separated). Elsewhere it replies with a pointer to these channels; unset disables `/omikuji` everywhere |
| `YANAGI_INTEGRATION_SECRET` | Seito, Tsuyu | Site API auth secret (via `bearer_env`; unreadable from code) |
| `YANAGI_HEARTBEAT_SECRET` | All five bots | Heartbeat auth secret (same as above) |
| `SABA_SHARED_STORE_PATH` | All five | Shared-store SQLite path (or `--shared-store`) |
| `SABA_TTS_URL` / `SABA_TTS_COMMAND` | Kotonoha, Tsumugikoto | Read-aloud engine (VOICEVOX-compatible URL or external command) |
| `SABA_STT_URL` / `SABA_STT_FORMAT` / `SABA_STT_COMMAND` | Kotonoha, Tsumugikoto | Transcription engine (`SABA_STT_FORMAT=whisper` for whisper.cpp format) |

### Migrating an existing database

The prototype has not touched any real database. To migrate, use
the core `saba import-store`: member `scope_id` must be in
"guild ID:user ID" form, so prepare intermediate JSON/CSV in that
form, check with `--dry-run`, then import (existing values are
skipped unless `--overwrite`; shared items need `--shared-store`).
See [README.ja.md](README.ja.md) for details.

## Following v0.40.0

- Core updated to v0.40.0 (`9a00ee60182c54a48dcc5b2fd365bb4b521bedfc`),
  adding `make_quote_image` for authentic quote cards. Production
  reflection is pending sample confirmation.

## Following v0.39.4

- Core updated from v0.39.2 to v0.39.4 (`4e30210948ea564399a2cdbfe1cc7427f133a733`).
  The pin lives in `sabalang-version.txt` and `requirements.lock.txt`;
  all 19 transitive dependencies are unchanged.
- Fixes the IR VM property precedence bug across all 7 runtimes where
  objects with a real `size`, `length`, or `count` field returned the
  object key count (e.g. `attachment.size == 19`) instead of the field
  value. This restores both accurate attachment byte sizes and the
  total 16 MB guard in `reattach_files(msg)`.
- Removed the temporary `att.size != 19` display workaround from
  `parts/kagenui/log_mask.saba` (PR #93); genuine 19 B attachments now
  display as `19 B`.
- Also pulls in the `v0.39.3` Rust voice sidecar hardening (per-speaker
  independent Ogg/Opus decoding, graceful `SIGTERM`/`SIGINT` shutdown,
  bounded `verify_token` retries, dual-token constant-time auth).

## Following v0.39.2

- Core updated from v0.38.0 to v0.39.2. The pin lives in
  `sabalang-version.txt` and `requirements.lock.txt`
  (the v0.39.2 commit of `sabalang/sabalang`); all 19 transitive
  dependencies are unchanged.
- There are no syntax or IR changes across the five bots; compiled
  IR output is byte-identical between v0.38.0 and v0.39.2 (and
  between the Python and Rust runtimes). No `.saba` changes are
  needed.
- v0.39.0 moved `SqliteStore.run_async()` onto a dedicated worker
  thread so SQLite contention cannot stall the Discord event loop,
  and v0.39.2 lazy-imports `asyncio` and `concurrent.futures` to
  avoid loading them at startup.

| Check (arm64 Linux, median) | v0.38.0 | v0.39.2 | Notes |
|---|---|---|---|
| `saba test .` (Python) | 140/140 pass (954.6 ms) | 140/140 pass (969.7 ms) | +1.6% |
| `saba test .` (Rust standalone) | 137/140 pass (744.8 ms) | 137/140 pass (757.8 ms) | Same 3 fake-context diffs |
| `saba test .` (Go standalone) | 138/140 pass (1524.3 ms) | 138/140 pass (1488.6 ms) | Same 2 fake-context diffs |
| Total IR size (5 bots) | 5,323,425 B | 5,323,425 B | Byte-identical |
| CI Python scripts (25 suites) | 25/25 pass (26.3 s) | 25/25 pass (25.9 s) | -1.5% |

## Following v0.38.0

- Core updated from v0.33.0 to v0.38.0. The pin lives in
  `sabalang-version.txt` and `requirements.lock.txt`
  (the v0.38.0 commit of `sabalang/sabalang`).
- Production runs the official Rust standalone binary
  (`saba-rust-linux-amd64`) with the legacy IR-path invocation;
  all five IR files are recompiled with v0.38.0. Voice still
  delegates to the Python sidecar (0.38.0).

## Ticket buttons and closed channels

- Core updated to v0.33.0 (silent sends).
- Seito tickets are button-first: a confirmation step before
  opening, and assign / priority / cancel / close buttons inside
  the ticket. Cancelling within 5 minutes with no messages
  turns it into a read-only cancelled channel, deleted after
  7 days; reopening a new ticket is blocked for 10 minutes
  after closing or cancelling.
- Ticket channels are named `ticket-<id>` while open,
  `closed-<id>` after closing, and `cancelled-<id>` after
  cancelling, keeping the same unique id across states
  (site-contact tickets included; the receipt number stays
  in the topic and message). Existing channels are renamed
  by the hourly maintenance.
- Closing a normal ticket turns it into a read-only closed
  channel in the closed category, deleted after 7 days, with a
  reopen button that restores the `ticket-<id>` name.
  Tsukigakure consultations are still deleted
  immediately with no record and are never cancelled-retained.
- The creation mention can target a dedicated role (silent);
  viewing stays limited to the owner and all staff.
- Unassigned tickets are re-notified after 24 hours, idle
  tickets are warned and auto-closed, and `/ticket list` shows
  the staff overview.

## Following v0.31.1 (pre-launch test fixes)

- Core updated to v0.31.1 with voice dependencies davey 0.1.7
  and discord-ext-voice-recv 0.5.2a179 (discord.py 2.7.1
  cannot join voice without davey; PyNaCl is aligned to
  1.5.0). DAVE-encrypted received audio is decrypted by the
  core compatibility shim.
- Sticky-message removal now requires Yoimori/Tsukiji rank
  or above (setting remains Yaji or above).
- The Tsukigakure button refuses duplicate rooms and notifies
  the staff role; its dedicated voice channel denies both
  viewing and connecting to everyone else.
- The blacklist cannot target the guild owner, Tsukishu,
  bot owners, or same-or-higher rank (including rank 4 vs 4).
  `/blacklist show` lists everyone when no member is given
  and shows one member otherwise.

## Following v0.31.0 (embed details and five-bot polish)

- Core updated from v0.24.0 to v0.31.0. Kagenui's delete / edit /
  bulk-delete logs now show embed fields (name and value excerpts),
  footer, color, image/thumbnail presence, author and timestamp.
  Long text and many items are truncated, and secret-looking URL
  queries and webhook URLs are masked. Attachment or embed removal
  and embed content changes are logged even when the text is
  unchanged, but Discord's automatic link unfurl (embeds added
  after posting) does not produce an edit log.
  All log kinds separate member, channel, target, actor, reason
  and body with labels, and embed URLs are shown on their own
  line so trailing notes are not turned into part of the link.
  Users and channels are shown with their plain display name and
  username (or channel name) next to the mention, so the name is
  readable even when a mention does not resolve; when no name is
  available the log says so (possibly a departed user). Delete
  and edit logs quote the body and separate attachments, embeds
  and mentions under a supplement heading, naming mention targets
  instead of only counting them.
- All five bots throttle heartbeat success logs (on recovery and
  every 60th) and warn about missing configuration only once.
  Startup logs and header comments no longer call this a prototype.
- Kotonoha/Tsumugikoto `/guild-config set` replies now show the
  read-aloud target channel, and Kagenui log colors are unified
  per event kind.
- Kagenui voice-move logs go to both the joining and leaving
  genre logs (only once when both resolve to the same channel),
  and message excerpts automatically mask webhook URLs,
  bot-token-like and API-key-like strings while leaving normal
  text, short IDs and ordinary URLs readable.

## Verification

CI (GitHub Actions) runs `saba check` on every `.saba` file and
`saba test .` on push and PR, pinned to SabaLang core v0.38.0,
without connecting to real Discord.

Verified against the fake-Discord environment with SabaLang
v0.38.0 (140 tests), and running in production (Yanagi guild)
on the Rust standalone binary (`saba-rust-linux-amd64`,
legacy IR-path invocation) with the Python voice sidecar.
Cross-bot behavior was also checked with a shared in-memory store:
leaving non-allow-listed guilds, env-override list changes, shared
game history visibility, invite tracking, role panels, recruitment,
Blackjack hand display, sticky reposting, shared staff roles, and
`/speakers` stub fetching. Dry-run examples:

```bash
saba run --dry-run seito.saba --command ping
saba run --dry-run kotonoha.saba --command join
```

## Remaining gaps

Resolved items are collected in
[MISSING_FEATURES.md](MISSING_FEATURES.md) (Japanese). The main
remaining items are replacing the site-API host placeholder,
adjusting to the real response JSON, and live-connection
verification.

## License

MIT
