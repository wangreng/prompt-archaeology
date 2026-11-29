from flask import Flask
from .store import Store


def create_app(store):
    app = Flask(__name__)

    @app.get('/')
    def index():
        with Store(store, read_only=True) as db:
            count = db.execute('MATCH (n) RETURN count(n) AS nodes')[0]['nodes']
        return f'''<!doctype html><html lang="en"><title>Prompt Archaeology</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<body style="background:#f6f5f1;color:#252923;font:16px system-ui;margin:64px auto;max-width:1000px;padding:24px">
<small>LOCAL RESEARCH NOTEBOOK / RELATE</small><h1>Prompt Archaeology</h1>
<p>Did the model get better, or did you?</p><hr><p>Graph connected · {count} nodes</p>
<p>Conversation comparisons arrive in milestone 3.</p></body></html>'''
    return app
