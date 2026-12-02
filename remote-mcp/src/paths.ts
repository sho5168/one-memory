// Path handling for tool input: paths are relative to the memory folder root.

export class PathError extends Error {}

/** Validate a user-supplied relative path and return its segments. Rejects absolute paths, "..", ".", empty segments, backslashes, control characters. */
export function safeSegments(path: string): string[] {
  if (typeof path !== 'string' || path.trim() === '') throw new PathError('path is empty');
  if (path.startsWith('/') || /^[A-Za-z]:/.test(path) || path.includes('\\')) throw new PathError('path must be relative to the memory folder');
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(path)) throw new PathError('path contains control characters');
  const parts = path.split('/');
  if (parts[parts.length - 1] === '') parts.pop(); // allow a trailing slash
  if (parts.length === 0) throw new PathError('path is empty');
  for (const part of parts) {
    if (part === '' || part === '.' || part === '..') throw new PathError('path must not contain empty, "." or ".." segments');
  }
  return parts;
}
