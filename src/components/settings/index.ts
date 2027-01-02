/**
 * Settings — barrel export.
 *
 * The panels rendered in the QuickAccess Settings tab, in display
 * order : StoreConnections, XboxPcSection, LibrarySync, LanguageSelector,
 * CollectionsToggle, StoreOwnershipToggle,
 * PluginUpdater, CaptureLogsSection, CleanupSection, SupportSection. Plus
 * StoreAuthButton, which is not a panel — it is the per-store button used
 * inside StoreConnections.
 *
 * All are presentational and reach into hooks/contexts for state.
 */
export { StoreConnections } from "./StoreConnections";
export { XboxPcSection } from "./XboxPcSection";
export { LibrarySync } from "./LibrarySync";
export { LanguageSelector } from "./LanguageSelector";
export { CollectionsToggle } from "./CollectionsToggle";
export { StoreOwnershipToggle } from "./StoreOwnershipToggle";
export { CleanupSection } from "./CleanupSection";
export { CaptureLogsSection } from "./CaptureLogsSection";
export { SupportSection } from "./SupportSection";
export { StoreAuthButton } from "./StoreAuthButton";
export { StoreStorefrontButton } from "./StoreStorefrontButton";
export { PluginUpdater } from "./PluginUpdater";
