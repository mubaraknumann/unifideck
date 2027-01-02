/**
 * SupportSection — ways to support Unifideck, as one row of logos. Each shows
 * a QR code, so paying or signing in happens on the user's phone.
 */
import { FC } from "react";
import { DialogButton, Focusable, showModal } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { PanelSection, PanelSectionRow } from "../shared/QamSection";
import { SupportQrModal } from "../modals/SupportQrModal";
import { SUPPORT_LINKS } from "./support-links";

export const SupportSection: FC = () => {
  const { t } = useTranslation();
  return (
    <PanelSection title={t("support.title")}>
      <PanelSectionRow>
        <Focusable flow-children="row" style={{ display: "flex", gap: 8 }}>
          {SUPPORT_LINKS.map((link) => (
            <DialogButton
              key={link.name}
              aria-label={link.name}
              onClick={() => showModal(<SupportQrModal link={link} />)}
              style={{
                flex: "1 1 0",
                minWidth: 0, // Steam's own minimum is too wide for four
                height: 40,
                padding: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <link.Icon size={22} aria-hidden />
            </DialogButton>
          ))}
        </Focusable>
      </PanelSectionRow>
    </PanelSection>
  );
};
