/** @type {import('next').NextConfig} */
const isStaticExport = process.env.STATIC_EXPORT === "1";

const nextConfig = isStaticExport
  ? {
      output: "export",
      images: { unoptimized: true },
    }
  : {
      allowedDevOrigins: ["127.0.0.1", "localhost"],
      experimental: {
        proxyTimeout: 300000,
      },
      async rewrites() {
        const backendUrl =
          process.env.BACKEND_INTERNAL_URL ||
          process.env.NEXT_PUBLIC_API_URL ||
          "http://127.0.0.1:8000";
        return [
          {
            source: "/api/:path*",
            destination: `${backendUrl}/api/:path*`,
          },
          {
            source: "/uploads/:path*",
            destination: `${backendUrl}/uploads/:path*`,
          },
        ];
      },
    };

export default nextConfig;
