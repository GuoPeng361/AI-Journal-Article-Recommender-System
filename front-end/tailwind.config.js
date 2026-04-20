/** @type {import('tailwindcss').Config} */
export default {
  // 指定 Tailwind 扫描哪些文件中的类名
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    extend: {},
  },
  plugins: [],
  // 禁用 Tailwind 的预设字体，避免与 Ant Design 字体冲突
  corePlugins: {
    preflight: false,
  },
}
