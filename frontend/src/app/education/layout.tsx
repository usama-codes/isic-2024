import { pageMetadata } from "@/lib/seo";

export const metadata = pageMetadata(
  "/education",
  "Skin cancer warning signs and self-exam guide | Second Look",
  "Learn the ABCDE warning signs of melanoma, how to check your own skin step by step, what raises your risk, and when to see a doctor.",
);

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
