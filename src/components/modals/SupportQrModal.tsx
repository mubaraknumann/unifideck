/**
 * SupportQrModal — one support link as a QR code, to open on a phone.
 */
import { FC } from "react";
import { DialogButton, ModalRoot } from "@decky/ui";
import { useTranslation } from "react-i18next";
import type { SupportLink } from "../settings/support-links";

/** White margin in modules. Scanners need it, above all on a dark dialog. */
const MARGIN = 4;

/** Any taller and the dialog scrolls its heading away on the Deck's screen. */
const CODE_PX = 180;

interface Props {
  link: SupportLink;
  closeModal?: () => void;
}

export const SupportQrModal: FC<Props> = ({ link, closeModal }) => {
  const { t } = useTranslation();
  const size = link.modules + 2 * MARGIN;
  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <div className="DialogHeader" role="heading" aria-level={1}>
        {link.name}
      </div>
      <div style={{ textAlign: "center" }}>
        <svg
          role="img"
          aria-label={link.url}
          width={CODE_PX}
          height={CODE_PX}
          viewBox={`${-MARGIN} ${-MARGIN} ${size} ${size}`}
          shapeRendering="crispEdges"
        >
          <rect
            x={-MARGIN}
            y={-MARGIN}
            width={size}
            height={size}
            fill="#fff"
          />
          <path d={link.path} fill="#000" />
        </svg>
        <div
          className="DialogBodyText"
          dir="ltr"
          style={{
            margin: "8px 0 12px",
            textAlign: "center",
            wordBreak: "break-word",
          }}
        >
          {link.url.replace("https://", "")}
        </div>
      </div>
      <DialogButton onClick={() => closeModal?.()}>
        {t("common.close")}
      </DialogButton>
    </ModalRoot>
  );
};
