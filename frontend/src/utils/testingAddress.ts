/**
 * The address that opens the version under test (docs/119): srubuddy.in/testing=1, also written ?testing=1 or with
 * extra slashes. Returns where that version is, or null for every other address. The rest of the address is kept, so
 * /testing=1#... still opens the staff console and ?mode=widget the widget.
 *
 * base: where this build is served (import.meta.env.BASE_URL). The version under test shows the same address, so it must
 * stay where it is: on 24 Dec 2026 the first version that contained this file sent itself to itself without end.
 */
export function testingAddress({ pathname, search, hash }: Pick<Location, "pathname" | "search" | "hash">, base: string): string | null {
  if (base.startsWith("/testing/")) return null;
  const params = new URLSearchParams(search);
  const inPath = /^\/+testing=1\/*$/.test(pathname);
  const inQuery = params.get("testing") === "1" && !pathname.startsWith("/testing/");
  if (!inPath && !inQuery) return null;
  params.delete("testing");
  const rest = params.toString();
  return `/testing/${rest ? `?${rest}` : ""}${hash}`;
}
