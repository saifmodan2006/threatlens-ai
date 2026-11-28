import type {NextConfig} from "next";
const target = process.env.LOCAL_API_ORIGIN ?? "http://127.0.0.1:8000";
const config: NextConfig = {
  poweredByHeader: false,
  output: "standalone",
  async rewrites() {
    return [
      {source: "/api/:path*", destination: target + "/api/:path*"},
      {source: "/ws/:path*", destination: target + "/ws/:path*"},
    ];
  },
};
export default config;
