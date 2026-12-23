/**
 * Only paths inside this site, so a crafted link cannot send someone elsewhere after they sign in.
 * Browsers drop tabs and line breaks inside an address, so "/<tab>/evil.example" would otherwise get through.
 */
export function safeNext(value: string | null): string {
  return value && /^\/(?![/\\])[^\x00-\x1f\\]*$/.test(value) ? value : "/overview";
}
