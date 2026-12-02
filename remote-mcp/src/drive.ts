// Thin Google Drive v3 client (REST via fetch) and the small interface the rest of the code depends on.
import type { Env } from './env';
import { getAccessToken } from './google';

export const FOLDER_MIME = 'application/vnd.google-apps.folder';
const API = 'https://www.googleapis.com/drive/v3';
const UPLOAD = 'https://www.googleapis.com/upload/drive/v3';
const FIELDS = 'id,name,mimeType,modifiedTime,parents';

export interface DriveFile {
  id: string;
  name: string;
  mimeType: string;
  modifiedTime?: string;
  parents?: string[];
}

/** What the fold / tools need from Drive. Implemented by DriveClient and by an in-memory fake in the tests. */
export interface DriveApi {
  /** Children of a folder (not trashed). */
  list(parentId: string): Promise<DriveFile[]>;
  /** File body as a string (UTF-8, BOM kept). Throws if it is not valid UTF-8. */
  readText(file: DriveFile): Promise<string>;
  updateText(id: string, text: string): Promise<void>;
  createText(parentId: string, name: string, text: string): Promise<DriveFile>;
  createFolder(parentId: string, name: string): Promise<DriveFile>;
}

export function isFolder(file: DriveFile): boolean {
  return file.mimeType === FOLDER_MIME;
}

/** Escape a value for a Drive `q` string literal. */
export function qLiteral(value: string): string {
  return "'" + value.replace(/\\/g, '\\\\').replace(/'/g, "\\'") + "'";
}

export function decodeStrict(bytes: ArrayBuffer): string {
  return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
}

export class DriveError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export class DriveClient implements DriveApi {
  constructor(private readonly env: Env) {}

  private async request(url: string, init: RequestInit = {}, attempt = 0): Promise<Response> {
    let token = await getAccessToken(this.env, false);
    const send = (t: string) => fetch(url, { ...init, headers: { ...(init.headers as Record<string, string>), authorization: `Bearer ${t}` } });
    let response = await send(token);
    if (response.status === 401) {
      token = await getAccessToken(this.env, true);
      response = await send(token);
    }
    if ((response.status === 429 || response.status >= 500) && attempt < 1) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      return this.request(url, init, attempt + 1);
    }
    if (!response.ok) {
      const detail = (await response.text().catch(() => '')).slice(0, 300);
      throw new DriveError(response.status, `Drive API ${response.status}: ${detail}`);
    }
    return response;
  }

  /** Files matching a Drive query (all pages, capped). */
  async query(q: string, fields = FIELDS, cap = 2000): Promise<DriveFile[]> {
    const found: DriveFile[] = [];
    let pageToken = '';
    do {
      const url = new URL(API + '/files');
      url.searchParams.set('q', q);
      url.searchParams.set('fields', `nextPageToken,files(${fields})`);
      url.searchParams.set('pageSize', '1000');
      url.searchParams.set('supportsAllDrives', 'true');
      url.searchParams.set('includeItemsFromAllDrives', 'true');
      if (pageToken) url.searchParams.set('pageToken', pageToken);
      const data = (await (await this.request(url.toString())).json()) as { files?: DriveFile[]; nextPageToken?: string };
      found.push(...(data.files ?? []));
      pageToken = data.nextPageToken ?? '';
    } while (pageToken && found.length < cap);
    return found;
  }

  list(parentId: string): Promise<DriveFile[]> {
    return this.query(`${qLiteral(parentId)} in parents and trashed = false`);
  }

  async readText(file: DriveFile): Promise<string> {
    const google = file.mimeType.startsWith('application/vnd.google-apps.');
    if (google && file.mimeType !== 'application/vnd.google-apps.document') {
      throw new DriveError(400, `Not a text file: ${file.name}`);
    }
    const url = google
      ? `${API}/files/${encodeURIComponent(file.id)}/export?mimeType=text%2Fplain`
      : `${API}/files/${encodeURIComponent(file.id)}?alt=media&supportsAllDrives=true`;
    const bytes = await (await this.request(url)).arrayBuffer();
    try {
      return decodeStrict(bytes);
    } catch {
      throw new DriveError(415, `Not valid UTF-8: ${file.name}`);
    }
  }

  async updateText(id: string, text: string): Promise<void> {
    const url = `${UPLOAD}/files/${encodeURIComponent(id)}?uploadType=media&supportsAllDrives=true`;
    await this.request(url, { method: 'PATCH', headers: { 'content-type': 'text/markdown; charset=utf-8' }, body: new TextEncoder().encode(text) });
  }

  async createText(parentId: string, name: string, text: string): Promise<DriveFile> {
    const boundary = 'memorymcp' + crypto.randomUUID().replace(/-/g, '');
    const metadata = JSON.stringify({ name, parents: [parentId], mimeType: 'text/markdown' });
    const body = `--${boundary}\r\ncontent-type: application/json; charset=utf-8\r\n\r\n${metadata}\r\n` + `--${boundary}\r\ncontent-type: text/markdown; charset=utf-8\r\n\r\n${text}\r\n--${boundary}--`;
    const url = `${UPLOAD}/files?uploadType=multipart&supportsAllDrives=true&fields=${encodeURIComponent(FIELDS)}`;
    const response = await this.request(url, { method: 'POST', headers: { 'content-type': `multipart/related; boundary=${boundary}` }, body: new TextEncoder().encode(body) });
    return (await response.json()) as DriveFile;
  }

  async createFolder(parentId: string, name: string): Promise<DriveFile> {
    const url = `${API}/files?supportsAllDrives=true&fields=${encodeURIComponent(FIELDS)}`;
    const response = await this.request(url, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name, parents: [parentId], mimeType: FOLDER_MIME }),
    });
    return (await response.json()) as DriveFile;
  }
}
