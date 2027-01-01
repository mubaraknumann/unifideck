/**
 * The Unifideck app's `@decky/api`: the five things Unifideck uses from it.
 * `rollup.standalone.config.mjs` points the import here.
 */
import { post } from "./host";
import { router, type RoutePatch } from "./router";
import { sendToast, type ToastInput } from "./toasts";

export const call = <_Args extends unknown[], Result>(
  method: string,
  ...args: unknown[]
): Promise<Result> => post<Result>("/rpc", { method, args });

export const definePlugin = <T>(create: T): T => create;

export const routerHook = {
  addPatch: (path: string, patch: RoutePatch) => router().addPatch(path, patch),
  removePatch: (path: string, patch: RoutePatch) =>
    router().removePatch(path, patch),
};

export const toaster = { toast: (input: ToastInput) => sendToast(input) };

export enum FileSelectionType {
  FILE,
  FOLDER,
}

/** Never reached: what needs it is hidden in the Unifideck app. */
export const openFilePicker = (): Promise<never> =>
  Promise.reject(new Error("the Unifideck app has no file picker"));
