import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#FAF7F2",
        ink: "#302A25",
        secondary: "#574C42",
        muted: "#756A60",
        line: "#E8DED3",
        primary: "#A45132",
        "primary-hover": "#8C4028",
        accent: "#28776F",
        warning: "#D97706",
        success: "#059669",
        danger: "#DC2626"
      },
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          '"Segoe UI"',
          "sans-serif"
        ]
      }
    }
  },
  plugins: []
};

export default config;
