import { renameSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { pullDatabase, pushDatabase } from './blobfile';
import { adoptIncoming } from './db';
import { app } from './http';
import { seed } from './seed';

let booted = false;
let tail: Promise<void> = Promise.resolve();

function lock<T>(fn: () => Promise<T>) {
  const run = tail.then(fn, fn);
  tail = run.then(() => undefined, () => undefined);
  return run;
}

function incomingUrl(req: IncomingMessage) {
  const current = req.url || '/';
  const pathOnly = current.split('?')[0];
  const collapsed = pathOnly === '/api/index' || pathOnly === '/index' || pathOnly === '/api';
  if (!collapsed) return current;
  const names = ['x-forwarded-uri', 'x-vercel-original-url', 'x-original-url', 'x-invoke-path', 'x-matched-path', 'x-forwarded-url'];
  for (const name of names) {
    const value = req.headers[name];
    const header = Array.isArray(value) ? value[0] : value;
    if (typeof header === 'string' && header.startsWith('/api/') && !header.startsWith('/api/index')) return header;
  }
  return current;
}

function apiUrl(req: IncomingMessage) {
  const raw = incomingUrl(req);
  if (raw === '/api' || raw.startsWith('/api/')) return raw;
  const queryAt = raw.indexOf('?');
  const path = queryAt === -1 ? raw : raw.slice(0, queryAt);
  const query = queryAt === -1 ? '' : raw.slice(queryAt);
  const suffix = path.startsWith('/') ? path : `/${path}`;
  return `/api${suffix === '/' ? '' : suffix}${query}`;
}

async function refresh() {
  const dest = process.env.DB_PATH || '/tmp/habsos.db';
  const status = await pullDatabase(dest);
  if (!booted) {
    if (status === 'written') renameSync(`${dest}.incoming`, dest);
    await seed();
    // Do not serve requests until the initial database snapshot is durable.
    await pushDatabase(dest);
    booted = true;
    return;
  }
  if (status === 'written') adoptIncoming();
}

function isLive(req: IncomingMessage) {
  return (req.url || '').includes('/events');
}

function appResponse(req: IncomingMessage, res: ServerResponse, persist: boolean) {
  return new Promise<void>((resolve, reject) => {
    res.once('finish', () => resolve());
    res.once('error', reject);

    if (persist) {
      const finish = res.end.bind(res);
      let ending = false;
      res.end = ((...args: any[]) => {
        if (ending) return res;
        ending = true;
        const dest = process.env.DB_PATH || '/tmp/habsos.db';
        void pushDatabase(dest).then(
          () => finish.apply(res, args),
          (error: unknown) => {
            console.error('Database mutation could not be persisted.', error);
            if (!res.headersSent) {
              res.statusCode = 503;
              res.removeHeader('Content-Length');
              res.removeHeader('ETag');
              res.removeHeader('Set-Cookie');
              res.setHeader('Content-Type', 'application/json; charset=utf-8');
              finish(JSON.stringify({
                error: error instanceof Error ? error.message : 'The shared database could not be saved.',
                code: 'DATABASE_PERSISTENCE',
              }));
            } else {
              finish(...args);
            }
          },
        );
        return res;
      }) as typeof res.end;
    }

    try {
      app(req, res);
    } catch (error) {
      reject(error);
    }
  });
}

export const maxDuration = 60;

export default function handler(req: IncomingMessage, res: ServerResponse) {
  return lock(async () => {
    try {
      await refresh();
      req.url = apiUrl(req);
      if (isLive(req)) {
        app(req, res);
        return;
      }
      const method = req.method || 'GET';
      await appResponse(req, res, method !== 'GET' && method !== 'HEAD');
    } catch (error) {
      console.error(error);
      if (!res.headersSent) {
        const message = error instanceof Error ? error.message : 'The API could not load the database.';
        res.statusCode = /database|blob|persistent storage/i.test(message) ? 503 : 500;
        res.setHeader('Content-Type', 'application/json; charset=utf-8');
        res.end(JSON.stringify({
          error: message,
          code: res.statusCode === 503 ? 'DATABASE_PERSISTENCE' : 'SERVER',
        }));
      }
    }
  });
}
