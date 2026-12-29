/**
 * The staff console has its own address, crm.srubuddy.in (docs/118). It is the same site as srubuddy.in: the address
 * decides what opens. Who may read anything there is decided by the server, with the staff sign-in
 * (docs/119-crm-staff-access.md).
 */
export const CRM_HOST = "crm.srubuddy.in";
/** Where "Open student chat" leads from there: that address shows only the console. */
export const CHAT_HOME = "https://srubuddy.in/";
export const STUDENT_HOSTS = ["srubuddy.in", "www.srubuddy.in"];

export function isCrmHost(host: string = window.location.hostname): boolean {
  return host.toLowerCase() === CRM_HOST;
}

/**
 * The new address of a console link of the student site (srubuddy.in/#...), or null. The chosen tab or chat is kept.
 * srubuddy.onrender.com keeps the old way in: a second door if the domain itself has a problem.
 * A link from a staff email (#...?ticket=) is finished where it was opened: its code is used once and never passed on.
 * base: where this build is served. The version under test (docs/119-testing-version.md) stays where it is.
 */
export function movedConsole(
  { hostname, search, hash }: Pick<Location, "hostname" | "search" | "hash">,
  base: string,
): string | null {
  if (base !== "/" || !STUDENT_HOSTS.includes(hostname) || hash.includes("?ticket=")) return null;
  const params = new URLSearchParams(search);
  params.delete("admin");
  params.delete("admin_key");
  const rest = params.toString();
  return `https://${CRM_HOST}/${rest ? `?${rest}` : ""}`;
}

/**
 * Goes there once that address answers. Until its DNS record and certificate exist, the console stays where it is. A
 * late answer changes nothing: by then someone may be typing.
 */
export function followConsole(target: string | null, stillOpen: () => boolean): void {
  if (!target) return;
  const probe = new Image();
  const asked = Date.now();
  probe.onload = () => {
    if (stillOpen() && Date.now() - asked < 4000) window.location.replace(target);
  };
  probe.src = `https://${CRM_HOST}/favicon.svg?${Date.now()}`;
}
