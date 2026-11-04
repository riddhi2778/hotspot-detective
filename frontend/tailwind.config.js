/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        page: "#F7F6F3",
        surface: "#FFFFFF",
        primary: "#16181D",
        secondary: "#5B6068",
        tertiary: "#8A8F98",
        border: "#E4E2DC",
        rowHover: "#F1EFEA",
        amber: {
          accent: "#B54708",
          50: "#FDF0C8",
          200: "#F8C95C",
          500: "#EE8F2A",
          700: "#C4521A",
          900: "#7A2410",
        },
      },
      borderRadius: {
        DEFAULT: "6px",
      },
      fontFamily: {
        sans: ["Inter", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Monaco", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
