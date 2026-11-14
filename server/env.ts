import { existsSync, readFileSync } from 'node:fs';

if (process.env.VERCEL) {
  process.env.NODE_ENV = 'production';
  process.env.DB_PATH = '/tmp/habsos.db';
}

if (process.argv.includes('--prod')) {
  process.env.NODE_ENV = 'production';
}

function applyFile(file: string) {
  if (!existsSync(file)) return;
  const text = readFileSync(file, 'utf8');
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const eq = line.indexOf('=');
    if (eq === -1) continue;
    const key = line.slice(0, eq).trim();
    let value = line.slice(eq + 1).trim();
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1);
    }
    if (process.env[key] === undefined) process.env[key] = value;
  }
}

applyFile('.env');
if (!existsSync('.env')) applyFile('.env.example');

export const env = {
  nodeEnv: process.env.NODE_ENV || 'development',
  port: Number(process.env.PORT || 8787),
  sessionSecret: process.env.SESSION_SECRET || 'dev-only-change-me',
  /** When true, seed demo members/bookings/shifts. Leave off for production handovers. */
  seedDemo: process.env.SEED_DEMO === 'true',
  otpProvider: process.env.OTP_PROVIDER || (process.env.FAST2SMS_API_KEY ? 'fast2sms' : 'mock'),
  fast2smsApiKey: process.env.FAST2SMS_API_KEY || '',
  otpDevExpose: process.env.OTP_DEV_EXPOSE === 'true',
  adminEmail: process.env.ADMIN_EMAIL || 'admin@habs.cafe',
  adminPassword: process.env.ADMIN_PASSWORD || 'habsos-admin',
  dbPath: process.env.DB_PATH || './data/habsos.db',
  smsAccountSid: process.env.SMS_ACCOUNT_SID || '',
  smsAuthToken: process.env.SMS_AUTH_TOKEN || '',
  smsFrom: process.env.SMS_FROM || '',
  razorpayKeyId: process.env.RAZORPAY_KEY_ID || '',
  razorpayKeySecret: process.env.RAZORPAY_KEY_SECRET || '',
  whatsappAccessToken: process.env.WHATSAPP_ACCESS_TOKEN || '',
  whatsappPhoneNumberId: process.env.WHATSAPP_PHONE_NUMBER_ID || '',
  /** Prefer WHATSAPP_BUSINESS_ACCOUNT_ID; WHATSAPP_WABA_ID kept as alias. */
  whatsappWabaId: process.env.WHATSAPP_BUSINESS_ACCOUNT_ID || process.env.WHATSAPP_WABA_ID || '',
  whatsappAppId: process.env.WHATSAPP_APP_ID || '',
  whatsappAppSecret: process.env.WHATSAPP_APP_SECRET || '',
  whatsappVerifyToken: process.env.WHATSAPP_WEBHOOK_VERIFY_TOKEN || process.env.WHATSAPP_VERIFY_TOKEN || '',
  whatsappConfigId: process.env.WHATSAPP_CONFIG_ID || '',
  whatsappGraphVersion: process.env.WHATSAPP_API_VERSION || process.env.WHATSAPP_GRAPH_VERSION || 'v21.0',
};

export function isProduction() {
  return env.nodeEnv === 'production';
}

export function wantDemoSeed() {
  return env.seedDemo;
}

/** When true, checkout responses may include devCode and the UI shows “Tap to fill”. */
export function exposeDevOtp() {
  if (env.otpDevExpose) return true;
  if (isProduction()) return false;
  return env.otpProvider === 'mock';
}

export function razorpayEnabled() {
  return Boolean(env.razorpayKeyId && env.razorpayKeySecret);
}
