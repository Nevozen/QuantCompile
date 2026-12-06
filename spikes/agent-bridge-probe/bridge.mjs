// S0-C sidecar probe: a JSON Lines RPC child process supervised by the Python backend.
// Methods: ping, echo, sleep (cancellable), shutdown. Unknown methods return structured errors.
import { createInterface } from "node:readline";

const pending = new Map();
const send = (message) => process.stdout.write(`${JSON.stringify(message)}\n`);

const handlers = {
  ping: () => ({ pong: true, node: process.version, pid: process.pid }),
  echo: (params) => ({ echo: params }),
  sleep: (params, id) =>
    new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id);
        resolve({ slept_ms: params.ms });
      }, params.ms);
      pending.set(id, () => {
        clearTimeout(timer);
        reject({ code: "cancelled", message: `request ${id} cancelled` });
      });
    }),
  cancel: (params) => {
    const cancel = pending.get(params.id);
    pending.delete(params.id);
    if (cancel) cancel();
    return { cancelled: Boolean(cancel) };
  },
  shutdown: () => {
    setImmediate(() => process.exit(0));
    return { stopping: true };
  },
};

createInterface({ input: process.stdin }).on("line", async (line) => {
  let request;
  try {
    request = JSON.parse(line);
  } catch {
    send({ id: null, error: { code: "parse_error", message: "invalid JSON" } });
    return;
  }
  const handler = handlers[request.method];
  if (!handler) {
    send({ id: request.id, error: { code: "unknown_method", message: String(request.method) } });
    return;
  }
  try {
    send({ id: request.id, result: await handler(request.params ?? {}, request.id) });
  } catch (error) {
    send({ id: request.id, error });
  }
});
process.stdin.on("end", () => process.exit(0));
