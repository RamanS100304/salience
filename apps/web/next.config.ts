import path from 'node:path';
import { fileURLToPath } from 'node:url';

import type { NextConfig } from 'next';

// fileURLToPath rather than URL.pathname: on Windows the latter yields
// "/C:/Users/…", which is not a path Node can resolve.
const currentDir = path.dirname(fileURLToPath(import.meta.url));

const config: NextConfig = {
  reactStrictMode: true,

  // Fail the production build on a type or lint error. Next's default is to
  // fail only on type errors, which leaves the lint gate enforced in CI but not
  // in the artefact that actually ships.
  typescript: { ignoreBuildErrors: false },
  eslint: { ignoreDuringBuilds: false },

  // The monorepo root, so file tracing resolves workspace packages correctly.
  outputFileTracingRoot: path.join(currentDir, '../../'),

  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'X-Frame-Options', value: 'DENY' },
        ],
      },
    ];
  },
};

export default config;
