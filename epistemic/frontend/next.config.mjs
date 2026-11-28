/** @type {import('next').NextConfig} */
const api = process.env.EPISTEMIC_API_URL || "http://127.0.0.1:8411";
const nextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
  poweredByHeader: false,
};
export default nextConfig;
