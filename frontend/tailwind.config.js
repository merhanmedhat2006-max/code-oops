/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0f1115",
        panel: "#161922",
        line: "#252a36",
        accent: "#7c5cff",
        accent2: "#ff6b6b",
      },
    },
  },
  plugins: [],
};
