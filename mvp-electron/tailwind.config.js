/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        "df-bg": "#1A1A2E",
        "df-bg-2": "#22223A",
        "df-bg-3": "#2A2A44",
        "df-line": "#363656",
        "df-text": "#E6E7EE",
        "df-text-dim": "#9498B3",
        "df-accent": "#0ACDCF",
        "df-accent-dim": "#0A8A8C",
        "df-warn": "#F5A742",
        "df-null": "#7C3550",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Menlo", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
