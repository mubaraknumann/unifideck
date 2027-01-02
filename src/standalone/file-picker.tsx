/**
 * The Unifideck app's file picker, in place of Decky's. Opens at a folder and
 * stays inside it: what it is for is picking a file of one game.
 */
import { FC, useEffect, useState, type ReactNode } from "react";
import {
  ConfirmModal,
  DialogButton,
  Focusable,
  ToggleField,
  showModal,
} from "@decky/ui";
import { useTranslation } from "react-i18next";
import { FaFile, FaFolder } from "react-icons/fa";
import { rpcRoutes } from "../api/rpc-routes";
import { useRPC } from "../api/useRPC";

interface Listing {
  path: string;
  directories: string[];
  files: string[];
}

interface Props {
  root: string;
  /** Without the dot. Everything is listed when empty. */
  extensions: string[];
  onDone: (path: string | null) => void;
  closeModal?: () => void;
}

export const isListed = (name: string, extensions: string[]): boolean =>
  !extensions.length ||
  extensions.some((e) => name.toLowerCase().endsWith(`.${e.toLowerCase()}`));

const FilePickerModal: FC<Props> = ({
  root,
  extensions,
  onDone,
  closeModal,
}) => {
  const { t } = useTranslation();
  const list = useRPC<[string, boolean, string, boolean], Listing>(
    rpcRoutes.listDirectory,
  );
  const [path, setPath] = useState(root);
  const [all, setAll] = useState(false);
  const [listing, setListing] = useState<Listing | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    setListing(null);
    setFailed(false);
    list(path, false, "name", true)
      .then((found) => current && setListing(found))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [list, path]);

  const finish = (picked: string | null) => {
    onDone(picked);
    closeModal?.();
  };
  const files = (listing?.files ?? []).filter(
    (name) => all || isListed(name, extensions),
  );
  const row = (key: string, icon: ReactNode, go: () => void) => (
    <DialogButton
      key={key}
      onClick={go}
      style={{ textAlign: "start", fontSize: 13, padding: "8px 12px" }}
    >
      <span style={{ marginInlineEnd: 8 }}>{icon}</span>
      {key}
    </DialogButton>
  );

  return (
    <ConfirmModal
      strTitle={t("play.exe.browse")}
      bAlertDialog
      strOKButtonText={t("common.cancel")}
      onOK={() => finish(null)}
      onCancel={() => finish(null)}
    >
      <div style={{ fontSize: 12, opacity: 0.7, wordBreak: "break-all" }}>
        {path}
      </div>
      <ToggleField
        label={t("play.exe.allFiles")}
        checked={all}
        onChange={setAll}
      />
      <Focusable
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 2,
          maxHeight: 280,
          overflowY: "auto",
        }}
      >
        {path !== root &&
          row("..", <FaFolder />, () =>
            setPath(path.slice(0, path.lastIndexOf("/"))),
          )}
        {listing?.directories.map((name) =>
          row(name, <FaFolder />, () => setPath(`${path}/${name}`)),
        )}
        {files.map((name) =>
          row(name, <FaFile />, () => finish(`${path}/${name}`)),
        )}
        {!listing && !failed && <div>{t("common.loading")}</div>}
        {failed && <div>{t("storageSettings.listFailed")}</div>}
        {listing && !listing.directories.length && !files.length && (
          <div>{t("storageSettings.emptyDirectory")}</div>
        )}
      </Focusable>
    </ConfirmModal>
  );
};

/** Resolves with the file's full path, rejects when the user cancels. */
export function pickFile(root: string, extensions: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    showModal(
      <FilePickerModal
        root={root.replace(/\/+$/, "")}
        extensions={extensions}
        onDone={(path) =>
          path ? resolve(path) : reject(new Error("cancelled"))
        }
      />,
    );
  });
}
