export default {
  async fetch(request, env) {
    const incomingUrl = new URL(request.url);

    if (incomingUrl.pathname.startsWith("/api/")) {
      const backendBase = (env.BACKEND_URL || "").replace(/\/+$/, "");
      if (!backendBase) {
        return new Response(
          JSON.stringify({
            detail: "BACKEND_URL environment variable is not set in Cloudflare Worker.",
          }),
          { status: 500, headers: { "Content-Type": "application/json" } }
        );
      }

      const targetUrl = `${backendBase}${incomingUrl.pathname}${incomingUrl.search}`;
      const headers = new Headers(request.headers);
      headers.delete("host");

      const init = {
        method: request.method,
        headers,
        redirect: "manual",
      };

      if (request.method !== "GET" && request.method !== "HEAD") {
        init.body = request.body;
      }

      const response = await fetch(targetUrl, init);
      return new Response(response.body, {
        status: response.status,
        statusText: response.statusText,
        headers: response.headers,
      });
    }

    return env.ASSETS.fetch(request);
  },
};
