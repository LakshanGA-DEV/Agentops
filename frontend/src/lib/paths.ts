/** Only paths inside this site, so a crafted link cannot send someone elsewhere after they sign in. */
export function safeNext(value: string | null): string {
  return value && /^\/(?![/\\])/.test(value) ? value : "/overview";
}
