/**
 * GameDetailsViewModeToggle — settings-tab section exposing the
 * compact / full game-details preference. Reads/writes via
 * `useViewMode` so every consumer (GameInfoPanel, etc.) stays in sync.
 */
import { FC } from "react";
import { ToggleField } from "@decky/ui";
import { PanelSection, PanelSectionRow } from "../shared/QamSection";
import { useTranslation } from "react-i18next";
import { useViewMode } from "../../hooks/useViewMode";

export const GameDetailsViewModeToggle: FC = () => {
  const { t } = useTranslation();
  const { mode, setMode } = useViewMode();
  const compact = mode === "compact";
  return (
    <PanelSection title={t("gameDetailsSettings.title")}>
      <PanelSectionRow>
        <ToggleField
          // A fixed label: the switch shows on/off. The label used to flip
          // with the state, so "Detailed" sat beside a switch that was off.
          label={t("gameDetailsSettings.simpleLabel")}
          checked={compact}
          onChange={(c) => setMode(c ? "compact" : "full")}
        />
      </PanelSectionRow>
    </PanelSection>
  );
};
