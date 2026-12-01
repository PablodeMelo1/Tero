import { ErrorRequestHandler, Request, RequestHandler, Response } from 'express';

export function adminEvent(severity: string, event: string, fields: Record<string, string | number> = {}): void {
  process.stdout.write(JSON.stringify({ timestamp: new Date().toISOString(), severity,
    service: 'admin', environment: process.env.TERO_ENVIRONMENT || 'local', event, ...fields }) + '\n');
}

export const auditRequest: RequestHandler = (request, response, next) => {
  const began = process.hrtime.bigint();
  let done = false;
  const record = () => {
    if (done) return;
    done = true;
    const route = typeof request.route?.path === 'string' ? request.route.path : '/unmatched';
    if (route === '/health') return;
    const status = response.writableFinished ? response.statusCode : 499;
    adminEvent(status >= 500 ? 'ERROR' : status >= 400 ? 'WARN' : 'INFO', 'http_request', {
      method: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'].includes(request.method) ? request.method : 'OTHER',
      route, status, duration_ms: Number(process.hrtime.bigint() - began) / 1e6,
    });
  };
  response.once('finish', record);
  response.once('close', record);
  next();
};

export const adminError: ErrorRequestHandler = (error, _req, response, _next) => {
  if (response.headersSent) { response.destroy(); return; }
  const status = Number.isInteger(error?.status) && error.status >= 400 && error.status <= 599
    ? error.status : error instanceof SyntaxError ? 400 : 500;
  response.status(status).json({ error: 'Request failed' });
};

export function safeAsync(handler: (request: Request, response: Response) => Promise<void>): RequestHandler {
  return (request, response, next) => { void handler(request, response).catch(next); };
}
