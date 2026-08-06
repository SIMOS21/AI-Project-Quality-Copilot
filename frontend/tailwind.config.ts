import type { Config } from "tailwindcss";

const withAlpha = (variable: string) => `hsl(var(${variable}) / <alpha-value>)`;

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./hooks/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
    "./types/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        background: withAlpha("--background"),
        foreground: withAlpha("--foreground"),
        surface: withAlpha("--surface"),
        muted: withAlpha("--muted"),
        "muted-foreground": withAlpha("--muted-foreground"),
        border: withAlpha("--border"),
        "border-strong": withAlpha("--border-strong"),
        primary: withAlpha("--primary"),
        "primary-foreground": withAlpha("--primary-foreground"),
        "primary-subtle": withAlpha("--primary-subtle"),
        success: withAlpha("--success"),
        "success-strong": withAlpha("--success-strong"),
        "success-subtle": withAlpha("--success-subtle"),
        warning: withAlpha("--warning"),
        "warning-strong": withAlpha("--warning-strong"),
        "warning-subtle": withAlpha("--warning-subtle"),
        danger: withAlpha("--danger"),
        "danger-strong": withAlpha("--danger-strong"),
        "danger-subtle": withAlpha("--danger-subtle"),
        sidebar: withAlpha("--sidebar"),
        "sidebar-border": withAlpha("--sidebar-border"),
      },
      fontFamily: {
        sans: ["var(--font-sans)"],
        mono: ["var(--font-mono)"],
      },
      boxShadow: {
        card: "0 1px 2px rgb(15 23 42 / 0.025), 0 8px 28px rgb(15 23 42 / 0.035)",
        modal: "0 24px 70px rgb(15 23 42 / 0.20)",
        brand: "0 8px 24px hsl(var(--primary) / 0.28)",
      },
    },
  },
  plugins: [],
};

export default config;
