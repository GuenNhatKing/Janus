import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { reactSourceLocator } from "vite-plugin-react-source-locator";

export default defineConfig({
  dev: {
    sourcemap: {
      css: true
    }
  },
  plugins: [
    reactSourceLocator({ includeComponents: true, preprocessorSourceMaps: false }),
    react()
  ]
});