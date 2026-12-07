/**
 * Our Steam patching kit: function patching, React tree helpers and
 * Steam's router, with the same contracts as `@decky/ui`'s, so the
 * plugin's Steam patching does not depend on which `@decky/ui` the running
 * Decky Loader ships. Decky's UI components (DialogButton, Focusable, …)
 * stay on `@decky/ui`: they are its plugin UI contract.
 */
export {
  afterPatch,
  beforePatch,
  replacePatch,
  callOriginal,
  type Patch,
  type PatchOptions,
} from "./patcher";
export {
  createReactTreePatcher,
  fakeRenderComponent,
  findInReactTree,
  findInTree,
  reactHookDispatcher,
  wrapReactClass,
  wrapReactType,
  type FindInTreeOptions,
  type TreeFilter,
} from "./react";
export {
  focusedWindow,
  gamepadMainWindow,
  isAppRunning,
  navigate,
  steamUIStore,
  type SteamUIStore,
  type SteamWindowInstance,
} from "./navigation";
