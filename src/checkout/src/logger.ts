import { LoggerService } from '@nestjs/common';

export function checkoutEvent(severity: string, event: string, fields: Record<string, string | number> = {}): void {
  process.stdout.write(JSON.stringify({ timestamp: new Date().toISOString(), severity,
    service: 'checkout', environment: process.env.TERO_ENVIRONMENT || 'local', event, ...fields }) + '\n');
}

// Framework exception messages/stacks may contain customer input or URLs.
// HTTP records retain route, status and duration without those payloads.
export class SafeLogger implements LoggerService {
  log(_message: unknown) { checkoutEvent('INFO', 'framework_log'); }
  error(_message: unknown) { checkoutEvent('ERROR', 'framework_error'); }
  warn(_message: unknown) { checkoutEvent('WARN', 'framework_warning'); }
  debug(_message: unknown) { checkoutEvent('DEBUG', 'framework_debug'); }
  verbose(_message: unknown) { checkoutEvent('DEBUG', 'framework_verbose'); }
  fatal(_message: unknown) { checkoutEvent('ERROR', 'framework_fatal'); }
}
