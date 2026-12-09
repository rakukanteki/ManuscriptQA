import { globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";

const config = [...nextVitals, globalIgnores([".next/**", "out/**", "next-env.d.ts"])];
export default config;
