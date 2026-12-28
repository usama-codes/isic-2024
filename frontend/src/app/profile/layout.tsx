import { privateMetadata } from "@/lib/seo";

export const metadata = privateMetadata("/profile", "Your profile");

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
