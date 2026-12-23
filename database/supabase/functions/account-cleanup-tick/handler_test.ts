import assert from "node:assert/strict";
import { canonicalTick, createTickHandler } from "./handler.ts";

const REF = "a".repeat(20);
const DENIED = "b".repeat(20);
const KEY = "sb_secret_syntheticGatewayTest";
const SECRET = "23".repeat(32);
const EDGE_URL = `https://${REF}.supabase.co/functions/v1/account-cleanup-tick`;
const NOW = 1797926400000;
const NONCE = "7ede71e7-dd15-49fc-88c3-82ea09fd9121";
const LEASE = "9b51d909-0c0c-4629-b127-e49af61885f5";
const JOB = "3edeb4f1-24bf-4dbf-8f72-00926f97a9d6";
const OWNER = "adc684fd-7503-4d20-925c-92647ae63fff";
const OTHER = "adc684fd-7503-4d20-925c-92647ae63ffe";
const NIL = "00000000-0000-0000-0000-000000000000";
const PATH = `${OWNER}/78234fb8-2f71-4367-9314-b2a7aa947f7e/bfa6aac2-126a-4c14-8953-51284ea61c40/ea6a1bd0-39ed-4ff7-b031-3290d1ef515f.pdf`;
const BUCKET = "smartcampus-documents";
const ALLOW = {
  SUPABASE_URL: `https://${REF}.supabase.co`,
  SMARTCAMPUS_ACCOUNT_CLEANUP_EDGE_ENABLED: "1",
  SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF: REF,
  SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF: DENIED,
  SMARTCAMPUS_ACCOUNT_CLEANUP_EDGE_API_KEY: KEY,
  SMARTCAMPUS_ACCOUNT_CLEANUP_TICK_SECRET_HEX: SECRET,
};

async function signed({
  now = NOW, ref = REF, nonce = NONCE, secret = SECRET, body = "{}",
}: { now?: number; ref?: string; nonce?: string; secret?: string; body?: string } = {}): Promise<Request> {
  const raw = Uint8Array.from(secret.match(/../g)!.map((value) => Number.parseInt(value, 16)));
  const key = await crypto.subtle.importKey("raw", raw, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sec = String(Math.floor(now / 1000));
  const binary = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(canonicalTick(ref, sec, nonce)));
  const signature = [...new Uint8Array(binary)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return new Request(EDGE_URL, { method: "POST", headers: {
    "X-SC-Tick-Timestamp": sec, "X-SC-Tick-Nonce": nonce, "X-SC-Tick-Signature": signature,
  }, body });
}

type Call = { path: string; method: string | undefined; data: unknown; headers: Headers };
type Config = {
  env?: Partial<typeof ALLOW>;
  claim?: boolean; empty?: boolean; replayGuard?: boolean; job?: Record<string, unknown>;
  storageVerifications?: boolean[]; scrub?: boolean; authStatus?: number;
  authCode?: string; probeCode?: string; heartbeat?: boolean; oversize?: boolean; redirect?: boolean;
};

function fixture({
  env = {}, claim = true, empty = false, replayGuard, job = {},
  storageVerifications = [true], scrub = true, authStatus = 200,
  authCode = "user_not_found", probeCode = "user_not_found",
  heartbeat = true, oversize, redirect,
}: Config = {}) {
  const calls: Call[] = [];
  const seen = new Set<string>();
  const reply = (body: unknown, code = 200) => new Response(JSON.stringify(body), {
    status: code, headers: { "Content-Type": "application/json" },
  });
  const fetcher: typeof fetch = async (input, init) => {
    const url = new URL(String(input));
    const h = new Headers(init?.headers);
    const data = init?.body === undefined ? null : JSON.parse(String(init.body));
    calls.push({ path: url.pathname, method: init?.method, data, headers: h });
    assert.equal(url.origin, ALLOW.SUPABASE_URL);
    assert.equal(init?.redirect, "error");
    assert.ok(init?.signal);
    assert.equal(h.get("apikey"), KEY);
    assert.equal(h.get("Authorization"), null);
    assert.equal(h.get("X-SC-Tick-Signature"), null);
    assert.ok(!JSON.stringify(data).includes(SECRET));
    const action = url.pathname.replace("/rest/v1/rpc/", "");
    switch (action) {
      case "claim_account_cleanup_edge_tick":
        if (oversize) return new Response("x".repeat(262145), { status: 200 });
        if (redirect) return new Response(null, { status: 302, headers: { Location: "https://unexpected.example/" } });
        if (replayGuard && seen.has(data.p_nonce)) return reply(false);
        seen.add(data.p_nonce);
        return reply(claim);
      case `/auth/v1/admin/users/${NIL}`: return reply({ error_code: probeCode }, 404);
      case "list_account_cleanup_jobs": return reply(empty ? [] : [{ job_id: JOB }]);
      case "claim_cleanup": return reply([{ job_id: JOB, target_type: "account", state: "claimed",
        lease_token: LEASE, owner_key: OWNER, target_id: OWNER, objects: [], ...job }]);
      case "verify_cleanup_storage": return reply(storageVerifications.shift());
      case `/storage/v1/object/${BUCKET}`: return reply([]);
      case "scrub_account_cleanup_reports": return reply(scrub);
      case `/auth/v1/admin/users/${OWNER}`:
        if (authStatus === 204) return new Response(null, { status: 204 });
        return reply(authStatus === 200 ? {} : { error_code: authCode, message: KEY }, authStatus);
      case "complete_cleanup": return reply("completed");
      case "fail_cleanup": return new Response(null, { status: 204 });
      case "record_account_cleanup_worker_ready": return reply(heartbeat);
      default: assert.fail("unexpected provider call " + action);
    }
  };
  const handler = createTickHandler({ ...ALLOW, ...env }, { fetch: fetcher, now: () => NOW, randomUUID: () => LEASE });
  return { handler, calls, names: () => calls.map((call) => call.path.replace("/rest/v1/rpc/", "")) };
}

Deno.test("Default disabled, wrong project, malformed service key, and pin to production never reach network", async () => {
  for (const env of [
    { SMARTCAMPUS_ACCOUNT_CLEANUP_EDGE_ENABLED: "" },
    { SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF: REF },
    { SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF: "" },
    { SUPABASE_URL: "https://mismatch.supabase.co" },
    { SMARTCAMPUS_ACCOUNT_CLEANUP_EDGE_API_KEY: "sb_publishable_not_privileged" },
  ]) {
    const h = fixture({ env });
    assert.equal((await h.handler(await signed())).status, 404);
    assert.deepEqual(h.names(), []);
  }
});

Deno.test("Unsigned, cross-project, wrong-signer, stale, future, and malformed nonce refused without egress", async () => {
  const h = fixture();
  for (const request of [
    new Request(EDGE_URL, { method: "POST" }), await signed({ ref: DENIED }),
    await signed({ secret: "42".repeat(32) }), await signed({ now: NOW - 91000 }),
    await signed({ now: NOW + 6000 }), await signed({ nonce: NIL }),
  ]) assert.equal((await h.handler(request)).status, 401);
  assert.deepEqual(h.names(), []);
});

Deno.test("GET and query-string callers rejected before egress", async () => {
  const h = fixture();
  assert.equal((await h.handler(new Request(EDGE_URL))).status, 405);
  const post = await signed();
  assert.equal((await h.handler(new Request(EDGE_URL + "?owner=anything", {
    method: "POST", headers: post.headers,
  }))).status, 405);
  assert.deepEqual(h.names(), []);
});

Deno.test("Durable claim rejection or replay never reaches work RPCs", async () => {
  const denied = fixture({ claim: false });
  assert.equal((await denied.handler(await signed())).status, 409);
  assert.deepEqual(denied.names(), ["claim_account_cleanup_edge_tick"]);
  const h = fixture({ empty: true, replayGuard: true });
  assert.equal((await h.handler(await signed())).status, 200);
  assert.equal((await h.handler(await signed())).status, 409);
  assert.equal(h.names().filter((n) => n === "list_account_cleanup_jobs").length, 1);
});

Deno.test("One ordinary text-only job completes in order, ignoring caller-supplied selections", async () => {
  const h = fixture();
  const response = await h.handler(await signed({ body: JSON.stringify({ target_id: OTHER, job_id: OTHER }) }));
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { completed: 1, ready: true });
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(h.names(), [
    "claim_account_cleanup_edge_tick", `/auth/v1/admin/users/${NIL}`, "list_account_cleanup_jobs",
    "claim_cleanup", "verify_cleanup_storage", "scrub_account_cleanup_reports",
    `/auth/v1/admin/users/${OWNER}`, "complete_cleanup", "record_account_cleanup_worker_ready",
  ]);
  assert.deepEqual(h.calls[0].data, { p_preview_ref: REF, p_nonce: NONCE, p_issued_at: NOW / 1000 });
  assert.deepEqual(h.calls[2].data, { p_limit: 1 });
  assert.deepEqual(h.calls[3].data, { p_job_id: JOB, p_lease_token: LEASE, p_lease_seconds: 120 });
  for (const i of [4, 5, 7]) assert.deepEqual(h.calls[i].data, { p_job_id: JOB, p_lease_token: LEASE });
  assert.deepEqual(h.calls[6].data, { should_soft_delete: false });
  assert.equal(h.calls[6].method, "DELETE");
});

Deno.test("Storage removes exact owned keys only and checks actual absence again", async () => {
  const h = fixture({ storageVerifications: [false, true], job: {
    objects: [{ bucket_id: BUCKET, object_key: PATH }],
  } });
  assert.equal((await h.handler(await signed())).status, 200);
  const remove = h.calls.find((call) => call.path === `/storage/v1/object/${BUCKET}`)!;
  assert.deepEqual(remove.data, { prefixes: [PATH] });
  assert.equal(remove.method, "DELETE");
  assert.equal(h.names().filter((n) => n === "verify_cleanup_storage").length, 2);
});

Deno.test("Wrong lease or kind, foreign target and foreign Storage key never reach erasure", async () => {
  for (const job of [
    { lease_token: NONCE }, { target_type: "document" }, { target_id: OTHER },
    { objects: [{ bucket_id: BUCKET, object_key: PATH.replace(OWNER, OTHER) }] },
  ]) {
    const h = fixture({ job });
    assert.equal((await h.handler(await signed())).status, 503);
    assert.equal(h.calls.some((c) => c.method === "DELETE"), false);
    assert.equal(h.names().includes("complete_cleanup"), false);
    assert.equal(h.names().includes("record_account_cleanup_worker_ready"), false);
  }
});

Deno.test("Unverified Storage or report scrub stops before Auth, marks job retryable", async () => {
  for (const h of [fixture({ storageVerifications: [false] }), fixture({ scrub: false })]) {
    assert.equal((await h.handler(await signed())).status, 503);
    assert.equal(h.calls.some((c) => c.method === "DELETE"), false);
    assert.equal(h.names().includes("complete_cleanup"), false);
    assert.equal(h.names().at(-1), "fail_cleanup");
  }
});

Deno.test("Managed Auth typed idempotent absence is accepted; generic 404 and 503 are not", async () => {
  const alreadyGone = fixture({ authStatus: 404 });
  assert.equal((await alreadyGone.handler(await signed())).status, 200);
  for (const h of [fixture({ authStatus: 404, authCode: "generic_not_found" }), fixture({ authStatus: 503 })]) {
    const result = await h.handler(await signed());
    assert.equal(result.status, 503);
    assert.equal(await result.text(), "");
    assert.ok(!h.names().includes("complete_cleanup"));
    assert.ok(!h.names().includes("record_account_cleanup_worker_ready"));
    assert.equal(h.names().at(-1), "fail_cleanup");
  }
});

Deno.test("Wrong admin probe and unarmed DB readiness cannot report success", async () => {
  const probe = fixture({ probeCode: "invalid_jwt" });
  assert.equal((await probe.handler(await signed())).status, 503);
  assert.ok(!probe.names().includes("list_account_cleanup_jobs"));
  const unarmed = fixture({ empty: true, heartbeat: false });
  assert.equal((await unarmed.handler(await signed())).status, 503);
});

Deno.test("Oversize or redirect from upstream is refused without leaking details", async () => {
  for (const h of [fixture({ oversize: true }), fixture({ redirect: true })]) {
    const response = await h.handler(await signed());
    assert.equal(response.status, 503);
    assert.deepEqual(h.names(), ["claim_account_cleanup_edge_tick"]);
    assert.equal(await response.text(), "");
  }
});
