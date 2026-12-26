"""Opt-in newline-delimited JSON events, isolated to one HTTP request."""
from functools import wraps
from io import BytesIO
from queue import SimpleQueue
from threading import Thread

from flask import Response, current_app, g, has_request_context, request

STREAM = 'application/x-ndjson'


def report(percent, stage):
    if has_request_context() and hasattr(g, 'events'):
        g.events.put({'percent': int(percent), 'stage': stage})


def tracked(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if request.accept_mimetypes.best != STREAM:
            return view(*args, **kwargs)
        # Flask closes the original multipart files when the view returns.
        # Give the worker a separate, size-limited input stream and request lifetime.
        app = current_app._get_current_object()
        env = request.environ.copy()
        env.pop('werkzeug.request', None)
        env['wsgi.input'] = BytesIO(request.get_data(cache=False))
        events = SimpleQueue()

        def run():
            with app.request_context(env):
                process()

        def process():
            g.events = events
            try:
                result = current_app.make_response(view(*args, **kwargs))
                body = result.get_json()
                events.put({'error': body['error']} if result.status_code >= 400 else {'result': body})
            except Exception:
                current_app.logger.exception('Processing failed')
                events.put({'error': '处理失败，请检查资料或所选候选图后重试。'})

        def stream():
            Thread(target=run, daemon=True).start()
            while True:
                event = events.get()
                yield app.json.dumps(event) + '\n'
                if 'percent' not in event:
                    break

        return Response(stream(), mimetype=STREAM, headers={'Cache-Control': 'no-store'})
    return wrapper
