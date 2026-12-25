/**
 * The address for a panel. It works only directly in the local network and without HTTPS, so the
 * address of the page itself fits only when the admin came the same way.
 */
export function panelAddress(
  path: string,
  { protocol, origin }: Pick<Location, 'protocol' | 'origin'> = window.location,
): string {
  return (protocol === 'http:' ? origin : 'http://IP-DES-SERVERS:3004') + path;
}
