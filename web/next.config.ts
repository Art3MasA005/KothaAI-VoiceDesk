import type { NextConfig } from "next";

const backend = (process.env.BACKEND_URL || "http://127.0.0.1:8010").replace(
  /\/$/,
  "",
);
const config: NextConfig = {
  async rewrites() {
    return [
      { source: "/chat/:path*", destination: `${backend}/chat/:path*` },
      { source: "/api/shop/:path*", destination: `${backend}/shop/v1/:path*` },
      {
        source: "/api/admin/:path*",
        destination: `${backend}/admin/v1/:path*`,
      },
      { source: "/api/voice/:path*", destination: `${backend}/voice/:path*` },
    ];
  },
};
export default config;
