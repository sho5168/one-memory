// Default handler of the OAuth provider: /authorize (consent, then Google login) and /callback.
import { AuthorizationError, CimdFetchError, authorizationErrorRedirect, type ConsentDescription } from '@cloudflare/workers-oauth-provider';
import type { Env } from './env';
import { exchangeCode, fetchUser, googleAuthorizeUrl, GoogleAuthError, isAllowedEmail, storeRefreshToken } from './google';

const esc = (value: string): string => value.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function html(body: string, headers?: Headers, status = 200): Response {
  const h = new Headers(headers);
  h.set('content-type', 'text/html; charset=utf-8');
  return new Response(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body style="font-family:system-ui;max-width:32rem;margin:2rem auto;padding:0 1rem">${body}`, { status, headers: h });
}

function consentPage(details: ConsentDescription, handle: string): string {
  const warn = details.redirectIsLoopback ? '<p><strong>This sends access to an app on your own computer.</strong></p>' : '';
  return `<h1>Allow access to your memory folder?</h1>
<p><strong>${esc(details.clientName)}</strong> wants to read and write your memory folder.</p>
<p>${details.clientDomain ? `Published by <strong>${esc(details.clientDomain)}</strong>.` : 'This app registered itself; its name is not verified.'} Access will be sent to <strong>${esc(details.redirectHost)}</strong>.</p>${warn}
<form method="post"><input type="hidden" name="handle" value="${esc(handle)}">
<p><button name="decision" value="approve">Continue with Google</button> <button name="decision" value="deny">Deny</button></p></form>`;
}

async function challenge(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  let binary = '';
  for (const b of new Uint8Array(digest)) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function failure(error: unknown): Response {
  if (error instanceof AuthorizationError && error.redirectTo) return Response.redirect(error.redirectTo, 302);
  if (error instanceof AuthorizationError) return new Response(error.description || 'Authorization failed', { status: 400 });
  if (error instanceof CimdFetchError) return new Response('The client could not be verified.', { status: 400 });
  throw error;
}

async function authorize(request: Request, env: Env): Promise<Response> {
  const oauth = env.OAUTH_PROVIDER;
  try {
    if (request.method === 'GET') {
      const parsed = await oauth.parseAuthRequest(request);
      const details = await oauth.describeConsent(parsed);
      const consent = await oauth.beginConsent(parsed);
      return html(consentPage(details, consent.handle), consent.headers);
    }
    if (request.method === 'POST') {
      const form = await request.formData();
      const handle = String(form.get('handle') ?? '');
      if (form.get('decision') !== 'approve') {
        const denied = await oauth.denyConsent(request, handle);
        return new Response(null, { status: 302, headers: denied.headers });
      }
      const approved = await oauth.approveConsent(request, handle);
      const verifier = crypto.randomUUID() + crypto.randomUUID();
      const { state, headers } = await oauth.beginUpstream(approved.request, { data: { verifier }, headers: approved.headers });
      const redirectUri = new URL('/callback', request.url).toString();
      headers.set('Location', googleAuthorizeUrl(env, redirectUri, state, await challenge(verifier)));
      return new Response(null, { status: 302, headers });
    }
    return new Response('Method not allowed', { status: 405 });
  } catch (error) {
    return failure(error);
  }
}

async function callback(request: Request, env: Env): Promise<Response> {
  const oauth = env.OAUTH_PROVIDER;
  try {
    const { request: original, data, headers } = await oauth.finishUpstream<{ verifier: string }>(request);
    const params = new URL(request.url).searchParams;
    const code = params.get('code');
    if (params.get('error') || !code) {
      headers.set('Location', authorizationErrorRedirect(original, 'access_denied'));
      return new Response(null, { status: 302, headers });
    }
    const tokens = await exchangeCode(env, code, new URL('/callback', request.url).toString(), data.verifier);
    if (!tokens.access_token) throw new GoogleAuthError('no_access_token', 'Google returned no access token');
    const user = await fetchUser(tokens.access_token);
    if (!isAllowedEmail(env, user)) return new Response('Forbidden: this account is not allowed.', { status: 403, headers: { 'content-type': 'text/plain' } });
    if (tokens.refresh_token) await storeRefreshToken(env, tokens.refresh_token);
    const { redirectTo } = await oauth.completeAuthorization({
      request: original,
      userId: encodeURIComponent(user.sub),
      metadata: {},
      scope: original.scope,
      props: { email: user.email },
    });
    headers.set('Location', redirectTo);
    return new Response(null, { status: 302, headers });
  } catch (error) {
    if (error instanceof GoogleAuthError) return new Response(`Google sign-in failed: ${error.code}`, { status: 502 });
    return failure(error);
  }
}

export const authHandler = {
  async fetch(request: Request, env: Env): Promise<Response> {
    const path = new URL(request.url).pathname;
    if (path === '/authorize') return authorize(request, env);
    if (path === '/callback') return callback(request, env);
    if (path === '/') return html(HOME_PAGE);
    if (path === '/privacy') return html(PRIVACY_PAGE);
    return new Response('Not found', { status: 404 });
  },
};

// Public pages for the Google OAuth consent screen (home page and privacy policy links).
const HOME_PAGE = `<h1>memory-remote-mcp</h1>
<p>A personal remote MCP server for one person's memory folder (Markdown files in their own Google Drive). It is used only by its owner through Claude custom connectors.</p>
<p>Connect <code>/mcp</code> on this host as a custom connector. <a href="/privacy">Privacy policy</a></p>`;

const PRIVACY_PAGE = `<h1>Privacy policy</h1>
<p>This server is used only by its owner. Sign-in is limited to one Google account set by the owner; all other accounts are refused.</p>
<ul>
<li>Google Drive access is used only to read and add Markdown files in the owner's memory folder, and to merge them nightly.</li>
<li>The Google refresh token is stored encrypted in the owner's Cloudflare KV. No data is sold, shared, or sent to third parties.</li>
<li>Google user data is handled in line with the Google API Services User Data Policy, including the Limited Use requirements.</li>
<li>To revoke access, remove the app at myaccount.google.com/permissions.</li>
</ul>`;
