/**
 * Inactive by default. Authenticates one signed Cron wake, then deals only with
 * an account and Storage keys obtained through the existing database lease.
 * This module exposes no delete-API route and never trusts an account/job ID
 * provided by the caller.
 */

type Env = Record<string, string | undefined>;
type Fetch = typeof fetch;
type JsonMap = Record<string, unknown>;
type Config = { ref: string; origin: string; serviceKey: string; triggerKey: ReturnType<typeof hexBytes> };
type Result = { status: number; body: unknown };
type Lease = { p_job_id: string; p_lease_token: string };
type Runtime = { fetch?: Fetch; now?: () => number; randomUUID?: () => string };

const PROJECT_REF = /^[a-z0-9]{20}$/;
const SECRET_KEY = /^sb_secret_[A-Za-z0-9_.-]{8,200}$/;
const HEX_32 = /^[0-9a-f]{64}$/;
const UUID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const NIL = "00000000-0000-0000-0000-000000000000";
const BUCKET = "smartcampus-documents";
const MAX_BODY = 256 * 1024;
const MAX_OBJECTS = 512;
const LEASE_SECONDS = 120;
const REQUEST_TIMEOUT_MS = 5000;
const TICK_TIMEOUT_MS = 40000;

type Rpc = "claim_account_cleanup_edge_tick" | "list_account_cleanup_jobs" |
  "claim_cleanup" | "verify_cleanup_storage" | "scrub_account_cleanup_reports" |
  "complete_cleanup" | "fail_cleanup" | "record_account_cleanup_worker_ready";

const fixedFailure = () => new Error("cleanup_worker_dependency_unavailable");
const obj = (value: unknown): JsonMap | null =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? value as JsonMap : null;
const validId = (value: unknown): value is string =>
  typeof value === "string" && value !== NIL && UUID.test(value);
const keysExactly = (record: JsonMap, keys: string[]): boolean =>
  Object.keys(record).length === keys.length && keys.every((key) => Object.hasOwn(record, key));

function hexBytes(value: string) {
  const result = new Uint8Array(value.length / 2);
  for (let i = 0; i < result.length; i++) result[i] = Number.parseInt(value.slice(i * 2, i * 2 + 2), 16);
  return result;
}

function config(env: Env): Config | null {
  const preview = env.SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF ?? "";
  const denied = env.SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF ?? "";
  const secret = env.SMARTCAMPUS_ACCOUNT_CLEANUP_EDGE_API_KEY ?? "";
  const trigger = env.SMARTCAMPUS_ACCOUNT_CLEANUP_TICK_SECRET_HEX ?? "";
  const origin = `https://${preview}.supabase.co`;
  if (env.SMARTCAMPUS_ACCOUNT_CLEANUP_EDGE_ENABLED !== "1" ||
    !PROJECT_REF.test(preview) || !PROJECT_REF.test(denied) || preview === denied ||
    env.SUPABASE_URL !== origin || !SECRET_KEY.test(secret) || !HEX_32.test(trigger) ||
    /^0+$/.test(trigger)) return null;
  return { ref: preview, origin, serviceKey: secret, triggerKey: hexBytes(trigger) };
}

export function canonicalTick(ref: string, issuedAt: string, nonce: string): string {
  return `account-cleanup-tick-v1\nPOST\n${ref}\n${issuedAt}\n${nonce}`;
}

async function authenticatedTick(
  request: Request,
  cfg: Config,
  nowMs: number,
): Promise<{ nonce: string; sec: number } | null> {
  const issued = request.headers.get("X-SC-Tick-Timestamp") ?? "";
  const nonce = request.headers.get("X-SC-Tick-Nonce") ?? "";
  const signature = request.headers.get("X-SC-Tick-Signature") ?? "";
  if (!/^[1-9][0-9]{9,10}$/.test(issued) || !UUID4.test(nonce) || !HEX_32.test(signature)) return null;
  const sec = Number(issued);
  const age = Math.floor(nowMs / 1000) - sec;
  if (!Number.isFinite(age) || age > 90 || age < -5) return null;
  const key = await crypto.subtle.importKey("raw", cfg.triggerKey, { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
  const valid = await crypto.subtle.verify("HMAC", key, hexBytes(signature),
    new TextEncoder().encode(canonicalTick(cfg.ref, issued, nonce)));
  return valid ? { nonce, sec } : null;
}

async function jsonBounded(response: Response): Promise<unknown> {
  if (!response.body) return null;
  const reader = response.body.getReader();
  try {
    const chunks: Uint8Array[] = [];
    let length = 0;
    for (;;) {
      const part = await reader.read();
      if (part.done) break;
      length += part.value.byteLength;
      if (length > MAX_BODY) throw fixedFailure();
      chunks.push(part.value);
    }
    if (!length) return null;
    const bytes = new Uint8Array(length);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } finally {
    // Don't block on cancellation of a rejected provider body.
    void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

const ownedKey = (owner: string, value: unknown): value is string => {
  if (typeof value !== "string") return false;
  const parts = value.split("/");
  if (parts.length !== 4 || parts[0] !== owner || !validId(parts[1]) || !validId(parts[2])) return false;
  const match = /^(.+)\.(pdf|docx)$/.exec(parts[3]);
  return !!match && validId(match[1]);
};

class Managed {
  readonly cfg: Config;
  readonly net: Fetch;
  readonly deadline: AbortSignal;

  constructor(cfg: Config, net: Fetch, deadline: AbortSignal) {
    this.cfg = cfg;
    this.net = net;
    this.deadline = deadline;
  }

  async request(method: string, path: string, params?: JsonMap): Promise<Result> {
    const headers: Record<string, string> = {
      "apikey": this.cfg.serviceKey, "Accept": "application/json", "Cache-Control": "no-store",
    };
    if (params !== undefined) headers["Content-Type"] = "application/json";
    try {
      const signal = AbortSignal.any([this.deadline, AbortSignal.timeout(REQUEST_TIMEOUT_MS)]);
      signal.throwIfAborted();
      const response = await this.net(this.cfg.origin + path, {
        method, headers, redirect: "error", signal,
        body: params === undefined ? undefined : JSON.stringify(params),
      });
      const body = (response.status === 200 || response.status === 404)
        ? await jsonBounded(response) : null;
      // A successful 204 or rejected status carries no application data.
      if (response.status !== 200 && response.status !== 404) void response.body?.cancel().catch(() => {});
      return { status: response.status, body };
    } catch {
      throw fixedFailure();
    }
  }

  async rpc(name: Rpc, params: JsonMap): Promise<unknown> {
    const response = await this.request("POST", `/rest/v1/rpc/${name}`, params);
    if (response.status !== 200 && response.status !== 204) throw fixedFailure();
    return response.body;
  }

  async checkAuthAdmin(): Promise<void> {
    // Reserved nil UUID is not a real identity and never authorized for deletion.
    const response = await this.request("GET", `/auth/v1/admin/users/${NIL}`);
    if (response.status !== 404 || obj(response.body)?.error_code !== "user_not_found") throw fixedFailure();
  }

  async eraseAuth(owner: string): Promise<void> {
    if (!validId(owner)) throw fixedFailure();
    const response = await this.request("DELETE", `/auth/v1/admin/users/${owner}`, { should_soft_delete: false });
    if (response.status === 200 || response.status === 204 ||
      (response.status === 404 && obj(response.body)?.error_code === "user_not_found")) return;
    throw fixedFailure();
  }

  async removeStorage(owner: string, paths: string[]): Promise<void> {
    if (!paths.length || paths.some((key) => !ownedKey(owner, key))) throw fixedFailure();
    const response = await this.request("DELETE", `/storage/v1/object/${BUCKET}`, { prefixes: paths });
    if (response.status !== 200 && response.status !== 204) throw fixedFailure();
  }
}

async function runOneJob(service: Managed, jobId: string, createUuid: () => string): Promise<void> {
  const lease: Lease = { p_job_id: jobId, p_lease_token: createUuid() };
  if (!UUID4.test(lease.p_lease_token)) throw fixedFailure();
  const rows = await service.rpc("claim_cleanup", { ...lease, p_lease_seconds: LEASE_SECONDS });
  const job = Array.isArray(rows) && rows.length === 1 ? obj(rows[0]) : null;
  if (!job || job.job_id !== jobId || job.target_type !== "account") throw fixedFailure();
  if (job.state === "completed") return;
  if (job.state !== "claimed" || job.lease_token !== lease.p_lease_token) throw fixedFailure();
  try {
    const owner = job.owner_key;
    if (!validId(owner) || job.target_id !== owner || !Array.isArray(job.objects) ||
      job.objects.length > MAX_OBJECTS) throw fixedFailure();
    const paths: string[] = [];
    for (const item of job.objects) {
      const row = obj(item);
      if (!row || !keysExactly(row, ["bucket_id", "object_key"]) ||
        row.bucket_id !== BUCKET || !ownedKey(owner, row.object_key)) throw fixedFailure();
      paths.push(row.object_key);
    }

    let stored = await service.rpc("verify_cleanup_storage", lease);
    if (stored === false && paths.length) {
      await service.removeStorage(owner, [...new Set(paths)].sort());
      stored = await service.rpc("verify_cleanup_storage", lease);
    }
    if (stored !== true || await service.rpc("scrub_account_cleanup_reports", lease) !== true) throw fixedFailure();
    await service.eraseAuth(owner);
    if (await service.rpc("complete_cleanup", lease) !== "completed") throw fixedFailure();
  } catch {
    try { await service.rpc("fail_cleanup", { ...lease, p_error_code: "cleanup_edge_worker_failed" }); }
    catch { /* A lost lease expires; no data or user identifiers are emitted. */ }
    throw fixedFailure();
  }
}

function answer(status: number, json?: Record<string, boolean | number>): Response {
  const headers: Record<string, string> = { "Cache-Control": "no-store" };
  if (json) headers["Content-Type"] = "application/json";
  return new Response(json ? JSON.stringify(json) : null, { status, headers });
}

export function createTickHandler(env: Env, runtime: Runtime = {}): (request: Request) => Promise<Response> {
  const cfg = config(env);
  const net = runtime.fetch ?? fetch;
  const now = runtime.now ?? Date.now;
  const random = runtime.randomUUID ?? (() => crypto.randomUUID());
  return async (request) => {
    if (!cfg) return answer(404);
    if (request.method !== "POST" || new URL(request.url).search) return answer(405);
    try {
      const tick = await authenticatedTick(request, cfg, now());
      if (!tick) return answer(401);
      // No request body is consumed: there is no caller-supplied action,
      // profile, job ID or project to route. The signed headers select a tick only.
      const service = new Managed(cfg, net, AbortSignal.timeout(TICK_TIMEOUT_MS));
      if (await service.rpc("claim_account_cleanup_edge_tick", {
        p_preview_ref: cfg.ref, p_nonce: tick.nonce, p_issued_at: tick.sec,
      }) !== true) return answer(409);

      await service.checkAuthAdmin();
      const rows = await service.rpc("list_account_cleanup_jobs", { p_limit: 1 });
      if (!Array.isArray(rows) || rows.length > 1) throw fixedFailure();
      if (rows.length) {
        const row = obj(rows[0]);
        if (!row || !keysExactly(row, ["job_id"]) || !validId(row.job_id)) throw fixedFailure();
        await runOneJob(service, row.job_id, random);
      }
      if (await service.rpc("record_account_cleanup_worker_ready", {}) !== true) return answer(503);
      return answer(200, { completed: rows.length, ready: true });
    } catch {
      return answer(503);
    }
  };
}
