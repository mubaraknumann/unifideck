/**
 * The speed graph of our hero download: one sample a second, plus the peak.
 * Steam keeps its own history for its downloads; ours is built here from the
 * rates the backend reports. A new hero starts a new graph.
 */
import type { SteamHistorySample } from "./steam-types";

const MAX_SAMPLES = 120;

export class RateHistory {
  private appid = 0;
  private list: SteamHistorySample[] = [];
  private peakBps = 0;

  /** Record one sample (bytes/s) for `appid` at `nowS` (seconds). */
  sample(appid: number, netBps: number, diskBps: number, nowS: number): void {
    if (appid !== this.appid) this.reset(appid);
    const net = Math.max(0, Math.round(Number(netBps) || 0));
    const disk = Math.max(0, Math.round(Number(diskBps) || 0));
    const last = this.list[this.list.length - 1];
    if (last && last.rt_sample_time === nowS) {
      last.network_bytes_per_second = net;
      last.disc_bytes_per_second = disk;
    } else {
      this.list.push({
        appid,
        rt_sample_time: nowS,
        network_bytes_per_second: net,
        disc_bytes_per_second: disk,
        is_upload: false,
      });
      if (this.list.length > MAX_SAMPLES) this.list.shift();
    }
    this.peakBps = Math.max(this.peakBps, net);
  }

  reset(appid = 0): void {
    this.appid = appid;
    this.list = [];
    this.peakBps = 0;
  }

  get samples(): SteamHistorySample[] {
    return this.list;
  }

  get peak(): number {
    return this.peakBps;
  }
}
