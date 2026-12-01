import { ErrorRequestHandler, RequestHandler } from 'express';

export function logEvent(severity: string, event: string, fields: Record<string, string | number> = {}): void {
  process.stdout.write(JSON.stringify({ timestamp: new Date().toISOString(), severity,
    service: 'ui', environment: process.env.TERO_ENVIRONMENT || 'local', event, ...fields }) + '\n');
}

export const requestLog: RequestHandler = (req, res, next) => {
  const start = process.hrtime.bigint();
  // Record a fixed proxy family, never customer IDs, queries, headers or bodies.
  const family = ['catalog', 'carts', 'checkout', 'orders'].find(name =>
    req.path === `/api/${name}` || req.path.startsWith(`/api/${name}/`));
  const route = family ? `/api/${family}/*` : req.path === '/health' ? '/health' : '/static-or-unmatched';
  let recorded = false;
  const complete = () => {
    if (recorded || route === '/health') return;
    recorded = true;
    const status = res.writableFinished ? res.statusCode : 499;
    logEvent(status >= 500 ? 'ERROR' : status >= 400 ? 'WARN' : 'INFO', 'http_request', {
      method: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'].includes(req.method) ? req.method : 'OTHER',
      route, status, duration_ms: Number(process.hrtime.bigint() - start) / 1e6,
    });
  };
  res.once('finish', complete);
  res.once('close', complete);
  next();
};

// Proxy errors can include target URLs. Keep their arguments out of the logs.
export const proxyLogger = {
  info: () => logEvent('INFO', 'proxy_info'),
  warn: () => logEvent('WARN', 'proxy_warning'),
  error: () => logEvent('ERROR', 'proxy_error'),
};

export const requestError: ErrorRequestHandler = (error, _req, res, _next) => {
  if (res.headersSent) { res.destroy(); return; }
  const status = Number.isInteger(error?.status) && error.status >= 400 && error.status <= 599 ? error.status : 500;
  res.status(status).json({ error: 'Request failed' });
};
