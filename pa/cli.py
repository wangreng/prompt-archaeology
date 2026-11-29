import argparse
import json
from .store import Store


def main():
    parser = argparse.ArgumentParser(prog='pa')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('status', 'serve'):
        sub = commands.add_parser(name)
        sub.add_argument('--store', default='demo/store')
        if name == 'serve':
            sub.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if args.command == 'status':
        with Store(args.store, read_only=True) as db:
            print(json.dumps(db.execute('MATCH (n) RETURN count(n) AS nodes')))
    elif args.command == 'serve':
        from .web import create_app
        create_app(args.store).run(host='127.0.0.1', port=args.port, threaded=False)
