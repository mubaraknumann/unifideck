/**
 * CollectionsToggle — settings-tab section under the "STEAM COLLECTIONS"
 * heading. Hosts two independent toggles that happen to share this
 * heading:
 *
 *  - Steam Collections opt-in for the `[Unifideck]` collections. Default
 *    OFF: most users get the in-library tabs (which sync nowhere), and
 *    only those who want store collections mirrored into Desktop mode /
 *    their other Steam devices turn this on. Reads/writes via
 *    `useCollectionsEnabled`, so toggling takes effect live — turning it
 *    off deletes the collections immediately. With TabMaster installed and
 *    collections off, the row says what that costs: TabMaster hides our
 *    library tabs, so collections are the only way to get store tabs.
 *  - "Group duplicates" for the "All Games" / "Great on Deck" /
 *    "Installed" native tabs — collapse a title's cross-store copies to
 *    one tile (on) or show every store's copy separately (off, the
 *    default). Reads/writes via `useGroupDuplicatesEnabled`; the native
 *    tab filters read the same setting live, and `tab-container`
 *    rebuilds the tabs on the same change event, so this also takes
 *    effect without a restart.
 */
import { FC } from "react";
import { ToggleField } from "@decky/ui";
import { PanelSection, PanelSectionRow } from "../shared/QamSection";
import { useTranslation } from "react-i18next";
import { useCollectionsEnabled } from "../../hooks/useCollectionsEnabled";
import { useGroupDuplicatesEnabled } from "../../hooks/useGroupDuplicatesEnabled";
import { isTabMasterInstalled } from "../../lib/steam-bridge/tab-container";

export const CollectionsToggle: FC = () => {
  const { t } = useTranslation();
  const { enabled, setEnabled } = useCollectionsEnabled();
  const { enabled: groupDuplicates, setEnabled: setGroupDuplicates } =
    useGroupDuplicatesEnabled();
  return (
    <PanelSection title={t("collectionSettings.sectionTitle")}>
      <PanelSectionRow>
        <ToggleField
          // A fixed label: the switch already shows on/off.
          label={t("collectionSettings.steamCollections")}
          description={
            !enabled && isTabMasterInstalled()
              ? t("collectionSettings.tabMasterHint")
              : undefined
          }
          checked={enabled}
          onChange={setEnabled}
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <ToggleField
          label={t("collectionSettings.groupDuplicates")}
          checked={groupDuplicates}
          onChange={setGroupDuplicates}
        />
      </PanelSectionRow>
    </PanelSection>
  );
};
