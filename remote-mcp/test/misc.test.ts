import { describe, expect, it } from 'vitest';
import { buildCapture, cleanSource, zonedParts } from '../src/capture';
import { decryptString, encryptString } from '../src/crypto';
import { findBannedWords, parseBannedWords, parseNames } from '../src/names';
import { PathError, safeSegments } from '../src/paths';
import { matchingLines } from '../src/memory';

describe('safeSegments', () => {
  it('accepts relative paths', () => {
    expect(safeSegments('diary/2026-01-01.md')).toEqual(['diary', '2026-01-01.md']);
    expect(safeSegments('ledger/')).toEqual(['ledger']);
  });
  it.each(['', '/etc/passwd', '../x', 'a/../b', 'a//b', './a', 'a\\b', 'C:/x', 'a\u0000b'])('rejects %j', (p) => {
    expect(() => safeSegments(p)).toThrow(PathError);
  });
});

describe('capture', () => {
  const now = new Date('2026-12-01T15:30:45Z'); // 2026-12-02 00:30:45 in Tokyo
  it('formats time zone parts', () => {
    expect(zonedParts(now, 'Asia/Tokyo')).toEqual({ date: '2026-12-02', clock: '00:30', stamp: '20261202-003045', month: '2026-12' });
    expect(zonedParts(now, 'UTC').date).toBe('2026-12-01');
  });
  it('builds a decision file', () => {
    const c = buildCapture({ kind: 'decision', text: '週次は火曜', area: '仕事', source: 'MCP' }, now, 'Asia/Tokyo');
    expect(c.fileName).toBe('mcp-20261202-003045.md');
    expect(c.month).toBe('2026-12');
    expect(c.content).toBe('- 2026-12-02 00:30 decision [仕事] 週次は火曜\n');
  });
  it('builds a log line, adding a time prefix when missing', () => {
    expect(buildCapture({ kind: 'log', text: '話題 — 要約', area: '開発' }, now, 'Asia/Tokyo').line).toBe('- 2026-12-02 00:30 log 00:30〜00:30（開発）話題 — 要約');
    expect(buildCapture({ kind: 'log', text: '09:00〜09:10（開発）x — y' }, now, 'Asia/Tokyo').line).toBe('- 2026-12-02 00:30 log 09:00〜09:10（開発）x — y');
  });
  it('rejects multi-line text and cleans source', () => {
    expect(() => buildCapture({ kind: 'log', text: 'a\nb' }, now, 'UTC')).toThrow();
    expect(cleanSource('../Evil Name!')).toBe('evilname');
    expect(cleanSource(undefined)).toBe('mcp');
  });
});

describe('crypto', () => {
  const key = 'k'.repeat(40);
  it('round trips and binds to aad', async () => {
    const packed = await encryptString(key, 'refresh-token', 'a');
    expect(packed).not.toContain('refresh-token');
    expect(await decryptString(key, packed, 'a')).toBe('refresh-token');
    await expect(decryptString(key, packed, 'b')).rejects.toThrow();
    await expect(decryptString('z'.repeat(40), packed, 'a')).rejects.toThrow();
  });
  it('rejects a short key', async () => {
    await expect(encryptString('short', 'x', 'a')).rejects.toThrow();
  });
});

describe('names and banned words', () => {
  it('reads real names from the settings table', () => {
    const text = '## 起点ファイルの実名\n\n| 役割 | 実名 |\n|---|---|\n| 決定ログ | `log.md`（注） |\n| 台帳フォルダ | `ledger2/` |\n';
    expect(parseNames(text)).toMatchObject({ decisions: 'log.md', ledger: 'ledger2', diary: 'diary' });
  });
  it('finds banned words', () => {
    const words = parseBannedWords('## 機密の扱い（x）\n\n- 禁止語：Acme, 社外秘\n');
    expect(words).toEqual(['Acme', '社外秘']);
    expect(findBannedWords('acme corp', words)).toEqual(['Acme']);
    expect(findBannedWords('acmecorp', words)).toEqual([]);
    expect(findBannedWords('これは社外秘です', words)).toEqual(['社外秘']);
  });
});

describe('search helper', () => {
  it('returns matching lines with numbers', () => {
    expect(matchingLines('a\nHello world\nb', 'hello')).toEqual(['2: Hello world']);
  });
});
