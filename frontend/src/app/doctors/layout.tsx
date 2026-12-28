import { pageMetadata } from "@/lib/seo";

export const metadata = pageMetadata(
  "/doctors",
  "Find a dermatologist near you | Second Look",
  "Find dermatologists near you on a map when a skin spot worries you. Listings are for information only and are not a referral or an endorsement.",
);

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
