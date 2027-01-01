/**
 * The connection to the Unifideck app's host (`py_modules/unifideck_host`).
 *
 * The host hands over its port and token when it starts this UI, and again
 * when it restarts, so nothing here keeps a copy of them.
 */
export interface HostConfig {
  port: number;
  token: string;
  /** Changes with every build of this bundle. */
  build: string;
  /** Decky is running on this device, loaded or about to be. */
  decky: boolean;
  /** Decky also has Unifideck's plugin, which has to step aside first. */
  plugin: boolean;
}

let config: HostConfig | null = null;

export function setHostConfig(next: HostConfig): void {
  config = next;
}

/** POST to the host. Throws its error, or when it does not answer. */
export async function post<T>(path: string, body: unknown): Promise<T> {
  if (!config) throw new Error("no connection to the Unifideck service");
  const reply = await fetch(`http://127.0.0.1:${config.port}${path}`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-unifideck-token": config.token,
    },
    body: JSON.stringify(body),
  });
  const answer = (await reply.json()) as {
    ok: boolean;
    result?: T;
    error?: string;
  };
  if (!answer.ok) throw new Error(answer.error ?? `HTTP ${reply.status}`);
  return answer.result as T;
}
