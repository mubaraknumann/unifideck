/**
 * DlcSelectModal — which DLC of an Xbox PC game to install.
 *
 * Two modes, one list (`useXboxPcDlc` / `get_xbox_pc_dlc`):
 *
 *  - `install`: shown by the install flow before the storage picker, only
 *    when the game has large DLC (over 1 GiB). It lists the large DLC,
 *    ticked as the DLC page left them (all of them when nothing was
 *    chosen); small DLC is only counted. Confirm resolves the ticked
 *    large ids.
 *  - `manage`: the game page's DLC button. Every owned DLC with its state.
 *    Before install, the ticks are saved and the install picker opens
 *    with them. On an installed game, ticking a DLC makes Play show Update
 *    (it downloads when the user presses it) and unticking removes it.
 *
 * Built on the shared `ToggleListModal`; this file adds the Xbox sizes,
 * states and totals. Pure presentational: the caller saves the choice.
 */
import { FC, ReactNode, useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { XboxPcDlc } from "../../types/api";
import { formatDecimalSize } from "../../utils/format";
import { ToggleListModal } from "./ToggleListModal";

export type DlcModalMode = "install" | "manage";

interface Props {
  mode: DlcModalMode;
  gameTitle: string;
  dlc: XboxPcDlc[];
  /** False before the game is installed: the choice is then saved for
   *  the install. */
  installed: boolean;
  /** Install mode: the game's own download size, for the total. 0 = unknown. */
  baseBytes?: number;
  onConfirm: (selected: string[]) => void;
  closeModal?: () => void;
}

function sizeLabel(dlc: XboxPcDlc, unknown: string): string {
  return dlc.size_bytes == null ? unknown : formatDecimalSize(dlc.size_bytes);
}

export const DlcSelectModal: FC<Props> = ({
  mode,
  gameTitle,
  dlc,
  installed,
  baseBytes = 0,
  onConfirm,
  closeModal,
}) => {
  const { t } = useTranslation();
  const shown = useMemo(
    () => (mode === "install" ? dlc.filter((d) => d.large) : dlc),
    [mode, dlc],
  );
  const smallCount =
    mode === "install" ? dlc.filter((d) => !d.large && d.chosen).length : 0;
  // Install mode: the whole download, the game plus every add-on that
  // comes with it (the small ones the DLC page left ticked, and the
  // large ones ticked here).
  const smallBytes =
    mode === "install"
      ? dlc
          .filter((d) => !d.large && d.chosen)
          .reduce((sum, d) => sum + (d.size_bytes ?? 0), 0)
      : 0;

  // A DLC that is not chosen needs no state: its switch already says so.
  const stateText = (d: XboxPcDlc): string =>
    d.state === "declined" ? "" : t(`dlcModal.state.${d.state}`);

  const footer = (ticked: ReadonlySet<string>): ReactNode => {
    const total = shown
      .filter((d) => ticked.has(d.product_id))
      .reduce((sum, d) => sum + (d.size_bytes ?? 0), 0);
    const addonBytes = total + smallBytes;
    return (
      <>
        {mode === "install" ? (
          <>
            <div>
              {t("dlcModal.totalDownload", {
                size: formatDecimalSize(baseBytes + addonBytes),
              })}
            </div>
            <div>
              {baseBytes > 0
                ? t("dlcModal.breakdown", {
                    game: formatDecimalSize(baseBytes),
                    addons: formatDecimalSize(addonBytes),
                  })
                : t("dlcModal.addonsOnly", {
                    addons: formatDecimalSize(addonBytes),
                  })}
            </div>
          </>
        ) : (
          t("dlcModal.total", { size: formatDecimalSize(total) })
        )}
        {smallCount > 0 && (
          <div>{t("dlcModal.smallIncluded", { count: smallCount })}</div>
        )}
      </>
    );
  };

  return (
    <ToggleListModal
      title={t("dlcModal.title")}
      description={t(
        mode === "manage" && !installed
          ? "dlcModal.chooseAtInstall"
          : `dlcModal.description.${mode}`,
        { title: gameTitle },
      )}
      okText={t(mode === "install" ? "dlcModal.install" : "dlcModal.save")}
      items={shown.map((d) => ({
        key: d.product_id,
        label: d.title,
        description: [sizeLabel(d, t("dlcModal.sizeUnknown")), stateText(d)]
          .filter(Boolean)
          .join(" · "),
      }))}
      initial={shown.filter((d) => d.chosen).map((d) => d.product_id)}
      footer={footer}
      onConfirm={onConfirm}
      closeModal={closeModal}
    />
  );
};
