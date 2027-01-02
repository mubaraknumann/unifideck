/**
 * The plugin's way to the Unifideck app: one button, a question, progress.
 *
 * The app takes over by having Decky reload this plugin, which then shows
 * `stepped-aside.tsx`. So success needs no message here; only a failure does.
 */
import { FC, useEffect, useRef, useState } from "react";
import {
  ButtonItem,
  ConfirmModal,
  ProgressBarWithInfo,
  showModal,
} from "@decky/ui";
import { useTranslation } from "react-i18next";
import { useRPC } from "../api/useRPC";
import { rpcRoutes } from "../api/rpc-routes";
import { PanelSection, PanelSectionRow } from "../components/shared/QamSection";
import { stageLabel } from "../lib/plugin-update";
import { isAppRunning } from "../lib/steam-bridge/kit";

interface Offer {
  installed: boolean;
  version: string | null;
  size: number;
}

interface Status {
  state: string;
  reason: string;
  percent: number;
}

const POLL_MS = 1000;
/** From "done" until Decky has reloaded the plugin. */
const TAKE_OVER_MS = 60_000;

const STAGES: Record<string, string> = {
  starting: "start",
  downloading: "download_zip",
  installing: "installing_plugin",
  done: "download_remote",
};

const SwitchModal: FC<{ offer: Offer; closeModal?: () => void }> = ({
  offer,
  closeModal,
}) => {
  const { t } = useTranslation();
  const start = useRPC<[string | null], { started: boolean; reason: string }>(
    rpcRoutes.switchToApp,
  );
  const getStatus = useRPC<[number], Status>(rpcRoutes.getAppInstallStatus);
  const [status, setStatus] = useState<Status | null>(null);
  const [problem, setProblem] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  const fail = (reason: string) => {
    setStatus(null);
    setProblem(reason || t("standalone.switchFailed"));
  };

  const follow = (until: number) => {
    timer.current = setTimeout(async () => {
      const now = await getStatus(offer.size).catch(() => null);
      if (now?.state === "failed") return fail(now.reason);
      if (Date.now() > until) return fail("");
      if (now) setStatus(now);
      // "done" stays on screen until Decky has swapped this UI for the other.
      follow(now && now.state !== "done" ? Date.now() + TAKE_OVER_MS : until);
    }, POLL_MS);
  };

  const go = async () => {
    setProblem("");
    if (isAppRunning()) return setProblem(t("toasts.auth.closeGameFirst"));
    setStatus({ state: "starting", reason: "", percent: 0 });
    try {
      const { started, reason } = await start(offer.version);
      if (started) return follow(Date.now() + TAKE_OVER_MS);
      fail(reason === "downloading" ? t("toasts.updater.downloadRunning") : "");
    } catch (e) {
      console.error("[Unifideck] switching to the app failed:", e);
      fail("");
    }
  };

  return (
    <ConfirmModal
      strTitle={t("standalone.switchTitle")}
      strDescription={t("standalone.switchBody")}
      strOKButtonText={t("standalone.switch")}
      strCancelButtonText={t("common.cancel")}
      bOKDisabled={status !== null}
      bCancelDisabled={status !== null}
      onOK={() => void go()}
      onCancel={closeModal}
    >
      {problem && <div role="alert">{problem}</div>}
      {status && (
        <ProgressBarWithInfo
          layout="inline"
          bottomSeparator="none"
          nProgress={status.percent}
          indeterminate={status.state !== "downloading"}
          sOperationText={stageLabel(STAGES[status.state], t)}
        />
      )}
    </ConfirmModal>
  );
};

export const SwitchToApp: FC = () => {
  const { t } = useTranslation();
  const getOffer = useRPC<[], Offer | null>(rpcRoutes.getAppOffer);
  const [offer, setOffer] = useState<Offer | null>(null);
  useEffect(() => {
    let mounted = true;
    getOffer()
      .then((found) => mounted && setOffer(found))
      .catch(() => undefined);
    return () => {
      mounted = false;
    };
  }, [getOffer]);
  if (!offer) return null;
  return (
    <PanelSection title={t("standalone.appSection")}>
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          onClick={() => showModal(<SwitchModal offer={offer} />)}
        >
          {t("standalone.switchToApp")}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
};
