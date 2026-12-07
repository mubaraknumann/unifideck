/**
 * Opens the cloud-save conflict picker for a launcher event.
 *
 * Two routes deliver the same launcher events: the EventBus push
 * (`boot-event-listener`) and the launcher-toast poll (`launcherToasts`).
 * Each used to open its own picker, so one conflict could stack two
 * modals. This is the one opener, and it ignores a second open of a
 * picker for the same store, game and phase while the first is up.
 */
import { showModal } from "@decky/ui";
import { EventBusClient } from "../api/event-bus-client";
import { CloudSaveConflictModal } from "../components/modals/CloudSaveConflictModal";

interface ConflictEvent {
  action?: { args?: string[] };
  game_title?: unknown;
  local_snapshot?: unknown;
  remote_snapshot?: unknown;
}

const open = new Set<string>();

export function showCloudSaveConflict(ev: ConflictEvent): void {
  const [store, gameId, phase] = ev.action?.args ?? [];
  const key = `${store}|${gameId}|${phase}`;
  if (open.has(key)) return;
  open.add(key);
  const done = (): void => {
    open.delete(key);
  };
  showModal(
    <CloudSaveConflictModal
      gameTitle={String(ev.game_title ?? gameId)}
      local={(ev.local_snapshot ?? {}) as never}
      remote={(ev.remote_snapshot ?? {}) as never}
      onKeepLocal={() => {
        done();
        void EventBusClient.dispatchAction(
          "retry-sync",
          store,
          gameId,
          "sync_up",
        );
      }}
      onKeepRemote={() => {
        done();
        void EventBusClient.dispatchAction("retry-sync", store, gameId, phase);
      }}
      onCancel={done}
      closeModal={() => {}}
    />,
  );
}
