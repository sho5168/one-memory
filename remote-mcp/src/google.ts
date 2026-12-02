// Google OAuth (upstream login) and the stored refresh token / access token handling.
import { decryptString, encryptString } from './crypto';
import type { Env } from './env';

export const GOOGLE_SCOPES = 'openid email https://www.googleapis.com/auth/drive';
const AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth';
const TOKEN_URL = 'https://oauth2.googleapis.com/token';
const USERINFO_URL = 'https://openidconnect.googleapis.com/v1/userinfo';
const REFRESH_KEY = 'memory-mcp:google-refresh-token';

export function googleAuthorizeUrl(env: Env, redirectUri: string, state: string, codeChallenge: string): string {
  const url = new URL(AUTH_URL);
  url.searchParams.set('client_id', env.GOOGLE_CLIENT_ID);
  url.searchParams.set('redirect_uri', redirectUri);
  url.searchParams.set('response_type', 'code');
  url.searchParams.set('scope', GOOGLE_SCOPES);
  url.searchParams.set('state', state);
  url.searchParams.set('access_type', 'offline');
  url.searchParams.set('prompt', 'consent');
  url.searchParams.set('code_challenge', codeChallenge);
  url.searchParams.set('code_challenge_method', 'S256');
  return url.toString();
}

interface TokenResponse {
  access_token?: string;
  refresh_token?: string;
  expires_in?: number;
  error?: string;
  error_description?: string;
}

async function tokenRequest(params: Record<string, string>): Promise<TokenResponse> {
  const response = await fetch(TOKEN_URL, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams(params),
  });
  const data = (await response.json().catch(() => ({}))) as TokenResponse;
  if (!response.ok) {
    throw new GoogleAuthError(data.error ?? `http_${response.status}`, data.error_description ?? 'Google token request failed');
  }
  return data;
}

export class GoogleAuthError extends Error {
  constructor(
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function exchangeCode(env: Env, code: string, redirectUri: string, verifier: string): Promise<TokenResponse> {
  return tokenRequest({
    code,
    client_id: env.GOOGLE_CLIENT_ID,
    client_secret: env.GOOGLE_CLIENT_SECRET,
    redirect_uri: redirectUri,
    grant_type: 'authorization_code',
    code_verifier: verifier,
  });
}

export interface GoogleUser {
  sub: string;
  email: string;
  emailVerified: boolean;
}

export async function fetchUser(accessToken: string): Promise<GoogleUser> {
  const response = await fetch(USERINFO_URL, { headers: { authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new GoogleAuthError('userinfo_failed', `Google userinfo failed (${response.status})`);
  const data = (await response.json()) as { sub?: string; email?: string; email_verified?: boolean };
  if (!data.sub || !data.email) throw new GoogleAuthError('userinfo_incomplete', 'Google did not return sub/email');
  return { sub: data.sub, email: data.email, emailVerified: data.email_verified === true };
}

export function isAllowedEmail(env: Env, user: { email: string; emailVerified: boolean }): boolean {
  const allowed = (env.ALLOWED_EMAIL || '').trim().toLowerCase();
  return allowed !== '' && user.emailVerified && user.email.trim().toLowerCase() === allowed;
}

export async function storeRefreshToken(env: Env, refreshToken: string): Promise<void> {
  const packed = await encryptString(env.TOKEN_ENCRYPTION_KEY, refreshToken, REFRESH_KEY);
  await env.MEMORY_KV.put(REFRESH_KEY, packed);
}

export async function hasRefreshToken(env: Env): Promise<boolean> {
  return (await env.MEMORY_KV.get(REFRESH_KEY)) !== null;
}

let cached: { token: string; expiresAt: number } | null = null;

/** A valid Google access token for Drive (refreshed from the stored refresh token; cached per isolate). */
export async function getAccessToken(env: Env, force = false): Promise<string> {
  const now = Date.now();
  if (!force && cached && cached.expiresAt - 60_000 > now) return cached.token;
  const packed = await env.MEMORY_KV.get(REFRESH_KEY);
  if (!packed) throw new GoogleAuthError('not_signed_in', 'No Google refresh token is stored. Sign in again from the connector.');
  const refreshToken = await decryptString(env.TOKEN_ENCRYPTION_KEY, packed, REFRESH_KEY);
  const data = await tokenRequest({
    client_id: env.GOOGLE_CLIENT_ID,
    client_secret: env.GOOGLE_CLIENT_SECRET,
    refresh_token: refreshToken,
    grant_type: 'refresh_token',
  });
  if (!data.access_token) throw new GoogleAuthError('no_access_token', 'Google returned no access token');
  cached = { token: data.access_token, expiresAt: now + (data.expires_in ?? 3600) * 1000 };
  return cached.token;
}
