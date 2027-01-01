/** Settings of the Unifideck app: delete the Unifideck Decky plugin, while it is there. */
import { FC, useEffect, useState } from "react";
import { ButtonItem } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { PanelSection, PanelSectionRow } from "../components/shared/QamSection";
import {
  askAboutPlugin,
  canDeletePlugin,
  onPluginDeleted,
} from "./DeletePluginModal";

export const HostSection: FC = () => {
  const { t } = useTranslation();
  const [shown, setShown] = useState(false);
  useEffect(() => {
    let mounted = true;
    void canDeletePlugin().then((can) => mounted && setShown(can));
    const stop = onPluginDeleted(() => setShown(false));
    return () => {
      mounted = false;
      stop();
    };
  }, []);
  if (!shown) return null;
  return (
    <PanelSection title={t("standalone.pluginSection")}>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={askAboutPlugin}>
          {t("standalone.deletePlugin")}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
};
