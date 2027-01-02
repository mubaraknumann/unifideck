/**
 * Which build this is. `rollup.standalone.config.mjs` swaps this file for
 * `src/standalone/build.ts`, so each bundle holds only its own answer.
 */
export const STANDALONE: boolean = false;

/**
 * Whether the plugin offers the Unifideck app. Turn it on with the first
 * release that has the app. `build-plugin.sh` reads this line too: only then
 * does the plugin's package carry `install.sh`.
 */
export const OFFER_APP: boolean = false;
