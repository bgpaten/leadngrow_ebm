var _a;
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
export default defineConfig({
    plugins: [react()],
    resolve: {
        alias: {
            '@': path.resolve(__dirname, './src'),
        },
    },
    server: {
        port: 5173,
        proxy: {
            // leadngrow-bridge (FastAPI). The browser only ever talks to the bridge.
            '/bridge': {
                // override with BRIDGE_URL=http://127.0.0.1:8091 to point a second dev server at another bridge
                target: (_a = process.env.BRIDGE_URL) !== null && _a !== void 0 ? _a : 'http://127.0.0.1:8090',
                changeOrigin: true,
                ws: true,
            },
        },
    },
});
