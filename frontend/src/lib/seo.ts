import type { Metadata } from "next";

export const SITE_URL = "https://isic-2024.vercel.app";
export const SITE_NAME = "Second Look";

/** Search and share tags for one public page. `path` is "/" or starts with a slash. */
export function pageMetadata(path: string, title: string, description: string): Metadata {
  const url = path === "/" ? SITE_URL : `${SITE_URL}${path}`;
  // Next.js replaces openGraph as a whole, so the image is repeated per page.
  const images = [{ url: `${SITE_URL}/opengraph-image`, width: 1200, height: 630, alt: SITE_NAME }];
  return {
    title,
    description,
    alternates: { canonical: url },
    openGraph: { type: "website", siteName: SITE_NAME, locale: "en_US", url, title, description, images },
    twitter: { card: "summary_large_image", title, description, images },
  };
}

/** Account pages: nothing for a search engine to show. */
export function privateMetadata(path: string, title: string): Metadata {
  return {
    title: `${title} | ${SITE_NAME}`,
    // Without its own canonical the page would inherit the home page's.
    alternates: { canonical: `${SITE_URL}${path}` },
    robots: { index: false, follow: true },
  };
}
