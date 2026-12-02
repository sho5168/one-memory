// Cron Trigger: the nightly ledger fold. Index rebuild (.agent/build) is out of scope here.
import { DriveClient } from './drive';
import type { Env } from './env';
import { zonedParts } from './capture';
import { type FoldReport, runFold } from './foldRunner';
import { tzOf } from './memory';

const LOCK = 'memory-mcp:fold-lock';

export async function scheduledFold(env: Env, now = new Date()): Promise<FoldReport | null> {
  if (await env.MEMORY_KV.get(LOCK)) {
    console.log(JSON.stringify({ fold: 'skipped', reason: 'locked' }));
    return null;
  }
  await env.MEMORY_KV.put(LOCK, now.toISOString(), { expirationTtl: 600 });
  try {
    const windowDays = Math.min(Math.max(parseInt(env.FOLD_WINDOW_DAYS ?? '7', 10) || 7, 1), 60);
    const report = await runFold(new DriveClient(env), env.MEMORY_FOLDER_ID, { today: zonedParts(now, tzOf(env)).date, windowDays, apply: true });
    const summary = report.skipped ? `skipped (${report.skipped})` : report.ok ? `ok, folded ${report.folded} line(s)` : `FAILED: ${report.error}`;
    await env.MEMORY_KV.put('memory-mcp:last-fold', `${now.toISOString()} ${summary}`, { expirationTtl: 60 * 60 * 24 * 30 });
    console.log(JSON.stringify({ fold: summary, written: report.written }));
    return report;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    await env.MEMORY_KV.put('memory-mcp:last-fold', `${now.toISOString()} FAILED: ${message}`, { expirationTtl: 60 * 60 * 24 * 30 });
    console.log(JSON.stringify({ fold: 'error', message }));
    return null;
  } finally {
    await env.MEMORY_KV.delete(LOCK);
  }
}
