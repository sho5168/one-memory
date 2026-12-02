// The nightly ledger fold on Drive: read ledger + views, compute with the pure functions in fold.ts,
// write only the changed files, read back and verify, restore on failure.
// Never touches ledger files and never deletes anything.
import type { DriveApi, DriveFile } from './drive';
import {
  type Atom,
  encodeDoc,
  foldDecisions,
  foldDiary,
  type FoldResult,
  readAtoms,
  readDoc,
  superseded,
  unfolded,
  verifyFold,
} from './fold';
import { Vault } from './vault';

export interface FoldOptions {
  /** 'YYYY-MM-DD' in the memory time zone. */
  today: string;
  /** Only ledger files modified within this many days, and atoms dated within it, are considered. */
  windowDays: number;
  /** false: only report the plan. */
  apply: boolean;
}

export interface FoldReport {
  ok: boolean;
  skipped?: string;
  apply: boolean;
  decisions: string[];
  logs: string[];
  folded: number;
  written: string[];
  superseded: string[];
  note?: string;
  error?: string;
}

interface Job {
  path: string;
  file: DriveFile | null;
  raw: string; // original bytes as decoded ('' when created)
  doc: { newline: '\n' | '\r\n'; bom: boolean };
  result: FoldResult;
}

export function shiftDay(day: string, deltaDays: number): string {
  const [y, m, d] = day.split('-').map(Number);
  const date = new Date(Date.UTC(y, m - 1, d + deltaDays));
  return date.toISOString().slice(0, 10);
}

async function readJob(vault: Vault, path: string, build: (body: string | null) => FoldResult): Promise<Job> {
  const found = await vault.readPath(path);
  if (!found) return { path, file: null, raw: '', doc: { newline: '\n', bom: false }, result: build(null) };
  const doc = readDoc(found.raw);
  return { path, file: found.file, raw: found.raw, doc, result: build(doc.text) };
}

export async function runFold(drive: DriveApi, rootId: string, options: FoldOptions): Promise<FoldReport> {
  const report: FoldReport = { ok: true, apply: options.apply, decisions: [], logs: [], folded: 0, written: [], superseded: [] };
  const vault = new Vault(drive, rootId);
  const { names } = await vault.loadSettings();

  const since = shiftDay(options.today, -options.windowDays);
  const ledger = await vault.readLedger(names.ledger, { sinceIso: since + 'T00:00:00Z' });
  if (ledger === null) {
    report.skipped = 'no-ledger';
    report.note = `no ${names.ledger}/ folder: ledger mode is off, nothing done`;
    return report;
  }
  if (ledger.truncated) report.note = 'too many recently changed ledger files; only the newest were read (the rest are picked up on later runs)';

  const allAtoms = readAtoms(ledger.files);
  const gone = superseded(allAtoms);
  report.superseded = [...gone].sort();
  const atoms = allAtoms.filter((a) => a.date >= since);
  if (atoms.length === 0) return report;

  // Views: decisions.md and the monthly files (a folder named like the decisions file without extension).
  const decisionTexts: string[] = [];
  const mainDecisions = await vault.readPath(names.decisions);
  if (mainDecisions) decisionTexts.push(readDoc(mainDecisions.raw).text);
  const monthlyFolder = await vault.find(names.decisions.replace(/\.[^./]*$/, ''));
  if (monthlyFolder && monthlyFolder.mimeType === 'application/vnd.google-apps.folder') {
    for (const child of await vault.children(monthlyFolder.id)) {
      if (child.name.endsWith('.md') && child.mimeType !== 'application/vnd.google-apps.folder') {
        try {
          decisionTexts.push(readDoc(await drive.readText(child)).text);
        } catch {
          /* unreadable monthly file: ignore, like an OSError in Python */
        }
      }
    }
  }

  const diaries = new Map<string, string | null>();
  for (const day of new Set(atoms.filter((a) => a.kind === 'log').map((a) => a.date))) {
    const found = await vault.readPath(`${names.diary}/${day}.md`);
    diaries.set(day, found ? readDoc(found.raw).text : null);
  }

  const todo = unfolded(atoms, decisionTexts, (day) => diaries.get(day) ?? null);
  const decisions = todo.filter((a) => a.kind === 'decision');
  const logs = todo.filter((a) => a.kind === 'log');
  report.decisions = decisions.map((a) => `${a.id} ${a.date}`);
  report.logs = logs.map((a) => `${a.id} ${a.date}`);
  if (!options.apply || todo.length === 0) return report;

  const jobs: Job[] = [];
  if (decisions.length > 0) jobs.push(await readJob(vault, names.decisions, (body) => foldDecisions(body, decisions)));
  const byDay = new Map<string, Atom[]>();
  for (const atom of logs) byDay.set(atom.date, [...(byDay.get(atom.date) ?? []), atom]);
  for (const day of [...byDay.keys()].sort()) {
    jobs.push(await readJob(vault, `${names.diary}/${day}.md`, (body) => foldDiary(body, day, byDay.get(day) as Atom[])));
  }

  const done: Job[] = [];
  try {
    for (const job of jobs) {
      const text = encodeDoc(job.result.text, job.doc.newline, job.doc.bom);
      if (job.file) {
        await drive.updateText(job.file.id, text);
        done.push(job);
        const back = readDoc(await drive.readText(job.file)).text;
        if (!verifyFold(job.result.original, job.result.text, job.result.added, back)) throw new Error(`read-back check failed: ${job.path}`);
      } else {
        const parts = job.path.split('/');
        const name = parts.pop() as string;
        const folder = parts.length ? await vault.ensureFolder(parts.join('/')) : { id: rootId };
        const created = await drive.createText(folder.id, name, text);
        vault.forget(folder.id);
        const back = readDoc(await drive.readText(created)).text;
        if (!verifyFold(job.result.original, job.result.text, job.result.added, back)) throw new Error(`read-back check failed: ${job.path}`);
      }
      report.folded += job.result.added.length;
      report.written.push(job.path);
    }
  } catch (error) {
    // Restore the existing files already rewritten (new files are left in place, like the Python version).
    for (const job of [...done].reverse()) {
      try {
        if (job.file) await drive.updateText(job.file.id, job.raw);
      } catch {
        /* best effort */
      }
    }
    report.ok = false;
    report.folded = 0;
    report.written = [];
    report.error = `fold failed; existing files were restored: ${error instanceof Error ? error.message : String(error)}`;
  }
  return report;
}
