/**
 * StoreStorefrontButton — the cart beside the sign-out button in
 * `StoreConnections` rows. Opens that store's shop with the session the
 * user already has.
 *
 * Shown ONLY when the store is connected. `isConnected` arrives as a
 * prop rather than being re-derived from `status` here, so the cart and
 * the sign-out button cannot disagree about whether the user is signed
 * in — they read the same value, computed once in `StoreRow`. A cart
 * next to a "Sign in" button would be nonsense: there is no session to
 * shop with.
 *
 * Geometry is copied verbatim from `StoreAuthButton`, including the
 * `width: fit-content` + `minWidth: unset` pair that stops
 * `DialogButton` from stretching to fill the row. The focus ring lives
 * in `storeConnections.css.ts`, rendered once by the parent.
 */
import { FC, useCallback, useState } from "react";
import { DialogButton, showModal } from "@decky/ui";
import { FiShoppingCart } from "react-icons/fi";
import { useTranslation } from "react-i18next";
import { ChromiumInstallModal } from "../modals/ChromiumInstallModal";
import {
  BROWSER_MISSING,
  openStorefront,
} from "../../services/store/StorefrontLauncher";
import { useToast } from "../../hooks/useToast";
import { toastText, headerText } from "../../services/toast-text";
import { STORE_VISUALS } from "../../types/store";
import type { StoreId } from "../../types/api";
import { TEXT_MIN, TARGET_MIN_QAM } from "../../lib/ui-colors";

/**
 * How long the button stays disabled after a press.
 *
 * Steam takes a moment to bring the window up, and a second press in
 * that gap launches a second shortcut that Chromium immediately hands
 * off to the first instance and kills — leaving a phantom app flashing
 * in the running-games row. Long enough to cover that, short enough
 * that a launch which failed outright is retryable.
 */
const PRESS_LOCKOUT_MS = 5000;

interface Props {
  store: StoreId;
  /** The row's single signed-in verdict. Computed in `StoreRow`. */
  isConnected: boolean;
  busy?: boolean;
}

export const StoreStorefrontButton: FC<Props> = ({
  store,
  isConnected,
  busy,
}) => {
  const toast = useToast();
  const [opening, setOpening] = useState(false);
  const { t } = useTranslation();
  // Brand name, not a translatable word — interpolated into the
  // localized sentence, same source of truth as every other store label.
  const storeName = STORE_VISUALS[store]?.display_name ?? store;

  const open = useCallback(async () => {
    setOpening(true);
    window.setTimeout(() => setOpening(false), PRESS_LOCKOUT_MS);
    toast.info(
      headerText("toasts.header.store", { storeName }),
      toastText("toasts.storefrontOpening"),
    );
    let error: unknown = null;
    try {
      const result = await openStorefront(store);
      if (result.error === BROWSER_MISSING) {
        // Same prompt a browser sign-in gives; the shop opens once it's in.
        showModal(
          <ChromiumInstallModal
            onInstalled={() => void open()}
            closeModal={() => {}}
          />,
        );
        return;
      }
      if (!result.success) error = result.error;
    } catch (e) {
      error = e;
    }
    if (error !== null) {
      console.error(
        `[StoreStorefrontButton] ${store} storefront failed:`,
        error,
      );
      toast.error(
        headerText("toasts.header.store", { storeName }),
        toastText("toasts.storefrontFailed"),
      );
    }
  }, [store, storeName, toast]);

  if (!isConnected) return null;
  return (
    <DialogButton
      disabled={busy || opening}
      className="unifideck-store-shop-button"
      onClick={() => void open()}
      aria-label={t("storeConnections.openStore", { store: storeName })}
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "0 10px",
        fontSize: TEXT_MIN,
        height: TARGET_MIN_QAM,
        width: "fit-content",
        minWidth: TARGET_MIN_QAM,
      }}
    >
      <FiShoppingCart size={14} />
    </DialogButton>
  );
};
