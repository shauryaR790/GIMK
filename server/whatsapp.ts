import { createCipheriv, createDecipheriv, createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { env } from './env';
import { get } from './db';
import { CAFE_ID } from './ids';

export type WhatsAppSendResult =
  | { ok: true; messageId: string; raw: unknown }
  | { ok: false; permanent: boolean; status: number; error: string; retryAfterMs?: number; raw?: unknown };

type SettingsRow = {
  phone_number_id: string;
  waba_id: string;
  graph_version: string;
  webhook_verify_token: string;
  access_token_enc?: string;
  connection_method?: string;
  coexistence_status?: string;
  last_sync_at?: string | null;
  automations_json?: string;
};

function settings() {
  return get<SettingsRow>(
    `SELECT phone_number_id, waba_id, graph_version, webhook_verify_token,
            IFNULL(access_token_enc,'') AS access_token_enc,
            IFNULL(connection_method,'env') AS connection_method,
            IFNULL(coexistence_status,'') AS coexistence_status,
            last_sync_at,
            IFNULL(automations_json,'{}') AS automations_json
     FROM whatsapp_settings WHERE cafe_id = ?`,
    [CAFE_ID],
  );
}

function tokenKey() {
  return createHash('sha256').update(`wa:${env.sessionSecret}`).digest();
}

/** Encrypt a restaurant-scoped access token for multi-tenant storage. Never log the plaintext. */
export function encryptAccessToken(token: string) {
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', tokenKey(), iv);
  const enc = Buffer.concat([cipher.update(token, 'utf8'), cipher.final()]);
  const tag = cipher.getAuthTag();
  return Buffer.concat([iv, tag, enc]).toString('base64');
}

export function decryptAccessToken(blob: string) {
  if (!blob) return '';
  try {
    const buf = Buffer.from(blob, 'base64');
    const iv = buf.subarray(0, 12);
    const tag = buf.subarray(12, 28);
    const data = buf.subarray(28);
    const decipher = createDecipheriv('aes-256-gcm', tokenKey(), iv);
    decipher.setAuthTag(tag);
    return Buffer.concat([decipher.update(data), decipher.final()]).toString('utf8');
  } catch {
    return '';
  }
}

export function accessTokenForCafe() {
  const row = settings();
  const fromDb = row?.access_token_enc ? decryptAccessToken(row.access_token_enc) : '';
  return fromDb || env.whatsappAccessToken || '';
}

export function whatsappMissing(): string[] {
  const row = settings();
  const missing: string[] = [];
  if (!accessTokenForCafe()) missing.push('WHATSAPP_ACCESS_TOKEN');
  if (!(env.whatsappPhoneNumberId || row?.phone_number_id)) missing.push('WHATSAPP_PHONE_NUMBER_ID');
  if (!(env.whatsappWabaId || row?.waba_id)) missing.push('WHATSAPP_BUSINESS_ACCOUNT_ID');
  if (!env.whatsappAppSecret) missing.push('WHATSAPP_APP_SECRET');
  if (!(env.whatsappVerifyToken || row?.webhook_verify_token)) missing.push('WHATSAPP_WEBHOOK_VERIFY_TOKEN');
  return missing;
}

export function whatsappReady() {
  return whatsappMissing().length === 0;
}

function graphBase() {
  const row = settings();
  const version = (row?.graph_version || env.whatsappGraphVersion || 'v21.0').replace(/^\/*/, '');
  return `https://graph.facebook.com/${version}`;
}

export function phoneNumberId() {
  return env.whatsappPhoneNumberId || settings()?.phone_number_id || '';
}

export function wabaId() {
  return env.whatsappWabaId || settings()?.waba_id || '';
}

function verifyToken() {
  return env.whatsappVerifyToken || settings()?.webhook_verify_token || '';
}

function authHeaders() {
  return {
    Authorization: `Bearer ${accessTokenForCafe()}`,
    'Content-Type': 'application/json',
  };
}

export function toWhatsAppNumber(mobile: string) {
  const digits = mobile.replace(/\D/g, '');
  if (digits.length === 10) return `91${digits}`;
  if (digits.length === 12 && digits.startsWith('91')) return digits;
  if (digits.length > 10) return digits;
  return '';
}

async function graphJson<T>(path: string, init?: RequestInit): Promise<{ ok: boolean; status: number; payload: T & { error?: { message?: string; code?: number } } }> {
  const response = await fetch(`${graphBase()}${path.startsWith('/') ? path : `/${path}`}`, {
    ...init,
    headers: { ...authHeaders(), ...(init?.headers || {}) },
  });
  const payload = (await response.json().catch(() => ({}))) as T & { error?: { message?: string; code?: number } };
  return { ok: response.ok, status: response.status, payload };
}

export async function sendWhatsAppTemplate(input: {
  to: string;
  templateName: string;
  language: string;
  parameters: string[];
}): Promise<WhatsAppSendResult> {
  const missing = whatsappMissing();
  if (missing.length) {
    return { ok: false, permanent: true, status: 0, error: `WhatsApp is not configured (${missing.join(', ')}).` };
  }
  const to = toWhatsAppNumber(input.to);
  if (!to) return { ok: false, permanent: true, status: 0, error: 'Invalid phone number.' };
  const body: Record<string, unknown> = {
    messaging_product: 'whatsapp',
    to,
    type: 'template',
    template: {
      name: input.templateName,
      language: { code: input.language || 'en' },
      components: input.parameters.length
        ? [{ type: 'body', parameters: input.parameters.map((text) => ({ type: 'text', text: text || '-' })) }]
        : [],
    },
  };
  const response = await fetch(`${graphBase()}/${phoneNumberId()}/messages`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({})) as {
    messages?: { id?: string }[];
    error?: { message?: string; code?: number };
  };
  if (!response.ok) {
    const retryAfter = Number(response.headers.get('retry-after') || 0);
    const permanent = response.status === 400 || response.status === 401 || response.status === 403 || response.status === 404;
    return {
      ok: false,
      permanent,
      status: response.status,
      error: payload.error?.message || `WhatsApp API ${response.status}`,
      retryAfterMs: response.status === 429 ? Math.max(1, retryAfter) * 1000 : undefined,
      raw: payload,
    };
  }
  const messageId = payload.messages?.[0]?.id || '';
  if (!messageId) return { ok: false, permanent: false, status: response.status, error: 'WhatsApp accepted the request without a message id.', raw: payload };
  return { ok: true, messageId, raw: payload };
}

/** Free-form text — only valid inside the customer-service window after the user messaged you. */
export async function sendWhatsAppText(input: { to: string; body: string }): Promise<WhatsAppSendResult> {
  const missing = whatsappMissing();
  if (missing.length) {
    return { ok: false, permanent: true, status: 0, error: `WhatsApp is not configured (${missing.join(', ')}).` };
  }
  const to = toWhatsAppNumber(input.to);
  if (!to) return { ok: false, permanent: true, status: 0, error: 'Invalid phone number.' };
  const text = input.body.trim();
  if (!text || text.length > 4096) return { ok: false, permanent: true, status: 0, error: 'Enter a message under 4096 characters.' };
  const response = await fetch(`${graphBase()}/${phoneNumberId()}/messages`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({
      messaging_product: 'whatsapp',
      to,
      type: 'text',
      text: { preview_url: false, body: text },
    }),
  });
  const payload = await response.json().catch(() => ({})) as {
    messages?: { id?: string }[];
    error?: { message?: string };
  };
  if (!response.ok) {
    return {
      ok: false,
      permanent: response.status === 400 || response.status === 401 || response.status === 403,
      status: response.status,
      error: payload.error?.message || `WhatsApp API ${response.status}`,
      raw: payload,
    };
  }
  const messageId = payload.messages?.[0]?.id || '';
  if (!messageId) return { ok: false, permanent: false, status: response.status, error: 'WhatsApp accepted the request without a message id.', raw: payload };
  return { ok: true, messageId, raw: payload };
}

export async function fetchWhatsAppTemplates() {
  const missing = whatsappMissing();
  if (missing.length) {
    throw new Error(`WhatsApp is not configured (${missing.join(', ')}).`);
  }
  const { ok, status, payload } = await graphJson<{
    data?: { id?: string; name: string; language: string; status: string; category: string; components?: { type: string; text?: string }[] }[];
  }>(`/${wabaId()}/message_templates?limit=200`);
  if (!ok) throw new Error(graphErrorMessage(payload, status));
  return payload.data ?? [];
}

function normalizeTemplateLanguage(raw: string) {
  const value = (raw || 'en_US').trim().replace('-', '_');
  if (!value || value.toLowerCase() === 'en') return 'en_US';
  return value;
}

function graphErrorMessage(payload: { error?: { message?: string; error_user_msg?: string; error_user_title?: string; error_data?: { details?: string } } }, status: number) {
  const err = payload.error;
  return err?.error_user_msg || err?.error_data?.details || err?.error_user_title || err?.message || `WhatsApp API ${status}`;
}

export async function createWhatsAppTemplate(input: {
  name: string;
  language: string;
  category: 'UTILITY' | 'MARKETING' | 'AUTHENTICATION';
  body: string;
  examples?: string[];
}) {
  const missing = whatsappMissing();
  if (missing.length) throw new Error(`WhatsApp is not configured (${missing.join(', ')}).`);
  const name = input.name.trim().toLowerCase().replace(/[^a-z0-9_]/g, '_').slice(0, 512);
  if (!name) throw new Error('Enter a template name.');
  const body = input.body.trim();
  if (!body) throw new Error('Enter a template body.');
  const language = normalizeTemplateLanguage(input.language);
  const positional = [...body.matchAll(/\{\{(\d+)\}\}/g)].map((match) => Number(match[1]));
  const named = [...body.matchAll(/\{\{([a-z][a-z0-9_]*)\}\}/gi)].map((match) => match[1]);
  const examples = (input.examples || []).map((item) => String(item || '').trim()).filter(Boolean);
  const bodyComponent: Record<string, unknown> = { type: 'BODY', text: body };
  if (positional.length) {
    const needed = Math.max(...positional);
    if (examples.length < needed) {
      throw new Error(`This body needs ${needed} example value(s) for {{1}}…{{${needed}}}.`);
    }
    bodyComponent.example = { body_text: [examples.slice(0, needed)] };
  } else if (named.length) {
    bodyComponent.example = {
      body_text_named_params: named.map((paramName, index) => ({
        param_name: paramName,
        example: examples[index] || `sample_${paramName}`,
      })),
    };
  }
  const components = [bodyComponent];
  const { ok, status, payload } = await graphJson<{
    id?: string;
    status?: string;
    category?: string;
    error?: { message?: string; error_user_msg?: string; error_user_title?: string; error_data?: { details?: string } };
  }>(`/${wabaId()}/message_templates`, {
    method: 'POST',
    body: JSON.stringify({
      name,
      language,
      category: input.category,
      parameter_format: named.length && !positional.length ? 'NAMED' : 'POSITIONAL',
      components,
    }),
  });
  if (!ok) throw new Error(graphErrorMessage(payload, status));
  return {
    id: payload.id || '',
    name,
    status: String(payload.status || 'PENDING').toUpperCase(),
    category: String(payload.category || input.category).toUpperCase(),
    language,
    raw: payload,
  };
}

export async function getWhatsAppTemplateByName(name: string, language = 'en') {
  const list = await fetchWhatsAppTemplates();
  return list.find((item) => item.name === name && (!language || item.language === language)) || null;
}

/** Exchange Embedded Signup authorization code for a long-lived business token (server-side only). */
export async function exchangeEmbeddedSignupCode(code: string) {
  if (!env.whatsappAppId || !env.whatsappAppSecret) {
    throw new Error('Set WHATSAPP_APP_ID and WHATSAPP_APP_SECRET for Embedded Signup.');
  }
  if (!code.trim()) throw new Error('Missing authorization code.');
  const url = new URL(`${graphBase()}/oauth/access_token`);
  url.searchParams.set('client_id', env.whatsappAppId);
  url.searchParams.set('client_secret', env.whatsappAppSecret);
  url.searchParams.set('code', code.trim());
  const response = await fetch(url);
  const payload = await response.json().catch(() => ({})) as {
    access_token?: string;
    error?: { message?: string };
  };
  if (!response.ok || !payload.access_token) {
    throw new Error(payload.error?.message || `Token exchange failed (${response.status}).`);
  }
  return payload.access_token;
}

export async function subscribeWabaToApp(waba: string, token: string) {
  const response = await fetch(`${graphBase()}/${waba}/subscribed_apps`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
  });
  const payload = await response.json().catch(() => ({})) as { success?: boolean; error?: { message?: string } };
  if (!response.ok) throw new Error(payload.error?.message || `Subscribe failed (${response.status}).`);
  return payload;
}

export async function fetchPhoneNumbersForWaba(waba: string, token: string) {
  const response = await fetch(`${graphBase()}/${waba}/phone_numbers?fields=id,display_phone_number,verified_name,quality_rating`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const payload = await response.json().catch(() => ({})) as {
    data?: { id: string; display_phone_number?: string; verified_name?: string }[];
    error?: { message?: string };
  };
  if (!response.ok) throw new Error(payload.error?.message || `Phone numbers failed (${response.status}).`);
  return payload.data ?? [];
}

export function verifyWhatsAppWebhookToken(mode: string, token: string, challenge: string) {
  if (mode !== 'subscribe') return null;
  if (!token || token !== verifyToken()) return null;
  return challenge;
}

export function verifyWhatsAppSignature(rawBody: Buffer | string, header: string | undefined) {
  if (!env.whatsappAppSecret) return false;
  const expected = 'sha256=' + createHmac('sha256', env.whatsappAppSecret).update(rawBody).digest('hex');
  const left = Buffer.from(expected);
  const right = Buffer.from(header || '');
  if (left.length !== right.length) return false;
  return timingSafeEqual(left, right);
}

export type WhatsAppStatusUpdate = {
  waMessageId: string;
  status: 'sent' | 'delivered' | 'read' | 'failed';
  errorCode: string;
  errorMessage: string;
  timestamp?: string;
};

export type WhatsAppIncomingMessage = {
  waMessageId: string;
  from: string;
  type: string;
  text: string;
  timestamp: string;
};

export type WhatsAppWebhookParse = {
  statuses: WhatsAppStatusUpdate[];
  messages: WhatsAppIncomingMessage[];
  echoes: WhatsAppIncomingMessage[];
  accountUpdates: unknown[];
  history: unknown[];
  smbAppState: unknown[];
  fields: string[];
};

export function parseWhatsAppWebhook(body: unknown): WhatsAppWebhookParse {
  const root = body as {
    entry?: {
      changes?: {
        field?: string;
        value?: {
          statuses?: { id?: string; status?: string; timestamp?: string; errors?: { code?: number; title?: string }[] }[];
          messages?: { id?: string; from?: string; type?: string; timestamp?: string; text?: { body?: string } }[];
          message_echoes?: { id?: string; from?: string; type?: string; timestamp?: string; text?: { body?: string } }[];
          history?: unknown[];
          state_sync?: unknown[];
          phone_number?: string;
          event?: string;
        };
      }[];
    }[];
  };
  const out: WhatsAppWebhookParse = {
    statuses: [],
    messages: [],
    echoes: [],
    accountUpdates: [],
    history: [],
    smbAppState: [],
    fields: [],
  };
  for (const entry of root.entry ?? []) {
    for (const change of entry.changes ?? []) {
      const field = String(change.field || '');
      if (field) out.fields.push(field);
      const value = change.value;
      if (!value) continue;
      if (field === 'account_update') {
        out.accountUpdates.push(value);
        continue;
      }
      if (field === 'history') {
        out.history.push(...(Array.isArray(value.history) ? value.history : [value]));
        continue;
      }
      if (field === 'smb_app_state_sync') {
        out.smbAppState.push(...(Array.isArray(value.state_sync) ? value.state_sync : [value]));
        continue;
      }
      for (const status of value.statuses ?? []) {
        const raw = String(status.status || '').toLowerCase();
        if (raw !== 'sent' && raw !== 'delivered' && raw !== 'read' && raw !== 'failed') continue;
        const err = status.errors?.[0];
        out.statuses.push({
          waMessageId: String(status.id || ''),
          status: raw,
          errorCode: err?.code != null ? String(err.code) : '',
          errorMessage: err?.title || '',
          timestamp: status.timestamp,
        });
      }
      for (const msg of value.messages ?? []) {
        out.messages.push({
          waMessageId: String(msg.id || ''),
          from: String(msg.from || ''),
          type: String(msg.type || ''),
          text: msg.text?.body || '',
          timestamp: String(msg.timestamp || ''),
        });
      }
      for (const msg of value.message_echoes ?? []) {
        out.echoes.push({
          waMessageId: String(msg.id || ''),
          from: String(msg.from || ''),
          type: String(msg.type || ''),
          text: msg.text?.body || '',
          timestamp: String(msg.timestamp || ''),
        });
      }
      if (field === 'smb_message_echoes' && !value.message_echoes?.length) {
        out.echoes.push({
          waMessageId: '',
          from: String(value.phone_number || ''),
          type: 'echo',
          text: '',
          timestamp: '',
        });
      }
    }
  }
  return out;
}

/** @deprecated use parseWhatsAppWebhook().statuses */
export function parseWhatsAppStatuses(body: unknown): WhatsAppStatusUpdate[] {
  return parseWhatsAppWebhook(body).statuses;
}
