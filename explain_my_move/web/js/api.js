// Talks to the local server.

export class ApiError extends Error {
  constructor(message, details = {}) {
    super(message);
    this.engineMissing = Boolean(details.engine_missing);
  }
}

async function send(method, path, body) {
  const options = { method };
  if (method !== "GET") {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body ?? {});
  }
  let reply;
  try {
    reply = await fetch(path, options);
  } catch {
    throw new ApiError("The app has stopped. Start Explain My Move again, then reload this page.");
  }
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw new ApiError(data.error || "Something went wrong.", data);
  return data;
}

export const get = (path) => send("GET", path);
export const post = (path, body) => send("POST", path, body);
export const patch = (path, body) => send("PATCH", path, body);
export const remove = (path) => send("DELETE", path);

const legalMoves = new Map();

// Where every piece can go in a position. Remembered, since players step back
// and forth through the same positions.
export async function legal(fen) {
  if (!legalMoves.has(fen)) {
    if (legalMoves.size > 500) legalMoves.clear();
    legalMoves.set(fen, get(`/api/legal?fen=${encodeURIComponent(fen)}`));
  }
  try {
    return await legalMoves.get(fen);
  } catch (error) {
    legalMoves.delete(fen);
    throw error;
  }
}

// Follows a background job. `onstep` gets each update with only the new items.
export async function follow(jobId, onstep, signal) {
  let seen = 0;
  while (!signal?.aborted) {
    const job = await get(`/api/jobs/${jobId}?start=${seen}`);
    if (signal?.aborted) return null;
    seen += job.items.length;
    onstep(job);
    if (["done", "failed", "cancelled"].includes(job.status)) return job;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  return null;
}
