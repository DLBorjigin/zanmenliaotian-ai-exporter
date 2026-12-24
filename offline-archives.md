# Encrypted offline archives (v1.0.19)

Use the normal scripts/wechat_export.py entrypoint. These commands are Windows-only.
Default private storage is Documents/WeChat Offline Archives/<opaque-account-id>,
outside the skill installation, repository, publish kit, and WeChat data directory.
Discover existing archives there by their CURRENT files; inspect only the selected
archive. Use an explicit path if the user already chose one. Never publish archives.

## Create/update while signed in

Resolve the user's own account and ALL message databases with onboarding. Explain
that this operation persists the entire local account's message/contact databases,
not just a previously selected conversation. The user chooses record-only or local
attachments too. Honor existing scoped authorization; otherwise confirm this scope.
Development authorization alone does not mean create a whole-account private archive.

`archive-create --archive <directory> --label <friendly-name> --account-root <account>
 --message-database <db> [repeat for every message DB] --session-database <db>
 --contact-database <db> [--voice-media-database <db>, repeat for all voice DBs]
 --confirm-read-process-memory --confirm-save-private-archive --json`

Add --include-assets only for approved attachment storage. This reads the verified
image configuration too and encrypts local msg/ and business/emoticon/ files;
include every voice database to preserve voice blobs. It may require substantial disk
space. A read error or changing attachment fails the update rather than claiming full
coverage. Downloads never occur. Missing/unopened media remain unavailable.

Use archive-update with the same arguments to create a NEW full generation. This is
an explicit update, not a background sync. Older generations remain usable; records
are not merged between generations. A newly empty local history does not destroy an
old archive. Account-directory identity is checked; migrated directories require a
new archive. A lock prevents concurrent writers. A stale lock after a crash requires
checking the prior task has ended before removing only that lock.

## Use after logout or while signed into B

`archive-info --archive <directory> --json` shows save time and attachment policy.
`archive-history --archive <directory> --json` lists generations.
`archive-list --archive <directory> --confirm-read-archive --json` lists conversations.
`archive-export --archive <directory> --conversation-id <opaque-id>
 --output-dir <separate-directory> --confirm-read-archive
 [--start <time>] [--end <time>] [--include text,image,...] [--include-assets] --json`

Use --generation <id> to select an earlier save for info/list/export. Offline export
defaults to ALL message kinds, including emoticons/system. Still translate the user's
selection precisely. No process or network operations are needed. Report message
counts and unavailable media from the output manifest. Speech transcription and
contact-only export remain available through the ordinary workflows; this first
offline release does not add those commands to the archive interface.

`archive-remove --archive <directory> --confirm-remove --json` renames it to a
recoverable .removed-* directory. This hides it from the normal active archive list;
it does not free disk space or securely erase the files. It can still be opened by
its recovery path. Do not permanently delete without a separate explicit request.

## Protection and limitations

AES-256-GCM encrypts each database/attachment and the manifest with a random archive
key protected using CURRENT USER Windows DPAPI. No WeChat database key is saved.
Image decoding information, if requested, is persisted only inside the encrypted
manifest. This is an explicit exception to the ordinary no-persistent-media-key mode.
Copying the directory to a friend/new Windows account is not a supported unlock or
migration method. Same-Windows-user software can decrypt it: no separate password
is provided in this release. Normal successful/error exits remove temporary plaintext;
a hard crash/power loss may leave user-temp files and requires local cleanup. Deletion
is not forensic erasure. Exports are ordinary readable ZIPs. Never place archives,
temporary data or exports in GitHub materials.
