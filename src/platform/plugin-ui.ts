/**
 * What the plugin's UI is doing. The Unifideck app waits for "aside": Decky
 * unloads the old UI about a second after the backend has stepped aside, and
 * two UIs patching Steam at once leave each other's wrappers behind.
 */
export type PluginUiState = "working" | "aside";

export function announcePluginUi(state: PluginUiState): void {
  (
    window as unknown as { __unifideckPluginUi?: PluginUiState }
  ).__unifideckPluginUi = state;
}

export function pluginUiState(): PluginUiState | undefined {
  return (window as unknown as { __unifideckPluginUi?: PluginUiState })
    .__unifideckPluginUi;
}
