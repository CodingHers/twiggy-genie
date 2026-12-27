import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev proxy keeps the browser same-origin (cookies/CSRF/CORS trivial);
// production serves the build from the backend origin (DEC-024).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
