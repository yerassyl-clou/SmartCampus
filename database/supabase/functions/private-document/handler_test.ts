import { download } from "./handler.ts";

const owner = crypto.randomUUID();
const key =
  [owner, crypto.randomUUID(), crypto.randomUUID(), crypto.randomUUID()].join(
    "/",
  ) + ".pdf";

function check(ok: boolean) {
  if (!ok) throw new Error("unexpected delivery behavior");
}

function request(path = key) {
  return new Request("https://fixture.invalid", {
    method: "POST",
    headers: {
      authorization: "Bearer fixture",
      "content-length": String(path.length),
    },
    body: path,
  });
}

Deno.test("rejects noncanonical and foreign keys without fetching the object", async () => {
  const original = globalThis.fetch;
  let count = 0;
  try {
    globalThis.fetch = () => {
      count++;
      return Promise.resolve(Response.json({ id: crypto.randomUUID() }));
    };
    check((await download(request(key.replace("/", "?")))).status === 400);
    check((await download(request())).status === 403);
    check(count === 1);
  } finally {
    globalThis.fetch = original;
  }
});

Deno.test("rechecks the caller even if Storage has already returned the file", async () => {
  const original = globalThis.fetch;
  let permitted = true;
  let changeWhileReading = false;
  let reads = 0;
  let checks = 0;
  try {
    globalThis.fetch = (url, options) => {
      const auth = new Headers(options?.headers).get("authorization");
      if (String(url).endsWith("/auth/v1/user")) {
        check(auth === "Bearer fixture");
        return Promise.resolve(Response.json({ id: owner }));
      }
      if (String(url).endsWith("/rpc/can_read_document_upload")) {
        check(auth === "Bearer fixture" && options?.method === "POST");
        const args = JSON.parse(String(options?.body));
        check(
          args.p_bucket_id === "smartcampus-documents" &&
            args.p_object_key === key,
        );
        checks++;
        return Promise.resolve(Response.json(permitted));
      }
      check(
        String(url).endsWith(
          "/object/authenticated/smartcampus-documents/" + key,
        ),
      );
      check(auth !== "Bearer fixture");
      reads++;
      if (changeWhileReading) permitted = false;
      return Promise.resolve(
        new Response("fixture", { headers: { ETag: "discard" } }),
      );
    };
    const first = await download(request());
    check(first.status === 200 && await first.text() === "fixture");
    check(
      first.headers.get("cache-control")!.includes("no-store") &&
        !first.headers.has("etag"),
    );
    changeWhileReading = true;
    for (let i = 0; i < 2; i++) {
      const stale = await download(request());
      check(stale.status === 403 && stale.body === null);
      check(stale.headers.get("cache-control")!.includes("no-store"));
    }
    check(reads === 2 && checks === 5);
  } finally {
    globalThis.fetch = original;
  }
});
