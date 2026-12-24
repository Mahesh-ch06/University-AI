/** The digits of an authenticator code, as typed or as copied from an app ("123 456"). */
export const sixDigits = (text: string) => text.replace(/\D/g, "").slice(0, 6);

/** The authenticator app is probably on this same device: a phone or a small tablet. */
export const onPhone = () => matchMedia("(pointer: coarse) and (max-width: 999px)").matches;
