import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';
import { atomId, DECISIONS_TEMPLATE, DIARY_TEMPLATE, formatLine, parseLine, splitId, verifyFold } from '../src/fold';
import { runFold, shiftDay } from '../src/foldRunner';
import { MemDrive } from './memfs';

const FIXTURES = join(__dirname, 'fixtures', 'fold');
const REPO = join(__dirname, '..', '..');
const lf = (s: string): string => s.replace(/\r\n/g, '\n');

function readTree(dir: string): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (d: string): void => {
    for (const name of readdirSync(d)) {
      const p = join(d, name);
      if (statSync(p).isDirectory()) walk(p);
      else out[relative(dir, p).split('\\').join('/')] = lf(readFileSync(p, 'utf8'));
    }
  };
  walk(dir);
  return out;
}

describe('ids match the Python implementation', () => {
  it('atomId', () => {
    expect(atomId('2026-11-27', 'decision', '[仕事] 方針A')).toBe('fb4062');
    expect(atomId('2026-11-28', 'decision', '[仕事] 方針B に変更（置換: ^fb4062）')).toBe('db230c');
  });
  it('ignores a trailing ^ID and whitespace differences', () => {
    expect(atomId('2026-11-27', 'decision', '[仕事]   方針A ^123456')).toBe('fb4062');
    expect(splitId('x  y ^abcdef')).toEqual(['x y', 'abcdef']);
  });
  it('parses and formats ledger lines', () => {
    const { line, id } = formatLine('2026-11-28', '09:00', 'decision', '[仕事] a');
    expect(line).toBe(`- 2026-11-28 09:00 decision [仕事] a ^${id}`);
    expect(parseLine(line)).toMatchObject({ date: '2026-11-28', time: '09:00', kind: 'decision', text: '[仕事] a', id });
    expect(parseLine('- not a ledger line')).toBeNull();
  });
});

describe('templates equal the repository templates', () => {
  it('decisions.md and diary.md', () => {
    expect(DECISIONS_TEMPLATE).toBe(lf(readFileSync(join(REPO, 'templates', 'decisions.md'), 'utf8')));
    expect(DIARY_TEMPLATE).toBe(lf(readFileSync(join(REPO, 'templates', 'diary.md'), 'utf8')));
  });
});

describe('golden fixtures (shared with tests/test_fold_fixtures.py)', () => {
  for (const name of readdirSync(FIXTURES)) {
    it(name, async () => {
      const drive = new MemDrive(readTree(join(FIXTURES, name, 'before')));
      const report = await runFold(drive, drive.rootId, { today: '2026-12-01', windowDays: 10000, apply: true });
      expect(report.ok).toBe(true);
      expect(drive.tree()).toEqual(readTree(join(FIXTURES, name, 'after')));
    });
  }
});

describe('runner behaviour', () => {
  const ledger = '# 台帳\n\n- 2026-11-28 09:00 decision [仕事] a\n- 2026-11-28 09:10 log 09:00〜09:10（開発）x — y\n';
  const run = (drive: MemDrive) => runFold(drive, drive.rootId, { today: '2026-12-01', windowDays: 30, apply: true });

  it('does nothing without a ledger folder', async () => {
    const drive = new MemDrive({ 'decisions.md': '# d\n' });
    const report = await run(drive);
    expect(report.skipped).toBe('no-ledger');
    expect(drive.tree()).toEqual({ 'decisions.md': '# d\n' });
  });

  it('is idempotent', async () => {
    const drive = new MemDrive({ 'ledger/2026-11/pc.md': ledger });
    expect((await run(drive)).folded).toBe(2);
    const after = drive.tree();
    expect((await run(drive)).folded).toBe(0);
    expect(drive.tree()).toEqual(after);
  });

  it('keeps CRLF and BOM of existing files', async () => {
    const drive = new MemDrive({ 'ledger/2026-11/pc.md': ledger, 'decisions.md': '\ufeff# d\r\n\r\n<!-- ここから下 -->\r\n' });
    await run(drive);
    const text = drive.tree()['decisions.md'];
    expect(text.startsWith('\ufeff')).toBe(true);
    expect(text).toContain('\r\n- 2026-11-28 [仕事] a ^');
    expect(text.replace(/\r\n/g, '').includes('\n')).toBe(false);
  });

  it('restores existing files when a later write fails and never touches the ledger', async () => {
    const files = { 'ledger/2026-11/pc.md': ledger, 'decisions.md': '# d\n\n<!-- ここから下 -->\n', 'diary/2026-11-28.md': '# 2026-11-28\n\n## ログ\n' };
    const drive = new MemDrive(files);
    drive.failUpdateAfter = 1;
    const report = await run(drive);
    expect(report.ok).toBe(false);
    expect(drive.tree()).toEqual(files);
  });

  it('ignores ledger files older than the window', async () => {
    const drive = new MemDrive({ 'ledger/2026-11/pc.md': ledger });
    drive.modified = '2026-01-01T00:00:00Z';
    for (const n of drive.nodes.values()) if (n.file.name === 'pc.md') n.file.modifiedTime = '2026-01-01T00:00:00Z';
    expect((await run(drive)).folded).toBe(0);
  });

  it('verifyFold detects a lost line', () => {
    expect(verifyFold('a\nb\n', 'a\nb\nc\n', ['c'], 'a\nb\nc\n')).toBe(true);
    expect(verifyFold('a\nb\n', 'a\nb\nc\n', ['c'], 'a\nc\n')).toBe(false);
  });

  it('shiftDay', () => {
    expect(shiftDay('2026-03-01', -1)).toBe('2026-02-28');
  });
});
