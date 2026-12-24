/** A mouse or trackpad: focusing a field does not open a keyboard over the page. */
export const finePointer = () => Boolean(window.matchMedia?.("(pointer: fine)").matches);
