import argparse
import json
import sys
from .store import Store
from .ingest import CredentialError


def main():
    parser = argparse.ArgumentParser(prog='pa')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('status', 'serve', 'refresh', 'profile', 'pair', 'migrate', 'compile', 'relabel', 'mcp'):
        sub = commands.add_parser(name)
        sub.add_argument('--store', default='demo/store')
        if name == 'migrate':
            sub.add_argument('--ontology', help='OGS YAML to store; requires RELATE_PREVIEW=ontology')
        if name == 'profile':
            sub.add_argument('--timezone', default='Asia/Shanghai')
        if name == 'serve':
            sub.add_argument('--port', type=int, default=8000)
    sub = commands.add_parser('lint')
    sub.add_argument('--store', default='demo/store')
    sub.add_argument('--stale-proposals', action='store_true', required=True)
    sub.add_argument('--json', action='store_true')
    sub = commands.add_parser('sync')
    sub.add_argument('connector', choices=('local-agents','chat-archive'))
    sub.add_argument('--store', default=str(__import__('pathlib').Path.home() / '.local/share/prompt-archaeology/store'))
    sub.add_argument('--watch', action='store_true')
    sub.add_argument('--dry-run', action='store_true')
    sub = commands.add_parser('import')
    sub.add_argument('platform', choices=('chatgpt','gemini'))
    sub.add_argument('--dry-run', action='store_true')
    sub.add_argument('files', nargs='+')
    sub.add_argument('--store', required=True)
    sub = commands.add_parser('ingest')
    sub.add_argument('--dry-run', action='store_true')
    sub.add_argument('files', nargs='+')
    sub.add_argument('--store', required=True)
    sub.add_argument('--limit', type=int)
    sub.add_argument('--since')
    sub.add_argument('--offline', action='store_true')
    sub.add_argument('--workers', type=int, default=12)
    sub = commands.add_parser('query')
    sub.add_argument('name', choices=('retries','revisits','corrections','profile','retry-chain','search','recall'))
    sub.add_argument('text', nargs='?')
    sub.add_argument('--store', default='demo/store')
    sub.add_argument('--task', default='')
    sub = commands.add_parser('enrich')
    sub.add_argument('--store', required=True)
    sub.add_argument('--workers', type=int, default=24)
    sub.add_argument('--threshold', type=float, default=None)
    sub = commands.add_parser('bench')
    bench_commands = sub.add_subparsers(dest='bench_command', required=True)
    for name in ('mine', 'export'):
        bench = bench_commands.add_parser(name)
        bench.add_argument('--store', default=str(__import__('pathlib').Path.home() / '.local/share/prompt-archaeology/store'))
        if name == 'mine':
            bench.add_argument('--dry-run', action='store_true')
        else:
            bench.add_argument('id', nargs='?')
            bench.add_argument('--all', action='store_true')
            bench.add_argument('--out', required=True)
    args = parser.parse_args()
    if args.command == 'lint':
        from .wiki import stale_proposals
        with Store(args.store,read_only=True) as db:result=stale_proposals(db)
        if args.json:print(json.dumps(result,ensure_ascii=False,indent=2))
        else:
            print(f"Proposed, never landed · as of {result['as_of'] or 'unknown'} · older than 30 days")
            for f in result['proposals']:
                print(f"{f['age_days']}d · {f['subject_label']}: {f['statement']} · " + ', '.join(c['id'] for c in f['evidence']))
            if not result['proposals']:print('No stale proposals in the compiled wiki. Run pa compile after changing sources.')
        return
    if args.command == 'bench':
        from .bench import mine, export_task, cards
        try:
            if args.bench_command == 'mine':
                rows = mine(args.store, dry_run=args.dry_run)
                print(json.dumps([{k:r[k] for k in ('id','title','status','score','reasons')} for r in rows], ensure_ascii=False, indent=2))
            else:
                if bool(args.id) == args.all:
                    parser.error('Specify exactly one task id or --all')
                if args.all:
                    from .bench_export import emit
                    with Store(args.store,read_only=True) as db:
                        rows=db.execute('MATCH(b:BenchTask) RETURN b.evidence AS evidence ORDER BY b.id')
                    for row in rows:
                        print(emit(json.loads(row['evidence']),args.out))
                else:
                    print(export_task(args.store,args.id,args.out))
        except (ValueError, OSError) as error:
            parser.error(str(error))
        return
    if args.command == 'import':
        from .connectors.file_importers import import_files, ImportError
        try:
            print(json.dumps(import_files(args.platform,args.files,args.store,dry_run=args.dry_run)))
        except (ImportError,OSError):
            parser.error('File import failed: malformed, unsupported or unreadable export. Check the source format and timestamps.')
        return
    if args.command == 'sync':
        if args.watch and args.dry_run:parser.error('--dry-run is a one-shot preview; omit --watch')
        if args.connector == 'chat-archive':
            if args.watch:
                parser.error('--watch is only available for local-agents')
            from .connectors.chat_archive import sync, ArchiveError
            try:
                print(json.dumps(sync(args.store,dry_run=args.dry_run)))
            except ArchiveError as error:
                parser.error(str(error))
        else:
            from .local_agents import sync, watch
            if args.watch:
                try:
                    watch(args.store, on_sync=lambda result: print(json.dumps(result), flush=True))
                except KeyboardInterrupt:
                    pass
            else:
                print(json.dumps(sync(args.store,dry_run=args.dry_run)))
        return
    if args.command == 'enrich':
        if not 1 <= args.workers <= 32:
            parser.error('--workers must be between 1 and 32')
        from .enrich import enrich
        try:
            print(json.dumps(enrich(args.store,args.workers,args.threshold)))
        except CredentialError as error:
            parser.error(str(error))
        return
    if args.command == 'query':
        from .query import run_query
        if args.name in ('search', 'recall') and not args.text:
            parser.error(f'{args.name.capitalize()} requires query text')
        with Store(args.store,read_only=True) as db:
            if args.name == 'search':
                from .search import search
                rows = search(db,args.text)
            elif args.name == 'recall':
                from .recall import recall_topic
                rows = recall_topic(db,args.text)
                print(json.dumps(rows,ensure_ascii=False,indent=2))
                if rows.get('search_degraded'):
                    err_detail = rows.get('search_error') or 'local search unavailable'
                    sys.stderr.write(f'Warning: recall search degraded ({err_detail})\n')
                    if rows.get('match_status') == 'unavailable':
                        sys.exit(1)
                return
            else:
                rows = run_query(db,args.name,args.task)
            print(json.dumps(rows,ensure_ascii=False,indent=2))
        return
    if args.command == 'ingest':
        if args.limit is not None and args.limit < 1:
            parser.error('--limit must be positive')
        if not 1 <= args.workers <= 32:
            parser.error('--workers must be between 1 and 32')
        if args.dry_run:
            from .preview import normalized
            from .ingest import read_conversations
            print(json.dumps(normalized(read_conversations(args.files,args.since,args.limit),args.store,args.offline)))
            return
        from .ingest import ingest
        try:
            print(json.dumps(ingest(args.files,args.store,args.since,args.limit,args.offline,args.workers)))
        except CredentialError as error:
            parser.error(str(error))
        return
    if args.command == 'relabel':
        from .relabel import relabel
        with Store(args.store) as db:
            print(json.dumps(relabel(db)))
        return
    if args.command == 'compile':
        from .wiki import wiki_stats
        from .profile import build_profile, load_profile
        with Store(args.store) as db:
            old=load_profile(db)
            build_profile(db,old['timezone'] if old else 'UTC')
            print(json.dumps(wiki_stats(db)))
        return
    if args.command == 'migrate':
        from .ontology import migrate
        print(json.dumps(migrate(args.store,args.ontology)))
        return
    if args.command == 'pair':
        from .connectors.browser_extension import pairing_token
        print(pairing_token(args.store))
        return
    if args.command == 'profile':
        from .profile import build_profile
        with Store(args.store) as db:
            try:
                result = build_profile(db,args.timezone)
            except ValueError as error:
                parser.error(str(error))
            print(json.dumps(result,ensure_ascii=False,indent=2))
        return
    if args.command == 'refresh':
        from .ingest import rebuild_edges
        with Store(args.store) as db:
            print(json.dumps({'history_edges':rebuild_edges(db)}))
        return
    if args.command == 'mcp':
        from .mcp_server import serve_stdio
        try:
            serve_stdio(args.store)
        except (FileNotFoundError, OSError) as error:
            parser.error(str(error))
        return
    if args.command == 'status':
        with Store(args.store, read_only=True) as db:
            print(json.dumps(db.execute('MATCH (n) RETURN count(n) AS nodes')))
    elif args.command == 'serve':
        from .web import create_app
        create_app(args.store).run(host='127.0.0.1', port=args.port, threaded=False)


if __name__ == '__main__':
    main()
