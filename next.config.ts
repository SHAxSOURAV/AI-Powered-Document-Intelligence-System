import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  agentRules: false,
  experimental: {
    agentUpgrade: false,
  },
};

export default nextConfig;
