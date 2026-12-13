/**
 * Application Versioning
 * SR University AI Companion (SRU Buddy)
 */
export const APP_VERSION = "4.21.0-beta.1";
/** True while the release is a beta (the version carries a "-beta" tag). */
export const IS_BETA = APP_VERSION.includes("-beta");
export const APP_BUILD_TITLE = `SRU Buddy v${APP_VERSION}`;

/** The version without its pre-release tag, e.g. "4.19.0". */
export const APP_VERSION_BASE = APP_VERSION.split("-")[0];
/** Short label for version pills: "v4.19.0 Beta" while in beta, "v4.19.0" after release. */
export const APP_VERSION_LABEL = IS_BETA ? `v${APP_VERSION_BASE} Beta` : `v${APP_VERSION_BASE}`;
