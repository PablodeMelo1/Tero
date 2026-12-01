import { Injectable, NestMiddleware } from '@nestjs/common';
import { Request, Response, NextFunction } from 'express';
import { checkoutEvent } from '../logger';

@Injectable()
export class LoggerMiddleware implements NestMiddleware {
  use(request: Request, response: Response, next: NextFunction) {
    const startAt = process.hrtime.bigint();
    let recorded = false;
    const complete = () => {
      if (recorded) return;
      recorded = true;
      const route = typeof request.route?.path === 'string' ? request.route.path : '/unmatched';
      if (route === '/health') return;
      const status = response.writableFinished ? response.statusCode : 499;
      checkoutEvent(status >= 500 ? 'ERROR' : status >= 400 ? 'WARN' : 'INFO', 'http_request', {
        method: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'].includes(request.method) ? request.method : 'OTHER',
        route, status, duration_ms: Number(process.hrtime.bigint() - startAt) / 1e6,
      });
    };
    response.once('finish', complete);
    response.once('close', complete);
    next();
  }
}
