import nextCoreWebVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

const eslintConfig = [
  ...nextCoreWebVitals,
  ...nextTypescript,
  {
    // eslint-plugin-react-hooks 7 (eslint-config-next 16) adds these as errors.
    rules: {
      "react-hooks/set-state-in-effect": "warn",
      "react-hooks/static-components": "warn",
    },
  },
  {
    ignores: [".source/**", "node_modules/**", ".next/**", "out/**", ".cloudflare/**", "build/**", "next-env.d.ts"],
  },
];

export default eslintConfig;
