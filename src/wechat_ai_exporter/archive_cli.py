"""Offline archive commands, loaded by the normal skill entrypoint."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from . import offline_archive as vault
from .chat_data import ChatDataset, parse_time_bound
from .exporter import export_chat
from .media import MediaResolver
from .models import ExportScope, MessageKind


def parser():
    p = argparse.ArgumentParser(prog='wechat-ai-export archive')
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('archive-create', 'archive-update', 'archive-info', 'archive-history',
                 'archive-list', 'archive-export', 'archive-remove'):
        cmd = sub.add_parser(name)
        cmd.add_argument('--archive', required=True, type=Path)
        cmd.add_argument('--json', action='store_true')
        if name in {'archive-info', 'archive-list', 'archive-export'}:
            cmd.add_argument('--generation')
        if name in {'archive-create', 'archive-update'}:
            cmd.add_argument('--label', required=True)
            cmd.add_argument('--message-database', action='append', required=True)
            cmd.add_argument('--session-database', required=True)
            cmd.add_argument('--contact-database', required=True)
            cmd.add_argument('--voice-media-database', action='append', default=[])
            cmd.add_argument('--account-root', type=Path, required=True)
            cmd.add_argument('--include-assets', action='store_true')
            cmd.add_argument('--time-budget', type=float, default=20)
            cmd.add_argument('--confirm-read-process-memory', action='store_true')
            cmd.add_argument('--confirm-save-private-archive', action='store_true')
        if name == 'archive-remove':
            cmd.add_argument('--confirm-remove', action='store_true')
        if name in {'archive-list', 'archive-export'}:
            cmd.add_argument('--confirm-read-archive', action='store_true')
        if name == 'archive-export':
            cmd.add_argument('--conversation-id', required=True)
            cmd.add_argument('--start')
            cmd.add_argument('--end')
            cmd.add_argument('--include', default=','.join(k.value for k in MessageKind))
            cmd.add_argument('--output-dir', type=Path, required=True)
            cmd.add_argument('--include-assets', action='store_true')
            cmd.add_argument('--limit', type=int, default=1000000)
    return p


def run(args):
    name = args.command
    if name in {'archive-create', 'archive-update'}:
        if not (args.confirm_read_process_memory and args.confirm_save_private_archive):
            raise vault.ArchiveError('Confirm saving this account in an encrypted private archive and read-only key discovery.')
        from .cli import _auto_plaintext_bundle, _auto_sources_from_args
        sources = _auto_sources_from_args(args)
        for index, value in enumerate(args.voice_media_database):
            sources['media' if index == 0 else f'media-{index}'] = Path(value)
        account = args.account_root.resolve(strict=True)
        destination = args.archive.resolve()
        if destination.is_relative_to(account) or account.is_relative_to(destination):
            raise vault.ArchiveError('Archive and WeChat data directories must be separate.')
        exists = (destination / 'CURRENT').exists()
        if name == 'archive-create' and exists:
            raise vault.ArchiveError('Archive exists; use archive-update.')
        if name == 'archive-update' and not exists:
            raise vault.ArchiveError('No existing archive to update.')
        for source in sources.values():
            if not source.resolve(strict=True).is_relative_to(account / 'db_storage'):
                raise vault.ArchiveError('Every database must belong to the selected account directory.')
        binding = hashlib.sha256(str(account).casefold().encode('utf-8')).hexdigest()
        if (args.archive / 'CURRENT').exists() and vault.info(args.archive)['account_binding'] != binding:
            raise vault.ArchiveError('Account mismatch; no update performed.')
        with tempfile.TemporaryDirectory(prefix='wechat-archive-build-') as temp:
            root = Path(temp)
            with _auto_plaintext_bundle(sources, root / 'snapshots', root / 'plain',
                                        args.time_budget, derive_image_key=args.include_assets) as (plain, _, image_key, xor):
                return vault.save(args.archive, args.label, binding, plain,
                                  account_root=account if args.include_assets else None,
                                  image_key=image_key, image_xor_key=xor,
                                  update=name == 'archive-update')
    if name == 'archive-info':
        return vault.info(args.archive, args.generation)
    if name == 'archive-history':
        history = [vault.info(args.archive, p.name) for p in (args.archive / 'generations').iterdir() if p.is_dir()]
        return {'generations': sorted(history, key=lambda item: item['created_utc'], reverse=True)}
    if name == 'archive-remove':
        if not args.confirm_remove:
            raise vault.ArchiveError('Confirm removal of the selected archive.')
        return {'status': 'removed_recoverably', 'recovery_path': str(vault.remove(args.archive))}
    if not args.confirm_read_archive:
        raise vault.ArchiveError('Confirm reading the selected private archive.')
    if name == 'archive-export':
        # Do not publish decrypted exports into the encrypted archive itself.
        if args.output_dir.resolve().is_relative_to(args.archive.resolve()):
            raise vault.ArchiveError('Export destination must be outside the encrypted archive.')
    with vault.opened(args.archive, args.generation, include_assets=bool(getattr(args, 'include_assets', False))) as (root, meta):
        databases = {role: root / 'databases' / (role + '.db') for role in meta['database_roles']}
        dataset = ChatDataset([p for r, p in databases.items() if r == 'message' or r.startswith('message-')],
                              'weixin-4', databases['session'], databases['contact'])
        if name == 'archive-list':
            return {'archive_saved_utc': meta['created_utc'], 'conversations': [
                {'id': c.id, 'display_name': c.display_name, 'type': c.conversation_type,
                 'last_timestamp': c.last_timestamp} for c in dataset.conversations()]}
        scope = ExportScope(args.conversation_id, parse_time_bound(args.start), parse_time_bound(args.end),
                            frozenset(MessageKind(k.strip()) for k in args.include.split(',')))
        if scope.start_timestamp is not None and scope.end_timestamp is not None and scope.start_timestamp > scope.end_timestamp:
            raise vault.ArchiveError('Start time must not follow end time.')
        preview = dataset.preview(scope)
        resolver = None
        if args.include_assets:
            resolver = MediaResolver(root / 'account' if meta['assets_included'] else None,
                                     [p for r, p in databases.items() if r == 'media' or r.startswith('media-')],
                                     image_aes_key=bytes.fromhex(meta['image_key']) if meta['image_key'] else None,
                                     image_xor_key=meta['image_xor_key'], include_emoticons=MessageKind.EMOTICON in scope.include)
        result = export_chat(dataset, scope, args.output_dir, limit=max(1, min(args.limit, 1000000)), media_resolver=resolver)
        return {'status': 'export_ready', 'archive_saved_utc': meta['created_utc'],
                'preview': preview, 'archive': str(result.archive), 'message_count': result.message_count,
                'counts_by_kind': result.counts_by_kind,
                'voice_diagnostics': result.voice_diagnostics,
                'asset_archives': {k: str(v) for k, v in result.asset_archives.items()},
                'wechat_process_accessed': False, 'network_used': False}


def main(argv):
    args = parser().parse_args(argv)
    try:
        print(json.dumps(run(args), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        # Avoid exposing paths or private metadata in unexpected exceptions.
        print(str(exc) if isinstance(exc, vault.ArchiveError) else
              f'Offline archive operation failed ({type(exc).__name__}); existing generations remain available.', file=sys.stderr)
        return 3
