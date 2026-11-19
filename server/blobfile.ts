import { readFileSync, writeFileSync } from 'node:fs';
import { BlobNotFoundError, BlobPreconditionFailedError, del, get, head, put } from '@vercel/blob';
import { db } from './db';

const KEY = 'habsos.db';
const LOCK_KEY = 'habsos.db.lock';
let seen = '';

export function blobEnabled() {
  // Vercel Blob uses platform OIDC in newly connected projects; that does not
  // require exposing a long-lived BLOB_READ_WRITE_TOKEN in process.env.
  return Boolean(process.env.VERCEL || process.env.BLOB_READ_WRITE_TOKEN);
}

function isBlobUnavailable(error: unknown) {
  const name = error && typeof error === 'object' && 'name' in error ? String((error as { name: string }).name) : '';
  const message = error instanceof Error ? error.message : String(error);
  return (
    name === 'BlobStoreSuspendedError'
    || /suspended/i.test(message)
    || /403 Forbidden/i.test(message)
    || /Failed to fetch blob/i.test(message)
  );
}

function isLockBusy(error: unknown) {
  const message = error instanceof Error ? error.message : String(error);
  return error instanceof BlobPreconditionFailedError || /already exists|precondition|conflict|409/i.test(message);
}

function wait(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function acquireDatabaseLock() {
  if (!blobEnabled()) return async () => {};
  const deadline = Date.now() + 12_000;
  while (Date.now() < deadline) {
    try {
      const lock = await put(LOCK_KEY, JSON.stringify({ createdAt: new Date().toISOString() }), {
        access: 'private',
        addRandomSuffix: false,
        allowOverwrite: false,
        contentType: 'application/json',
        cacheControlMaxAge: 60,
      });
      return async () => {
        try {
          await del(LOCK_KEY, lock.etag ? { ifMatch: lock.etag } : undefined);
        } catch (error) {
          console.error('Could not release shared database lock.', error);
        }
      };
    } catch (error) {
      if (!isLockBusy(error)) throw error;
      try {
        const existing = await head(LOCK_KEY);
        if (Date.now() - existing.uploadedAt.getTime() > 30_000) {
          await del(LOCK_KEY, { ifMatch: existing.etag });
          continue;
        }
      } catch (headError) {
        if (!(headError instanceof BlobNotFoundError) && !isLockBusy(headError)) throw headError;
      }
      await wait(180);
    }
  }
  throw new Error('Database is busy. Please retry.');
}

export async function pullDatabase(dest: string): Promise<'written' | 'current' | 'absent'> {
  if (!blobEnabled()) return 'absent';
  try {
    const meta = await head(KEY);
    if (meta.etag && meta.etag === seen) return 'current';
    const downloaded = await get(KEY, { access: 'private', useCache: false, ifNoneMatch: seen || undefined });
    if (!downloaded) return 'absent';
    if (downloaded.statusCode === 304) {
      seen = meta.etag;
      return 'current';
    }
    const bytes = Buffer.from(await new Response(downloaded.stream).arrayBuffer());
    writeFileSync(`${dest}.incoming`, bytes);
    seen = downloaded.blob.etag || meta.etag;
    return 'written';
  } catch (error) {
    if (error instanceof BlobNotFoundError) return 'absent';
    const message = isBlobUnavailable(error) ? 'Shared database blob is unavailable.' : 'Could not read the shared database.';
    console.error(message, error);
    throw new Error(message, { cause: error });
  }
}

export async function pushDatabase(src: string) {
  if (!blobEnabled()) return;
  try {
    try {
      db.exec('PRAGMA wal_checkpoint(TRUNCATE)');
    } catch {
      /* delete-journal mode has nothing to checkpoint */
    }
    const saved = await put(KEY, readFileSync(src), {
      access: 'private',
      addRandomSuffix: false,
      allowOverwrite: true,
      ifMatch: seen || undefined,
      contentType: 'application/octet-stream',
      cacheControlMaxAge: 60,
    });
    if (saved.etag) seen = saved.etag;
  } catch (error) {
    const message = error instanceof BlobPreconditionFailedError
      ? 'The database changed while saving. Please retry.'
      : isBlobUnavailable(error)
        ? 'Shared database persistence is unavailable.'
        : 'Could not persist the shared database.';
    console.error(message, error);
    throw new Error(message, { cause: error });
  }
}
