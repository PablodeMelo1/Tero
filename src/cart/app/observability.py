"""JSON logs with bounded fields; customer input and exceptions stay private."""
from datetime import datetime, timezone
import json
import logging
import os
import sys
import time


class SafeFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            'timestamp': datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            'severity': 'WARN' if record.levelname == 'WARNING' else record.levelname,
            'service': 'cart', 'environment': os.environ.get('TERO_ENVIRONMENT', 'local'),
            'event': 'runtime', 'component': record.name,
        }
        # The middleware owns these fields; do not serialize arbitrary messages,
        # args or tracebacks from Uvicorn/psycopg2 (which may contain input/DSNs).
        if hasattr(record, 'http_fields'):
            entry.update(record.http_fields)
            entry['event'] = 'http_request'
        return json.dumps(entry, separators=(',', ':'))


def configure_logs():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(SafeFormatter())
    logging.getLogger().handlers = [handler]
    logging.getLogger().setLevel(logging.INFO)
    logging.getLogger('uvicorn.access').disabled = True


class RequestLogMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        began = time.perf_counter()
        status = 500

        async def observe(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
            await send(message)

        try:
            await self.app(scope, receive, observe)
        finally:
            route = getattr(scope.get('route'), 'path', '/unmatched')
            if route not in ('/health', '/metrics'):
                level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
                method = scope.get('method')
                logging.getLogger('tero.http').log(level, 'http_request', extra={'http_fields': {
                    'method': method if method in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS') else 'OTHER',
                    'route': route, 'status': status,
                    'duration_ms': round((time.perf_counter() - began) * 1000, 3),
                }})
