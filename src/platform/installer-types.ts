/** How `PluginUpdateModal` and the two installers talk. */
import type { ReleaseInfo } from "../lib/plugin-update";

export interface InstallListener {
  onStart: () => void;
  /** `stage` is one of the names `stageLabel` knows. */
  onProgress: (percent: number, stage: string) => void;
  onFinish: () => void;
  /** This UI is being replaced: nobody will report the end here. */
  onGone: () => void;
  /** `reason` is for the user, in English, or empty. */
  onFail: (why: "timeout" | "failed", reason: string) => void;
}

export interface InstallRequest {
  release: ReleaseInfo;
  displayVersion: string;
  /** Decky's `PluginInstallType`. */
  installType: number;
}

/** What is in the way, for a message. Empty when it started. */
export type InstallRefusal = "" | "unavailable" | "gameRunning" | "downloading";
