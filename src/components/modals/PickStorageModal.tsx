/**
 * PickStorageModal — install-time storage location selector.
 *
 * Lists every writable device the backend reports as a radio-style
 * row, plus a "Choose Another Location..." option that expands an
 * inline `StoragePathPicker`. When the user confirms a folder via
 * "Use This Folder", the picker collapses and the selected path
 * becomes a persistent radio option.  Clicking the confirmed row
 * re-opens the picker.
 */
import { FC, useCallback, useState } from "react";
import { ConfirmModal, DialogButton, showModal } from "@decky/ui";
import { useTranslation } from "react-i18next";
import { StoragePathPicker } from "./StoragePathPicker";
import type {
  StorageLocation,
  StorageLocationInfo,
} from "../../types/downloads";
import { formatDecimalSize } from "../../utils/format";
import { UI, TEXT_MIN } from "../../lib/ui-colors";

/* ---- Props ---- */

interface Props {
  gameTitle: string;
  gameSizeBytes?: number;
  locations: StorageLocationInfo[];
  defaultLocation: StorageLocation;
  setCustomPath: (path: string) => Promise<boolean>;
  onConfirm: (storage: StorageLocation, customPath?: string) => void;
  onCancel: () => void;
}

/* ---- Helpers ---- */

/* ---- Radio row for a storage location ---- */

/** The radio dot: filled when selected. */
const Radio: FC<{ selected: boolean }> = ({ selected }) => (
  <div
    aria-hidden
    style={{
      width: 16,
      height: 16,
      borderRadius: "50%",
      border: `2px solid ${selected ? UI.text : UI.muted}`,
      background: selected ? UI.text : "transparent",
      flexShrink: 0,
      marginTop: 2,
    }}
  />
);

/** A DialogButton, so the row gets Steam's own focus highlight (the bare
 *  Focusable it used to be showed no focus at all) and answers a tap. */
const rowStyle = {
  display: "flex",
  alignItems: "flex-start",
  gap: 10,
  padding: "10px 12px",
  height: "auto",
  width: "100%",
  minWidth: 0,
  textAlign: "left",
} as const;

const LocationRow: FC<{
  selected: boolean;
  onSelect: () => void;
  label: string;
  path: string;
  freeGb: number;
}> = ({ selected, onSelect, label, path, freeGb }) => {
  const { t } = useTranslation();
  return (
    <DialogButton onClick={onSelect} aria-checked={selected} style={rowStyle}>
      <Radio selected={selected} />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 13, fontWeight: 600 }}>{label}</div>
        <div
          style={{
            fontSize: TEXT_MIN,
            color: UI.muted,
            wordBreak: "break-all",
            marginTop: 2,
          }}
        >
          {path}
        </div>
        {freeGb > 0 && (
          <div style={{ fontSize: TEXT_MIN, color: UI.muted, marginTop: 1 }}>
            {t("pickStorage.freeSpace", { size: freeGb.toFixed(1) })}
          </div>
        )}
      </div>
    </DialogButton>
  );
};

/* ---- Component ---- */

export const PickStorageModal: FC<Props> = ({
  gameTitle,
  gameSizeBytes,
  locations,
  defaultLocation,
  setCustomPath,
  onConfirm,
  onCancel,
}) => {
  const { t } = useTranslation();

  const available = locations.filter((l) => l.available);
  /* Externals are every row that isn't internal storage or the custom
     path. When the list arrived and holds none, say so — a drive the
     backend failed to detect used to render as nothing at all, leaving
     the user staring at a picker that silently offered only internal
     storage. An empty list means the RPC failed, a different problem
     that this note must not claim to explain. */
  const noExternal =
    available.length > 0 &&
    !available.some((l) => l.id !== "internal" && l.id !== "custom");
  const [selectedId, setSelectedId] =
    useState<StorageLocation>(defaultLocation);
  const [customPathPicked, setCustomPathPicked] = useState<string | null>(null);
  const [customFreeGb, setCustomFreeGb] = useState<number>(0);
  const [pickExpanded, setPickExpanded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);

  const handleInstall = useCallback(async () => {
    setSaving(true);
    try {
      console.log(
        "[PickStorageModal] install: storage=%s customPath=%s",
        selectedId,
        customPathPicked ?? "none",
      );
      if (selectedId === "custom" && customPathPicked) {
        console.log(
          "[PickStorageModal] persisting custom path:",
          customPathPicked,
        );
        // A folder the backend refused (not writable, gone) must not go on
        // to an install that will fail later with a less useful message.
        if (!(await setCustomPath(customPathPicked))) {
          setSaveFailed(true);
          return;
        }
      }
      onConfirm(selectedId, customPathPicked ?? undefined);
    } finally {
      setSaving(false);
    }
  }, [selectedId, customPathPicked, setCustomPath, onConfirm]);

  const handleCustomPicked = (path: string, freeGb: number) => {
    setSaveFailed(false);
    setCustomPathPicked(path);
    setCustomFreeGb(freeGb);
    setPickExpanded(false);
    setSelectedId("custom");
  };

  return (
    <ConfirmModal
      strTitle={t("pickStorage.title")}
      strOKButtonText={saving ? t("common.working") : t("playButton.install")}
      strCancelButtonText={t("common.cancel")}
      bOKDisabled={saving || (selectedId === "custom" && !customPathPicked)}
      onOK={handleInstall}
      onCancel={onCancel}
    >
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 8,
          minWidth: 320,
        }}
      >
        {/* Game info header */}
        <div style={{ marginBottom: 4 }}>
          <div style={{ fontWeight: 700, fontSize: 14 }}>{gameTitle}</div>
          {gameSizeBytes != null && gameSizeBytes > 0 && (
            <div style={{ fontSize: 12, color: UI.muted, marginTop: 2 }}>
              {t("pickStorage.gameSizeValue", {
                size: formatDecimalSize(gameSizeBytes),
              })}
            </div>
          )}
        </div>

        {/* Predefined locations (internal, sdcard, etc.) */}
        {available.map((loc) => {
          if (loc.id === "custom") return null;
          return (
            <LocationRow
              key={loc.id}
              selected={selectedId === loc.id}
              onSelect={() => {
                setSelectedId(loc.id);
                setPickExpanded(false);
              }}
              label={loc.label}
              path={loc.path}
              freeGb={loc.free_space_gb}
            />
          );
        })}

        {noExternal && (
          <div style={{ fontSize: 12, color: UI.muted, padding: "0 12px" }}>
            {t("storageSettings.noExternalDrives")}
          </div>
        )}

        {/* Confirmed custom path (collapsed). Selecting it keeps the pick;
            "Change…" reopens the folder picker. (Selecting it used to clear
            the pick and reopen the picker, so the D-pad passing over it
            threw the user's choice away.) */}
        {customPathPicked && !pickExpanded && (
          <>
            <LocationRow
              selected={selectedId === "custom"}
              onSelect={() => setSelectedId("custom")}
              label={t("pickStorage.customLabel")}
              path={customPathPicked}
              freeGb={customFreeGb}
            />
            <DialogButton
              style={{ width: "auto", minWidth: 0, alignSelf: "flex-start" }}
              onClick={() => {
                setSelectedId("custom");
                setPickExpanded(true);
              }}
            >
              {t("pickStorage.change")}
            </DialogButton>
          </>
        )}
        {saveFailed && (
          <div role="alert" style={{ fontSize: 13, color: UI.dangerText }}>
            {t("pickStorage.folderRejected")}
          </div>
        )}

        {/* Choose Another Location… (hidden when custom already confirmed) */}
        {!customPathPicked && (
          <DialogButton
            onClick={() => {
              setSelectedId("custom");
              setPickExpanded(true);
            }}
            aria-checked={selectedId === "custom"}
            style={rowStyle}
          >
            <Radio selected={selectedId === "custom"} />
            <div style={{ fontSize: 13, fontWeight: 600 }}>
              {t("pickStorage.customOption")}
            </div>
          </DialogButton>
        )}

        {/* Inline file picker (expanded) */}
        {selectedId === "custom" && pickExpanded && (
          <div
            style={{
              padding: "8px 8px 8px 26px",
              background: "rgba(0,0,0,0.15)",
              borderRadius: 6,
            }}
          >
            <StoragePathPicker
              startPath={
                locations.find((l) => l.id === "custom")?.path ?? "/home"
              }
              onConfirm={handleCustomPicked}
            />
          </div>
        )}
      </div>
    </ConfirmModal>
  );
};

/* ---- Promise helper ---- */

export interface PickStorageResult {
  storage: StorageLocation;
  customPath?: string;
}

/**
 * Open the storage picker modal and resolve with the user's
 * choice, or `null` if they cancelled.
 *
 * ``onConfirm`` closes the modal and resolves with the pick.
 * ``onCancel`` (Cancel button / B key) resolves with ``null``.
 * A ``settled`` guard prevents double-resolution.
 */
export function pickStorageForInstall(
  gameTitle: string,
  gameSizeBytes: number | undefined,
  locations: StorageLocationInfo[],
  defaultLocation: StorageLocation,
  setCustomPath: (path: string) => Promise<boolean>,
): Promise<PickStorageResult | null> {
  return new Promise((resolve) => {
    let settled = false;
    const handle = showModal(
      <PickStorageModal
        gameTitle={gameTitle}
        gameSizeBytes={gameSizeBytes}
        locations={locations}
        defaultLocation={defaultLocation}
        setCustomPath={setCustomPath}
        onConfirm={(storage, customPath) => {
          if (settled) return;
          settled = true;
          handle?.Close();
          resolve({ storage, customPath });
        }}
        onCancel={() => {
          if (settled) return;
          settled = true;
          handle?.Close();
          resolve(null);
        }}
      />,
    );
  });
}
