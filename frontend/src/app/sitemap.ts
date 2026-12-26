import type { MetadataRoute } from "next";

const SITE_URL = "https://isic-2024.vercel.app";

// Public pages only: login, profile and history are account pages.
export default function sitemap(): MetadataRoute.Sitemap {
  return ["", "/education", "/doctors"].map((path) => ({
    url: `${SITE_URL}${path}`,
  }));
}
