/**
 * Steam's App-Details and tab class maps, by name.
 *
 * Replaces `@decky/ui`'s named maps (`playSectionClasses`, …): each is
 * found by a set of keys only that CSS module has, through `findClassMap`
 * (Steam's own maps, our per-build table, then Decky's tables). Resolved
 * on first use and kept once found; `{}` while not found, so a caller
 * reading `.Container` gets `undefined` and skips, never throws.
 */
import { findClassMap } from "./index";

type ClassMap = Record<string, string>;

function named(keys: readonly string[]): () => ClassMap {
  let found: ClassMap | null = null;
  return () => {
    if (found) return found;
    const map = findClassMap(keys);
    if (Object.keys(map).length) found = map;
    return map;
  };
}

/** Play bar: `Container`, `PlayBar`, `MenuButton`, `CloudStatus*`, … */
export const playSectionClasses = named([
  "PlayBar",
  "StickyHeader",
  "MenuButton",
  "ControllerConfigButton",
]);

/** App-Details section styler: `PlaySection`, `AppButtons`, `ActionRow`, … */
export const basicAppDetailsSectionStylerClasses = named([
  "AppDetailsContainer",
  "PlaySection",
  "AppButtons",
  "GameInfoQuickLinks",
]);

/** The Play/Install button: `PlayButtonContainer`, `StreamingSelector`, … */
export const appActionButtonClasses = named([
  "PlayButtonContainer",
  "StreamingSelector",
  "ShutdownAppButton",
]);

/** The hero header: `TopCapsule`, `ImgSrc`, `FallbackArt`, … */
export const appDetailsHeaderClasses = named([
  "TopCapsule",
  "ImgSrc",
  "FallbackArt",
]);

/** The App-Details page frame: `InnerContainer`, `Header`, … */
export const appDetailsClasses = named([
  "ScrollContainer",
  "InnerContainer",
  "PreventScrolling",
  "HeaderLoaded",
]);

/** Steam's tabbed page (library tabs, QAM tabs): `TabRowTabs`, `TabCount`, … */
export const gamepadTabbedPageClasses = named([
  "GamepadTabbedPage",
  "TabRowTabs",
  "TabCount",
]);

/**
 * Steam's Quick Access panel sections: `PanelSection` (16px side padding,
 * bottom margin), `PanelSectionTitle`, `PanelSectionRow`. Read from our own
 * class table, so QAM layout does not depend on which Steam component the
 * running Decky maps its `PanelSection` to.
 */
export const quickAccessControlsClasses = named([
  "PanelSection",
  "PanelSectionTitle",
  "PanelSectionRow",
]);
