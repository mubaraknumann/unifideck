/**
 * Shared atoms — barrel export.
 *
 * Small, reusable pieces used by multiple feature areas :
 *  - StoreIcon  : brand badge for Epic / GOG / Amazon / etc.
 *  - SteamIcons : Steam's own action glyphs, for surfaces that
 *                 sit next to vanilla Steam UI.
 *  - GameVaultIcon : the one store glyph react-icons doesn't ship.
 *  - StatusRow  : the loading / "couldn't load, Retry" row for QAM sections.
 *
 * Consumers should prefer these over rolling their own
 * markup so a brand-color change or a layout tweak is a
 * one-file edit.
 */
export { StoreIcon } from "./StoreIcon";
export { SteamControllerIcon, SteamGearIcon } from "./SteamIcons";
export { GameVaultIcon } from "./GameVaultIcon";
export { StatusRow } from "./StatusRow";
export { PanelSection, PanelSectionRow } from "./QamSection";
export { RomMIcon } from "./RomMIcon";
