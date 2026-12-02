// In-memory Drive fake for tests (no network).
import { FOLDER_MIME, type DriveApi, type DriveFile } from '../src/drive';

interface Node {
  file: DriveFile;
  text?: string;
}

export class MemDrive implements DriveApi {
  nodes = new Map<string, Node>();
  private seq = 0;
  readonly rootId = 'root';
  failUpdateAfter: number | null = null; // fail the (n+1)-th update call
  updates = 0;
  modified = '2026-12-01T00:00:00Z';

  constructor(tree: Record<string, string> = {}) {
    this.nodes.set(this.rootId, { file: { id: this.rootId, name: '', mimeType: FOLDER_MIME } });
    for (const [path, text] of Object.entries(tree)) this.put(path, text);
  }

  private folder(parentId: string, name: string): string {
    for (const n of this.nodes.values()) if (n.file.name === name && n.file.parents?.[0] === parentId && n.file.mimeType === FOLDER_MIME) return n.file.id;
    const id = 'f' + ++this.seq;
    this.nodes.set(id, { file: { id, name, mimeType: FOLDER_MIME, parents: [parentId] } });
    return id;
  }

  put(path: string, text: string): void {
    const parts = path.split('/');
    const name = parts.pop() as string;
    let parent = this.rootId;
    for (const p of parts) parent = this.folder(parent, p);
    const id = 'n' + ++this.seq;
    this.nodes.set(id, { file: { id, name, mimeType: 'text/markdown', parents: [parent], modifiedTime: this.modified }, text });
  }

  /** All files as {path: text}. */
  tree(): Record<string, string> {
    const out: Record<string, string> = {};
    const pathOf = (id: string): string => {
      const n = this.nodes.get(id) as Node;
      const parent = n.file.parents?.[0];
      const prefix = parent && parent !== this.rootId ? pathOf(parent) + '/' : '';
      return prefix + n.file.name;
    };
    for (const [id, n] of this.nodes) if (n.text !== undefined) out[pathOf(id)] = n.text;
    return out;
  }

  async list(parentId: string): Promise<DriveFile[]> {
    return [...this.nodes.values()].filter((n) => n.file.parents?.[0] === parentId).map((n) => n.file);
  }
  async readText(file: DriveFile): Promise<string> {
    return this.nodes.get(file.id)?.text ?? '';
  }
  async updateText(id: string, text: string): Promise<void> {
    if (this.failUpdateAfter !== null && this.updates === this.failUpdateAfter) {
      this.updates++;
      throw new Error('simulated write failure');
    }
    this.updates++;
    (this.nodes.get(id) as Node).text = text;
  }
  async createText(parentId: string, name: string, text: string): Promise<DriveFile> {
    const id = 'n' + ++this.seq;
    const file: DriveFile = { id, name, mimeType: 'text/markdown', parents: [parentId], modifiedTime: this.modified };
    this.nodes.set(id, { file, text });
    return file;
  }
  async createFolder(parentId: string, name: string): Promise<DriveFile> {
    return (this.nodes.get(this.folder(parentId, name)) as Node).file;
  }
}
