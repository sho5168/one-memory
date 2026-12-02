import type { OAuthHelpers } from '@cloudflare/workers-oauth-provider';

export interface Env {
  /** KV used by @cloudflare/workers-oauth-provider (clients, grants, tokens). */
  OAUTH_KV: KVNamespace;
  /** KV for this app: encrypted Google refresh token, fold lock, last fold report. May be the same namespace as OAUTH_KV. */
  MEMORY_KV: KVNamespace;
  /** Injected by the OAuth provider into requests that reach the default handler. */
  OAUTH_PROVIDER: OAuthHelpers;

  GOOGLE_CLIENT_ID: string;
  GOOGLE_CLIENT_SECRET: string;
  /** The only Google account allowed to sign in. */
  ALLOWED_EMAIL: string;
  /** 32+ characters; encrypts the Google refresh token in KV. */
  TOKEN_ENCRYPTION_KEY: string;
  /** Drive folder id of the memory folder root (the folder that holds settings.md / decisions.md). */
  MEMORY_FOLDER_ID: string;
  /** IANA time zone used for "today" and file names. Default Asia/Tokyo. */
  MEMORY_TZ?: string;
  /** How many days back the nightly fold looks (default 7). */
  FOLD_WINDOW_DAYS?: string;
}
