// The memory folder on Drive: path lookups (cached per request), settings, and reading the ledger.
import { type DriveApi, type DriveFile, isFolder } from './drive';
import { isLedgerFilePath, type LedgerFile } from './fold';
import { type Names, defaultNames, findBannedWords, parseBannedWords, parseNames, SETTINGS_FILE_NAMES } from './names';
import { safeSegments } from './paths';

export class Vault {
  private readonly cache = new Map<string, DriveFile[]>();

  constructor(
    readonly drive: DriveApi,
    readonly rootId: string,
  ) {}

  async children(folderId: string): Promise<DriveFile[]> {
    let found = this.cache.get(folderId);
    if (!found) {
      found = await this.drive.list(folderId);
      this.cache.set(folderId, found);
    }
    return found;
  }

  forget(folderId: string): void {
    this.cache.delete(folderId);
  }

  /** The file or folder at a path relative to the root (null when missing). */
  async find(path: string): Promise<DriveFile | null> {
    const parts = safeSegments(path);
    let folderId = this.rootId;
    let current: DriveFile | null = null;
    for (let i = 0; i < parts.length; i++) {
      const last = i === parts.length - 1;
      const matches = (await this.children(folderId)).filter((f) => f.name === parts[i] && (last || isFolder(f)));
      current = matches[0] ?? null;
      if (!current) return null;
      folderId = current.id;
    }
    return current;
  }

  /** The folder at a path, created when missing. */
  async ensureFolder(path: string): Promise<DriveFile> {
    const parts = safeSegments(path);
    let folderId = this.rootId;
    let current: DriveFile | null = null;
    for (const part of parts) {
      const found = (await this.children(folderId)).find((f) => f.name === part && isFolder(f));
      if (found) {
        current = found;
      } else {
        current = await this.drive.createFolder(folderId, part);
        this.forget(folderId);
      }
      folderId = current.id;
    }
    if (!current) throw new Error('empty folder path');
    return current;
  }

  /** Text of the file at a path, or null when missing. */
  async readPath(path: string): Promise<{ file: DriveFile; raw: string } | null> {
    const file = await this.find(path);
    if (!file || isFolder(file)) return null;
    return { file, raw: await this.drive.readText(file) };
  }

  async settingsText(): Promise<string> {
    for (const name of SETTINGS_FILE_NAMES) {
      const found = await this.readPath(name);
      if (found) return found.raw.replace(/^﻿/, '');
    }
    return '';
  }

  async loadSettings(): Promise<{ names: Names; banned: string[]; text: string }> {
    const text = await this.settingsText();
    return text ? { names: parseNames(text), banned: parseBannedWords(text), text } : { names: defaultNames(), banned: [], text };
  }

  bannedIn(text: string, banned: string[]): string[] {
    return findBannedWords(text, banned);
  }

  /**
   * The ledger files (paths relative to the root, e.g. ledger/2026-11/pc-a.md).
   * Only files modified at or after `sinceIso` when given; newest `maxFiles` at most. Undecodable files are skipped.
   */
  async readLedger(ledgerName: string, opts: { sinceIso?: string; maxFiles?: number } = {}): Promise<{ files: LedgerFile[]; truncated: boolean } | null> {
    const folder = await this.find(ledgerName);
    if (!folder || !isFolder(folder)) return null;
    const candidates: { file: DriveFile; path: string }[] = [];
    const walk = async (id: string, prefix: string, depth: number): Promise<void> => {
      for (const child of await this.children(id)) {
        const path = `${prefix}/${child.name}`;
        if (child.name.startsWith('.')) continue;
        if (isFolder(child)) {
          if (depth < 3) await walk(child.id, path, depth + 1);
        } else if (isLedgerFilePath(path.slice(ledgerName.length + 1))) {
          if (!opts.sinceIso || (child.modifiedTime ?? '9999') >= opts.sinceIso) candidates.push({ file: child, path });
        }
      }
    };
    await walk(folder.id, ledgerName, 0);
    candidates.sort((a, b) => (b.file.modifiedTime ?? '').localeCompare(a.file.modifiedTime ?? ''));
    const max = opts.maxFiles ?? 60;
    const chosen = candidates.slice(0, max);
    const files: LedgerFile[] = [];
    for (let i = 0; i < chosen.length; i += 6) {
      const batch = await Promise.all(
        chosen.slice(i, i + 6).map(async ({ file, path }) => {
          try {
            return { path, text: (await this.drive.readText(file)).replace(/^﻿/, '').replace(/\r\n/g, '\n') };
          } catch {
            return null;
          }
        }),
      );
      for (const item of batch) if (item) files.push(item);
    }
    return { files, truncated: candidates.length > max };
  }
}
