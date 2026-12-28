import next from "eslint-config-next/core-web-vitals";
import typescript from "eslint-config-next/typescript";

const config = [{ ignores: [".next/**", "next-env.d.ts", "public/try/**"] }, ...next, ...typescript];
export default config;
