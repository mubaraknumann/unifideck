/**
 * Unifideck Decky plugin entry. Decides whether the plugin does the work, or steps
 * aside because the Unifideck app is active on this device. Everything
 * else is in `app/start-unifideck.tsx`, which both builds share.
 */
import { definePlugin } from "@decky/api";
import { startUnifideck } from "./app/start-unifideck";
import {
  checkSteppedAside,
  removeStandaloneUi,
  standaloneIsActive,
} from "./platform/active-host";
import { announcePluginUi } from "./platform/plugin-ui";
import { steppedAsidePlugin } from "./platform/stepped-aside";

export default definePlugin(() => {
  if (standaloneIsActive()) {
    announcePluginUi("aside");
    return steppedAsidePlugin();
  }
  announcePluginUi("working");
  removeStandaloneUi();
  void checkSteppedAside();
  return startUnifideck();
});
