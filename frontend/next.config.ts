import type { NextConfig } from "next";

const appRelease = process.env.NEXT_PUBLIC_APP_RELEASE ?? "development";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  output: "standalone",
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Cache-Control", value: "no-store, max-age=0, must-revalidate" },
          { key: "X-AQC-Release", value: appRelease },
        ],
      },
    ];
  },
};

export default nextConfig;
