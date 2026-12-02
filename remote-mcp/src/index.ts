import { OAuthProvider } from '@cloudflare/workers-oauth-provider';
import { authHandler } from './authHandler';
import { scheduledFold } from './cron';
import type { Env } from './env';
import { mcpHandler } from './mcp';

// The provider needs the canonical resource URL (https://<this worker>/mcp). It is taken from the
// first request's origin so that no URL is written in the repository.
const providers = new Map<string, OAuthProvider<Env>>();

function providerFor(origin: string): OAuthProvider<Env> {
  let provider = providers.get(origin);
  if (!provider) {
    provider = new OAuthProvider<Env>({
      apiRoute: '/mcp',
      apiHandler: mcpHandler,
      defaultHandler: authHandler,
      authorizeEndpoint: '/authorize',
      tokenEndpoint: '/token',
      clientRegistrationEndpoint: '/register',
      scopesSupported: ['memory'],
      resourceMetadata: { resource: `${origin}/mcp`, authorization_servers: [origin], resource_name: 'Memory folder' },
    });
    providers.set(origin, provider);
  }
  return provider;
}

export default {
  fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    return providerFor(new URL(request.url).origin).fetch(request, env, ctx);
  },
  async scheduled(controller: ScheduledController, env: Env, ctx: ExecutionContext): Promise<void> {
    ctx.waitUntil(scheduledFold(env, new Date(controller.scheduledTime)));
  },
} satisfies ExportedHandler<Env>;
