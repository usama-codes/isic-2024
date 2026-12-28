import { ImageResponse } from "next/og";

export const alt = "Second Look, a private AI check for skin spots";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpengraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: 80,
          background: "#FAF8F4",
          color: "#1F2A2A",
        }}
      >
        <div style={{ display: "flex", fontSize: 38 }}>Second Look</div>
        <div style={{ display: "flex", fontSize: 80, lineHeight: 1.1, maxWidth: 980 }}>
          Not sure about a skin spot? Take a second look
        </div>
        <div style={{ display: "flex", fontSize: 32, color: "#5B6666" }}>
          Your photo is checked on your device. Not a medical diagnosis.
        </div>
      </div>
    ),
    size,
  );
}
