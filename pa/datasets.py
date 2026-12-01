"""Named local stores shared by the fieldbook, wiki and graph views."""
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from flask import abort, current_app, request


def selected_dataset():
    name=request.args.get('dataset','store')
    paths=current_app.config['DATASETS']
    if name not in paths:abort(400)
    path=paths[name]
    if not (path/'manifest.json').exists():abort(404)
    return name,path


def dataset_url(url):
    """Carry explicit selection through local links, preserving fragments."""
    parts=urlsplit(url)
    name=request.args.get('dataset')
    if not name or parts.netloc or parts.scheme:return url
    query=dict(parse_qsl(parts.query))
    query.setdefault('dataset',name)
    return urlunsplit(parts._replace(query=urlencode(query)))


def register(app,store):
    root=Path(__file__).resolve().parents[1]
    app.config['DATASETS']={'store':store,'demo':root/'demo/store','persona':root/'demo/persona/store'}
    @app.url_defaults
    def carry_dataset(endpoint,values):
        if endpoint!='static' and request.args.get('dataset') and not values.get('dataset'):
            values['dataset']=request.args['dataset']

    @app.context_processor
    def context():
        name=request.args.get('dataset','store')
        paths=app.config['DATASETS']
        labels={'store':'Synthetic demo' if store==paths['demo'] else 'Current store','demo':'Synthetic demo','persona':'Persona · real structure'}
        unique={}
        for key,path in paths.items():
            if (path/'manifest.json').exists() and (path not in unique or key==name):
                unique[path]=(key,labels[key])
        choices=list(unique.values())
        return dict(dataset=name,wiki_dataset=request.args.get('dataset'),dataset_choices=choices,dataset_url=dataset_url,persona=paths.get(name)==paths['persona'])
