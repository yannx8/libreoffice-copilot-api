import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';

// strictPort: the API only accepts requests from port 5173 (CORS_ORIGINS).
export default defineConfig({plugins: [react()], server: {port: 5173, strictPort: true}});
