/**
 * What the Unifideck Decky plugin shows while the Unifideck app does the work:
 * one line, and the way back. It touches nothing else in Steam.
 */
import { FC, useState } from "react";
import { DialogButton } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { PanelSection } from "../components/shared/QamSection";
import { UnifideckIcon } from "../components/shared/UnifideckIcon";
import { initI18n } from "../i18n";
import { checkSteppedAside, switchToPlugin } from "./active-host";

const SteppedAsidePanel: FC = () => {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const back = async () => {
    setBusy(true);
    try {
      await switchToPlugin();
    } catch (e) {
      console.error("[Unifideck] could not switch back to the plugin:", e);
      setBusy(false);
    }
  };
  return (
    <PanelSection>
      <div style={{ marginBottom: 12 }}>{t("standalone.active")}</div>
      <DialogButton disabled={busy} onClick={() => void back()}>
        {busy ? t("common.working") : t("standalone.switchBack")}
      </DialogButton>
    </PanelSection>
  );
};

export function steppedAsidePlugin() {
  void initI18n();
  void checkSteppedAside();
  return {
    name: "Unifideck",
    titleView: <div>Unifideck</div>,
    content: <SteppedAsidePanel />,
    icon: <UnifideckIcon />,
    onDismount: () => undefined,
  };
}
