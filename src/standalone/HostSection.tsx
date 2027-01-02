/**
 * Settings of the Unifideck app itself: uninstall it, and delete the
 * Unifideck Decky plugin while that is still there.
 */
import { FC, useEffect, useState } from "react";
import { ButtonItem } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { PanelSection, PanelSectionRow } from "../components/shared/QamSection";
import { useToast } from "../hooks/useToast";
import { isAppRunning } from "../lib/steam-bridge/kit";
import { headerText, toastText } from "../services/toast-text";
import {
  askAboutPlugin,
  canDeletePlugin,
  onPluginDeleted,
} from "./DeletePluginModal";
import { askToUninstall } from "./UninstallModal";

export const HostSection: FC = () => {
  const { t } = useTranslation();
  const toast = useToast();
  const [plugin, setPlugin] = useState(false);
  useEffect(() => {
    let mounted = true;
    void canDeletePlugin().then((can) => mounted && setPlugin(can));
    const stop = onPluginDeleted(() => setPlugin(false));
    return () => {
      mounted = false;
      stop();
    };
  }, []);
  const uninstall = () => {
    if (isAppRunning()) {
      toast.error(
        headerText("toasts.header.fullReset"),
        toastText("toasts.auth.closeGameFirst"),
      );
      return;
    }
    askToUninstall();
  };
  return (
    <PanelSection title={t("standalone.appSection")}>
      {plugin && (
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={askAboutPlugin}>
            {t("standalone.deletePluginLong")}
          </ButtonItem>
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={uninstall}>
          {t("standalone.uninstallApp")}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
};
