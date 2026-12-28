import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/seo";


// Public pages only: login, profile and history are account pages.
export default function sitemap(): MetadataRoute.Sitemap {
  return ["", "/education", "/doctors"].map((path) => ({
    url: `${SITE_URL}${path}`,
  }));
}
