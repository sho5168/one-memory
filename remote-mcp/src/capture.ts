// Pure helpers for writing a new ledger file (same format as the drive-capture skill).
import { atomId, normalize } from './fold';

export interface Zoned {
  date: string; // YYYY-MM-DD
  clock: string; // HH:MM
  stamp: string; // YYYYMMDD-HHMMSS
  month: string; // YYYY-MM
}

export function zonedParts(now: Date, timeZone: string): Zoned {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).formatToParts(now);
  const get = (type: string): string => parts.find((p) => p.type === type)?.value ?? '00';
  const [y, mo, d, h, mi, s] = ['year', 'month', 'day', 'hour', 'minute', 'second'].map(get);
  return { date: `${y}-${mo}-${d}`, clock: `${h}:${mi}`, stamp: `${y}${mo}${d}-${h}${mi}${s}`, month: `${y}-${mo}` };
}

export function cleanSource(source: string | undefined): string {
  const s = (source ?? '').toLowerCase().replace(/[^a-z0-9-]/g, '').slice(0, 24);
  return s || 'mcp';
}

export class CaptureError extends Error {}

export interface CaptureInput {
  kind: 'decision' | 'log';
  text: string;
  area?: string;
  source?: string;
}

export interface Capture {
  month: string;
  fileName: string;
  content: string;
  line: string;
  id: string;
}

const MAX_LENGTH = 2000;

function oneLine(value: string, label: string): string {
  const v = (value ?? '').trim();
  if (!v || /[\r\n]/.test(v)) throw new CaptureError(`${label} must be a single non-empty line`);
  if (v.length > MAX_LENGTH) throw new CaptureError(`${label} is too long (max ${MAX_LENGTH} characters)`);
  return v;
}

/** The ledger file to create: one new file per write, content = ledger line(s) without ^ID. */
export function buildCapture(input: CaptureInput, now: Date, timeZone: string): Capture {
  const z = zonedParts(now, timeZone);
  let body = oneLine(input.text, 'text');
  if (input.kind === 'decision') {
    const area = oneLine(input.area || 'その他', 'area').replace(/^\[|\]$/g, '');
    if (/[\[\]]/.test(area)) throw new CaptureError('area must not contain brackets');
    body = `[${area}] ${body}`;
  } else if (!/^([01]?\d|2[0-3]):[0-5]\d/.test(body)) {
    const category = oneLine(input.area || 'その他', 'area');
    if (/[（）()\[\]]/.test(category)) throw new CaptureError('area must not contain brackets');
    body = `${z.clock}〜${z.clock}（${category}）${body}`;
  }
  body = normalize(body);
  const line = `- ${z.date} ${z.clock} ${input.kind} ${body}`;
  return {
    month: z.month,
    fileName: `${cleanSource(input.source)}-${z.stamp}.md`,
    content: line + '\n',
    line,
    id: atomId(z.date, input.kind, body),
  };
}
