import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Hide the floating "N" development badge so it does not cover the charts.
  devIndicators: false,
};

export default nextConfig;
