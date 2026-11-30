import process from "node:process";

const DEFAULT_CHRONOMIND_API_URL = "https://chronomind-backend.onrender.com";

export function getServerConfig() {
  const rawApiUrl = process.env.CHRONOMIND_API_URL?.trim() || DEFAULT_CHRONOMIND_API_URL;
  return {
    nodeEnv: process.env.NODE_ENV,
    chronomindApiUrl: rawApiUrl.replace(/\/+$/, ""),
  };
}
