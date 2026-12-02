// Port of scripts/vault_names.py (the parts the Worker needs) and the banned-word
// part of scripts/vault_settings.py. Pure functions on strings.

export interface Names {
  index: string;
  decisions: string;
  review: string;
  goal: string;
  diary: string;
  archive: string;
  ledger: string;
}

// Japanese role label -> [key, default name]. Folder defaults have no trailing slash.
const ROLES: Record<string, [keyof Names, string]> = {
  目次: ['index', 'index.md'],
  決定ログ: ['decisions', 'decisions.md'],
  確認メモ: ['review', 'review-notes.md'],
  目標: ['goal', 'GOAL.md'],
  日記フォルダ: ['diary', 'diary'],
  アーカイブフォルダ: ['archive', 'archive'],
  台帳フォルダ: ['ledger', 'ledger'],
};
const FOLDER_KEYS: ReadonlySet<string> = new Set(['diary', 'archive', 'ledger']);
const NAMES_HEADING = '起点ファイルの実名';
const BANNED_HEADING = '機密の扱い';

export const SETTINGS_FILE_NAMES = ['settings.md', '設定.md'];

const FILE_TOKEN = /[^\s（）()「」『』、，,；;|`*]+\.md/;
const DIR_TOKEN = /[^\s（）()「」『』、，,；;|`*]+\//;

export function defaultNames(): Names {
  const result = {} as Names;
  for (const [key, fallback] of Object.values(ROLES)) result[key] = fallback;
  return result;
}

function cellsOf(line: string): string[] | null {
  const stripped = line.trim();
  if (!stripped.startsWith('|')) return null;
  return stripped
    .replace(/^\|+|\|+$/g, '')
    .split('|')
    .map((c) => c.trim());
}

/** Table rows per `## heading` (separator rows and header row excluded: Python keeps header row, see below). */
function tables(text: string): Map<string, string[][]> {
  const sections = new Map<string, string[][]>();
  let rows: string[][] | null = null;
  for (const line of text.split(/\r?\n/)) {
    if (line.startsWith('## ')) {
      rows = [];
      sections.set(line.slice(3).trim(), rows);
      continue;
    }
    const cells = cellsOf(line);
    if (rows === null || cells === null) continue;
    const isRule = cells.filter((c) => c).every((c) => /^:?-{2,}:?$/.test(c)) && cells.some((c) => c);
    if (isRule) continue;
    rows.push(cells);
  }
  return sections;
}

function section(sections: Map<string, string[][]>, prefix: string): string[][] | null {
  for (const [heading, rows] of sections) if (heading.startsWith(prefix)) return rows;
  return null;
}

function isUnset(cell: string): boolean {
  return !cell || cell.includes('（例') || cell.includes('(例');
}

function firstPath(cell: string, folder: boolean): string | null {
  if (isUnset(cell)) return null;
  const clean = cell.replace(/`/g, '');
  if (folder) {
    const found = DIR_TOKEN.exec(clean);
    if (!found) return null;
    return found[0].replace(/^\/+|\/+$/g, '') || null;
  }
  const found = FILE_TOKEN.exec(clean);
  return found ? found[0] : null;
}

export function parseNames(text: string): Names {
  const result = defaultNames();
  const rows = section(tables(text || ''), NAMES_HEADING) ?? [];
  for (const cells of rows) {
    if (cells.length < 2 || !(cells[0] in ROLES)) continue;
    const [key] = ROLES[cells[0]];
    const value = firstPath(cells[1], FOLDER_KEYS.has(key));
    if (value) result[key] = value;
  }
  return result;
}

/** Banned words from the "機密の扱い" section ("- 禁止語：a, b"). */
export function parseBannedWords(text: string): string[] {
  let inside = false;
  let banned: string[] = [];
  for (const line of (text || '').split(/\r?\n/)) {
    if (line.startsWith('## ')) {
      inside = line.slice(3).trim().startsWith(BANNED_HEADING);
      continue;
    }
    if (!inside) continue;
    const match = /^\s*[-*]\s+([^:：]+)[:：]\s*(.*)$/.exec(line);
    if (!match || match[2].includes('（例') || match[2].includes('(例')) continue;
    if (match[1].trim() === '禁止語' && match[2].trim()) {
      banned = match[2]
        .split(/[,、，;；\n]/)
        .map((w) => w.trim())
        .filter(Boolean);
    }
  }
  return banned;
}

/** Banned words found in text (alnum-only words match on word boundaries, case-insensitive). */
export function findBannedWords(text: string, words: string[]): string[] {
  const low = (text || '').toLowerCase();
  return words.filter((word) => {
    const w = word.toLowerCase();
    if (!w) return false;
    if (/^[a-z0-9 .\-_]+$/.test(w)) {
      const escaped = w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      return new RegExp('(?<![a-z0-9])' + escaped + '(?![a-z0-9])').test(low);
    }
    return low.includes(w);
  });
}
