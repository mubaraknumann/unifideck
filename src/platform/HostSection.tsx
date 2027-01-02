/**
 * Settings that only one of the two hosts has. In the plugin that is the
 * switch to the Unifideck app, once the app is released (`OFFER_APP`).
 * `rollup.standalone.config.mjs` swaps in `src/standalone/HostSection.tsx`.
 */
import type { FC } from "react";
import { OFFER_APP } from "./build";
import { SwitchToApp } from "./SwitchToApp";

export const HostSection: FC = () => (OFFER_APP ? <SwitchToApp /> : null);
