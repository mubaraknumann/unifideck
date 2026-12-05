/**
 * StoreOptionsBody — the live contents of one store's options modal.
 *
 * Shows how many games the store lists and its sync status, then the
 * store's actions: Open store, Sync games, Sync images, Replace all
 * images. It reads the sync state itself (`useStoreRowState`), so all of
 * it follows a run while the modal is open.
 *
 * "Sync images" downloads only what a game lacks and never touches an
 * existing image. "Replace all images" downloads every image again and
 * overwrites the existing files, including images the user set by hand,
 * so it asks first (`ReplaceImagesConfirmModal`).
 *
 * The sync actions arrive as callbacks: the modal renders outside the
 * plugin's React providers, so the row, which can read `SyncContext`,
 * hands them in. Every action closes the modal first, so its result
 * shows in the row's status slot and no second modal stacks on this one.
 */
import { FC, ReactNode } from "react";
import { DialogButton, Focusable, showModal } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FaImage, FaImages, FaSync } from "react-icons/fa";
import { ReplaceImagesConfirmModal } from "../modals/ReplaceImagesConfirmModal";
import type { StoreId } from "../../types/api";
import { useStoreRowState } from "./storeRowState";

interface Props {
  storeId: StoreId;
  displayName: string;
  /** Closes the options modal. */
  close: () => void;
  onSyncGames: () => void;
  /** `replace`: overwrite every existing image instead of filling gaps. */
  onSyncImages: (replace: boolean) => void;
  /** The Open store button, when the store has a storefront. */
  storefront: ReactNode;
}

export const StoreOptionsBody: FC<Props> = ({
  storeId,
  displayName,
  close,
  onSyncGames,
  onSyncImages,
  storefront,
}) => {
  const { t } = useTranslation();
  // The modal opens only for a signed-in store.
  const { line, syncDisabled, gameCount } = useStoreRowState(
    storeId,
    true,
    null,
  );
  const toneClass = line.tone === "error" ? " error" : "";

  const askToReplace = (): void => {
    close();
    const handle = showModal(
      <ReplaceImagesConfirmModal
        store={displayName}
        onConfirm={() => onSyncImages(true)}
        closeModal={() => handle.Close()}
      />,
    );
  };

  return (
    <>
      <div className="unifideck-store-row-detail">
        {t("storeConnections.gamesListed", { count: gameCount })}
      </div>
      {line.text && (
        <div className={`unifideck-store-row-detail${toneClass}`}>
          {line.text}
          {line.detail ? `: ${line.detail}` : ""}
        </div>
      )}
      <Focusable flow-children="column" className="unifideck-store-row-actions">
        {storefront}
        <DialogButton
          className="unifideck-store-action"
          disabled={syncDisabled}
          onClick={() => {
            close();
            onSyncGames();
          }}
        >
          <FaSync />
          {t("storeConnections.syncGames")}
        </DialogButton>
        <DialogButton
          className="unifideck-store-action"
          disabled={syncDisabled}
          onClick={() => {
            close();
            onSyncImages(false);
          }}
        >
          <FaImage />
          {t("storeConnections.syncImages")}
        </DialogButton>
        <DialogButton
          className="unifideck-store-action unifideck-store-replace-images"
          disabled={syncDisabled}
          onClick={askToReplace}
        >
          <FaImages />
          {t("storeConnections.replaceImages")}
        </DialogButton>
      </Focusable>
    </>
  );
};
