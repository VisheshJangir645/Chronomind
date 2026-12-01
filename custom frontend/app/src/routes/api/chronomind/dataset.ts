import { createFileRoute } from "@tanstack/react-router";
import {
  ChronoMindApiError,
  uploadChronoMindDataset,
  uploadChronoMindDatasetStream,
} from "@/lib/chronomind.server";
import { validateUploadRequestHeaders } from "@/lib/upload-request-security";

const MAX_DATASET_BYTES = 10 * 1024 * 1024;
const ALLOWED_EXTENSIONS = new Set(["csv", "tsv", "json", "jsonl"]);

export const Route = createFileRoute("/api/chronomind/dataset")({
  server: {
    handlers: {
      POST: async ({ request }) => {
        try {
          const rejection = validateUploadRequestHeaders(request, MAX_DATASET_BYTES);
          if (rejection != null) {
            return Response.json(
              { ok: false, detail: rejection.message },
              { status: rejection.status },
            );
          }

          const form = await request.formData();
          const file = form.get("file");
          if (!(file instanceof File)) {
            return Response.json(
              { ok: false, detail: "Select a CSV, TSV, JSON, or JSONL dataset file." },
              { status: 400 },
            );
          }

          const ext = file.name.toLowerCase().split(".").pop() ?? "";
          if (!ALLOWED_EXTENSIONS.has(ext)) {
            return Response.json(
              { ok: false, detail: "Supported dataset formats: .csv, .tsv, .json, .jsonl" },
              { status: 415 },
            );
          }

          if (file.size > MAX_DATASET_BYTES) {
            return Response.json(
              { ok: false, detail: "Dataset must be 10 MB or smaller." },
              { status: 413 },
            );
          }

          const url = new URL(request.url);
          const page = Math.max(1, Number(url.searchParams.get("page") ?? "1") || 1);
          const pageSize = Math.min(100, Math.max(1, Number(url.searchParams.get("page_size") ?? "25") || 25));
          const clientIp =
            request.headers.get("cf-connecting-ip")?.trim() ??
            request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ??
            undefined;

          const stream = url.searchParams.get("stream") === "1";
          if (stream) {
            return await uploadChronoMindDatasetStream(form, page, pageSize, clientIp);
          }

          const data = await uploadChronoMindDataset(form, page, pageSize, clientIp);
          return Response.json(data);
        } catch (error) {
          if (error instanceof ChronoMindApiError) {
            return Response.json({ ok: false, detail: error.message }, { status: error.status });
          }
          return Response.json(
            { ok: false, detail: error instanceof Error ? error.message : "Dataset upload failed." },
            { status: 500 },
          );
        }
      },
    },
  },
});
