import { privateMetadata } from "@/lib/seo";

export const metadata = privateMetadata("/history", "Your scan history");

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
