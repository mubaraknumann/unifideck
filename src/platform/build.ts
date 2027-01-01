/**
 * Which build this is. `rollup.standalone.config.mjs` swaps this file for
 * `src/standalone/build.ts`, so each bundle holds only its own answer.
 */
export const STANDALONE: boolean = false;
