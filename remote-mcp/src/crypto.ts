// AES-GCM encryption for the Google refresh token stored in KV.
// The key is derived (SHA-256) from the TOKEN_ENCRYPTION_KEY secret, so any long random string works.

function toBase64(bytes: Uint8Array): string {
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary);
}

function fromBase64(text: string): Uint8Array {
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

async function importKey(secret: string): Promise<CryptoKey> {
  if (!secret || secret.length < 32) {
    throw new Error('TOKEN_ENCRYPTION_KEY must be at least 32 characters (for example: openssl rand -base64 32)');
  }
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(secret));
  return crypto.subtle.importKey('raw', digest, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
}

/** Returns "v1.<iv>.<ciphertext>" (base64). `aad` binds the ciphertext to its purpose (e.g. the KV key). */
export async function encryptString(secret: string, plain: string, aad: string): Promise<string> {
  const key = await importKey(secret);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(aad) },
    key,
    new TextEncoder().encode(plain),
  );
  return `v1.${toBase64(iv)}.${toBase64(new Uint8Array(data))}`;
}

export async function decryptString(secret: string, packed: string, aad: string): Promise<string> {
  const [version, iv, data] = packed.split('.');
  if (version !== 'v1' || !iv || !data) throw new Error('unsupported encrypted value');
  const key = await importKey(secret);
  const plain = await crypto.subtle.decrypt(
    { name: 'AES-GCM', iv: fromBase64(iv), additionalData: new TextEncoder().encode(aad) },
    key,
    fromBase64(data),
  );
  return new TextDecoder().decode(plain);
}
