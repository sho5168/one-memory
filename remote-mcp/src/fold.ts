// Pure port of scripts/ledger.py + scripts/ledger_fold.py (the "ledger fold").
// Only functions on strings: no I/O. The Drive layer (foldRunner.ts) reads/writes files.
//
// Line formats (the Python files are the reference; golden fixtures in test/fixtures/fold
// are checked by both implementations):
//   ledger:   - YYYY-MM-DD HH:MM decision [area] text ^abc123
//             - YYYY-MM-DD HH:MM log HH:MM〜HH:MM（category）topic — summary ^def456
//   decisions - YYYY-MM-DD [area] text ^abc123
//   diary log - text ^def456
import { sha1Hex } from './sha1';

export type Kind = 'decision' | 'log';

export interface Atom {
  date: string;
  time: string;
  kind: Kind;
  text: string;
  id: string;
  replaces: string[];
  file?: string;
}

export interface LedgerFile {
  path: string;
  text: string;
}

const LEDGER_LINE = /^-\s+(\d{4}-\d{2}-\d{2})\s+([01]\d|2[0-3]):([0-5]\d)\s+(decision|log)\s+(\S.*?)\s*$/;
const REPLACES = /（置換:\s*\^([0-9a-f]{6})）/g;
const DATED = /^- (\d{4}-\d{2}-\d{2})/;
const LOG_HEADING = /^##\s*ログ\s*$/;
const MARKER = /^<!--\s*ここから/;

export const DECISIONS_TEMPLATE =
  '# 決定ログ（decisions）\n\n' +
  '決まったこと・覚えてほしいことを、新しいものが上になるように1行ずつ書く。\n' +
  '形式： `- YYYY-MM-DD [分野] 内容（出どころ）`\n' +
  '推測は「（推測）」と付ける。道具でいつでも取れる数字の現在値は書かない。\n' +
  '一定期間（例：31日）より古い行は、夜間の整理で月別ファイルへ移す。\n\n' +
  '<!-- ここから下に、新しい行を先頭へ足していく -->\n';

export const DIARY_TEMPLATE =
  '# YYYY-MM-DD\n\n' +
  '<!-- 要約：話題ごとに2〜3行。会話のターンの終わりに、そのターンの中で追記する -->\n\n' +
  '## ログ\n\n' +
  '<!-- エピソード記録：会話中の要所を追記だけする。過去の行は直さない。\n' +
  '     形式： - HH:MM〜HH:MM（分類）話題 — 頼まれたこと／やったこと・決めたこと\n' +
  '     始まり〜終わり：話題が始まった時刻〜今。分類：開発・文章・資料・調べもの・予定・タスク・学習・その他（設定で足した分類も可）\n' +
  '     夜間の整理（dreaming）がここから学びを記憶フォルダへ移す -->\n';

// ---------------------------------------------------------------- ids and parsing

export function normalize(text: string): string {
  return (text || '').replace(/\s+/g, ' ').trim();
}

/** Split a trailing " ^abcdef" off. Returns [whitespace-normalized text, id or null]. */
export function splitId(text: string): [string, string | null] {
  const norm = normalize(text);
  const found = /\s\^([0-9a-f]{6})$/.exec(norm);
  if (found) return [norm.slice(0, found.index).trimEnd(), found[1]];
  return [norm, null];
}

export function atomId(day: string, kind: string, text: string): string {
  const [body] = splitId(text);
  return sha1Hex([day, kind, body].join('\0')).slice(0, 6);
}

export function keyOf(day: string, text: string): string {
  return day + '\0' + splitId(text)[0];
}

export function replacedIds(text: string): string[] {
  return Array.from((text || '').matchAll(REPLACES), (m) => m[1]);
}

/** One ledger line with ^ID (same as ledger.format_line). */
export function formatLine(day: string, clock: string, kind: Kind, text: string): { line: string; id: string } {
  const body = normalize(text);
  const id = atomId(day, kind, body);
  return { line: `- ${day} ${clock} ${kind} ${body} ^${id}`, id };
}

export function parseLine(line: string): Atom | null {
  const found = LEDGER_LINE.exec(line.trim());
  if (!found) return null;
  const [, day, hour, minute, kind, rest] = found;
  const [text, claimed] = splitId(rest);
  if (!text) return null;
  return {
    date: day,
    time: `${hour}:${minute}`,
    kind: kind as Kind,
    text,
    id: claimed ?? atomId(day, kind, text),
    replaces: replacedIds(text),
  };
}

/** The line as it appears in decisions.md / the diary log section. */
export function viewLine(atom: Atom): string {
  if (atom.kind === 'decision') return `- ${atom.date} ${atom.text} ^${atom.id}`;
  return `- ${atom.text} ^${atom.id}`;
}

// ---------------------------------------------------------------- reading the ledger

/** Ledger files: *.md under the ledger folder, not README.md, not hidden. `path` is relative to the ledger folder. */
export function isLedgerFilePath(relativeToLedger: string): boolean {
  const parts = relativeToLedger.split('/');
  const name = parts[parts.length - 1];
  if (!name.toLowerCase().endsWith('.md') || name.toLowerCase() === 'readme.md') return false;
  return !parts.some((p) => p.startsWith('.'));
}

function cmp(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

/**
 * All atoms of the given ledger files (paths relative to the vault root; sorted by path as in Python).
 * Same id => the first written one. Ordered by date, time, id. since / kind narrow the result.
 */
export function readAtoms(files: LedgerFile[], opts: { since?: string; kind?: Kind } = {}): Atom[] {
  const atoms: Atom[] = [];
  for (const file of [...files].sort((a, b) => cmp(a.path, b.path))) {
    for (const line of file.text.split('\n')) {
      const atom = parseLine(line);
      if (atom === null) continue;
      atom.file = file.path;
      atoms.push(atom);
    }
  }
  atoms.sort((a, b) => cmp(a.date, b.date) || cmp(a.time, b.time) || cmp(a.id, b.id));
  const seen = new Set<string>();
  const result: Atom[] = [];
  for (const atom of atoms) {
    if (seen.has(atom.id)) continue;
    seen.add(atom.id);
    if ((opts.since && atom.date < opts.since) || (opts.kind && atom.kind !== opts.kind)) continue;
    result.push(atom);
  }
  return result;
}

export function superseded(atoms: Atom[]): Set<string> {
  const ids = new Set<string>();
  for (const atom of atoms) for (const id of atom.replaces) ids.add(id);
  return ids;
}

// ---------------------------------------------------------------- what is already in the views

interface Keys {
  ids: Set<string>;
  keys: Set<string>;
}

function logSectionRange(lines: string[]): [number, number] | null {
  let start: number | null = null;
  for (let n = 0; n < lines.length; n++) {
    if (start === null) {
      if (LOG_HEADING.test(lines[n].trim())) start = n;
    } else if (lines[n].startsWith('## ')) {
      return [start, n];
    }
  }
  return start === null ? null : [start, lines.length];
}

export function logLines(text: string): string[] {
  const lines = text.split('\n');
  const found = logSectionRange(lines);
  return found === null ? [] : lines.slice(found[0] + 1, found[1]);
}

function keysOf(lines: string[], dated: boolean): Keys {
  const ids = new Set<string>();
  const keys = new Set<string>();
  for (const line of lines) {
    let day = '';
    let body: string;
    if (dated) {
      const found = DATED.exec(line);
      if (!found) continue;
      day = found[1];
      body = line.slice(2).trim().slice(day.length);
    } else {
      const stripped = line.trim();
      if (!/^[-*]\s+/.test(stripped)) continue;
      body = stripped.replace(/^[-*]\s+/, '');
    }
    const [text, ident] = splitId(body);
    if (ident) ids.add(ident);
    keys.add(day + '\0' + text);
  }
  return { ids, keys };
}

/** decisionTexts: decisions.md and the monthly files (decisions/*.md). */
export function viewDecisionKeys(decisionTexts: string[]): Keys {
  return keysOf(decisionTexts.flatMap((t) => t.split('\n')), true);
}

export function viewLogKeys(diaryText: string | null): Keys {
  if (diaryText === null) return { ids: new Set(), keys: new Set() };
  return keysOf(logLines(diaryText), false);
}

export function inView(atom: Atom, decisionKeys: Keys, logKeysOf: (day: string) => Keys): boolean {
  if (atom.kind === 'decision') {
    return decisionKeys.ids.has(atom.id) || decisionKeys.keys.has(keyOf(atom.date, atom.text));
  }
  const { ids, keys } = logKeysOf(atom.date);
  return ids.has(atom.id) || keys.has('' + '\0' + splitId(atom.text)[0]);
}

/** Atoms in the ledger but not yet in decisions / diary (date, time order). Superseded ones are included. */
export function unfolded(atoms: Atom[], decisionTexts: string[], diaryOf: (day: string) => string | null): Atom[] {
  if (atoms.length === 0) return [];
  const decisionKeys = atoms.some((a) => a.kind === 'decision') ? viewDecisionKeys(decisionTexts) : { ids: new Set<string>(), keys: new Set<string>() };
  const cache = new Map<string, Keys>();
  const logKeysOf = (day: string): Keys => {
    let found = cache.get(day);
    if (!found) {
      found = viewLogKeys(diaryOf(day));
      cache.set(day, found);
    }
    return found;
  };
  return atoms.filter((a) => !inView(a, decisionKeys, logKeysOf));
}

// ---------------------------------------------------------------- inserting lines

export function insertDecision(lines: string[], newLine: string): [string[], number] {
  for (let n = 0; n < lines.length; n++) {
    if (DATED.test(lines[n])) return [[...lines.slice(0, n), newLine, ...lines.slice(n)], n];
  }
  for (let n = 0; n < lines.length; n++) {
    if (MARKER.test(lines[n].trim())) return [[...lines.slice(0, n + 1), newLine, ...lines.slice(n + 1)], n + 1];
  }
  for (let n = 0; n < lines.length; n++) {
    if (lines[n].startsWith('- ')) return [[...lines.slice(0, n), newLine, ...lines.slice(n)], n];
  }
  const body = [...lines];
  while (body.length && body[body.length - 1] === '') body.pop();
  body.push('', newLine, '');
  return [body, body.length - 2];
}

export function insertLog(lines: string[], newLine: string): [string[], number] {
  const found = logSectionRange(lines);
  if (found === null) {
    const body = [...lines];
    while (body.length && body[body.length - 1] === '') body.pop();
    body.push('', '## ログ', newLine, '');
    return [body, body.length - 2];
  }
  const [start, end] = found;
  let last = start;
  for (let n = start; n < end; n++) if (lines[n].trim()) last = n;
  return [[...lines.slice(0, last + 1), newLine, ...lines.slice(last + 1)], last + 1];
}

// ---------------------------------------------------------------- documents (BOM / newline)

export interface Doc {
  text: string;
  newline: '\n' | '\r\n';
  bom: boolean;
}

/** Like vault_tools.read_doc: strip a BOM, remember CRLF, normalize to LF. `raw` is the decoded string (BOM kept). */
export function readDoc(raw: string): Doc {
  const bom = raw.startsWith('﻿');
  const body = bom ? raw.slice(1) : raw;
  const newline = body.includes('\r\n') ? '\r\n' : '\n';
  return { text: body.replace(/\r\n/g, '\n'), newline, bom };
}

export function encodeDoc(text: string, newline: '\n' | '\r\n' = '\n', bom = false): string {
  return (bom ? '﻿' : '') + text.replace(/\n/g, newline);
}

// ---------------------------------------------------------------- building new file contents

export interface FoldResult {
  /** New text (LF). */
  text: string;
  /** Lines added (view lines). */
  added: string[];
  /** Original text (LF); '' when created. */
  original: string;
  created: boolean;
}

function finishText(lines: string[]): string {
  const text = lines.join('\n');
  return text.endsWith('\n') ? text : text + '\n';
}

/** `body` is null when decisions.md does not exist yet (it is created from the template). */
export function foldDecisions(body: string | null, atoms: Atom[]): FoldResult {
  const created = body === null;
  const original = created ? DECISIONS_TEMPLATE : (body as string);
  let current = original.split('\n');
  const added: string[] = [];
  for (const atom of atoms) {
    const line = viewLine(atom);
    [current] = insertDecision(current, line);
    added.push(line);
  }
  return { text: finishText(current), added, original, created };
}

export function diaryTemplate(day: string): string {
  return DIARY_TEMPLATE.replace(/^# YYYY-MM-DD/m, '# ' + day);
}

export function foldDiary(body: string | null, day: string, atoms: Atom[]): FoldResult {
  const created = body === null;
  const original = created ? diaryTemplate(day) : (body as string);
  let current = original.split('\n');
  const added: string[] = [];
  for (const atom of atoms) {
    const line = viewLine(atom);
    [current] = insertLog(current, line);
    added.push(line);
  }
  return { text: finishText(current), added, original, created };
}

function countLines(lines: string[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const line of lines) counts.set(line, (counts.get(line) ?? 0) + 1);
  return counts;
}

/** Same check as ledger_fold.verify: written text as intended, every original line kept, every added line present. */
export function verifyFold(original: string, newText: string, added: string[], readBack: string): boolean {
  if (readBack !== newText) return false;
  const back = countLines(readBack.split('\n'));
  for (const wanted of [countLines(original.split('\n')), countLines(added)]) {
    for (const [line, n] of wanted) if ((back.get(line) ?? 0) < n) return false;
  }
  return true;
}
