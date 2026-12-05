// Cloudflare Pages Function: proxies all /api/* requests to your Render backend.
// Set BACKEND_URL in Cloudflare Pages -> Settings -> Environment Variables
// Example: BACKEND_URL = https://sanctionsguard-api.onrender.com
export async function onRequest(context) {
  const backendBase = (context.env.BACKEND_URL || "").replace(/\/+$/, "");
  if (!backendBase) {
    return new Response(
      JSON.stringify({
        detail: "BACKEND_URL environment variable is not set in Cloudflare Pages.",
      }),
      { status: 500, headers: { "Content-Type": "application/json" } }
    );
  }

  const incomingUrl = new URL(context.request.url);
  const targetUrl = `${backendBase}${incomingUrl.pathname}${incomingUrl.search}`;

  const headers = new Headers(context.request.headers);
  headers.delete("host");

  const init = {
    method: context.request.method,
    headers,
    redirect: "manual",
  };

  if (context.request.method !== "GET" && context.request.method !== "HEAD") {
    init.body = context.request.body;
  }

  const response = await fetch(targetUrl, init);
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: response.headers,
  });
}
