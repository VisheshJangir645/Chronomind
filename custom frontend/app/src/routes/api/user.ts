import { createFileRoute } from "@tanstack/react-router";

export const Route = createFileRoute("/api/user")({
  server: {
    handlers: {
      GET: async () => {
        try {
          const upstream = await fetch("https://fnf.internal/user");
          if (upstream.status >= 500) {
            return Response.json(null, {
              status: 200,
              headers: { "cache-control": "no-store" },
            });
          }
          const body = await upstream.text();
          return new Response(body, {
            status: upstream.status,
            headers: {
              "content-type": upstream.headers.get("content-type") ?? "application/json",
              "cache-control": "no-store",
            },
          });
        } catch {
          return Response.json(null, {
            status: 200,
            headers: { "cache-control": "no-store" },
          });
        }
      },
    },
  },
});
