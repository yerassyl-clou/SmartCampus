// The authenticated caller supplies only the canonical key returned by 003.
// Never accept a URL, bucket, owner claim or upstream headers from the client.
const bucket = "smartcampus-documents";
const uuid = "[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}";
const keyPattern = new RegExp(`^(?:${uuid}/){3}${uuid}\\.(pdf|docx)$`);
const headers = {
  "Cache-Control": "private, no-store, max-age=0",
  "CDN-Cache-Control": "no-store",
  "Vary": "Authorization",
  "X-Content-Type-Options": "nosniff",
};
const deny = (status: number) => new Response(null, { status, headers });

export async function download(req: Request): Promise<Response> {
  if (req.method !== "POST") return deny(405);
  const authorization = req.headers.get("authorization");
  if (!authorization?.startsWith("Bearer ")) return deny(401);
  const size = Number(req.headers.get("content-length"));
  if (size !== 151 && size !== 152) return deny(400);

  try {
    const key = await req.text();
    if (!keyPattern.test(key) || key.length !== size) return deny(400);

    const origin = Deno.env.get("SUPABASE_URL")!;
    const apikey = Deno.env.get("SUPABASE_ANON_KEY")!;
    const options = { redirect: "error", cache: "no-store" } as const;
    const user = await fetch(`${origin}/auth/v1/user`, {
      ...options,
      headers: { apikey, authorization },
    });
    if (user.status !== 200 || (await user.json()).id !== key.split("/")[0]) {
      return deny(403);
    }

    // Always run in the caller's context. The RPC checks this exact intent,
    // document, owner and current consent (plus workspace admission with 005).
    const allowed = async () => {
      const result = await fetch(
        `${origin}/rest/v1/rpc/can_read_document_upload`,
        {
          ...options,
          method: "POST",
          headers: {
            apikey,
            authorization,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ p_bucket_id: bucket, p_object_key: key }),
        },
      );
      return result.status === 200 && (await result.json()) === true;
    };
    if (!await allowed()) return deny(403);

    // The built-in server credential is used only for this fixed Storage request.
    // Neither a reusable URL nor a Storage response header reaches the caller.
    const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
    const file = await fetch(
      `${origin}/storage/v1/object/authenticated/${bucket}/${key}`,
      {
        ...options,
        headers: { apikey: service, authorization: `Bearer ${service}` },
      },
    );
    if (file.status !== 200) return deny(404);
    const bytes = await file.arrayBuffer();
    if (!bytes.byteLength || bytes.byteLength > 10_000_000) return deny(502);
    // A version change during the bounded fetch must also stop delivery.
    if (!await allowed()) return deny(403);
    return new Response(bytes, {
      headers: {
        ...headers,
        "Content-Type": "application/octet-stream",
        "Content-Disposition": "attachment",
      },
    });
  } catch {
    return deny(503);
  }
}
