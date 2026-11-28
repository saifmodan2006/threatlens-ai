import tseslint from "typescript-eslint";

export default [
  {ignores:[".next/**", "node_modules/**", "test-results/**", "playwright-report/**", "next-env.d.ts"]},
  ...tseslint.configs.recommended,
  {rules:{"@typescript-eslint/no-unused-vars":["error",{argsIgnorePattern:"^_",caughtErrorsIgnorePattern:"^_"}]}},
];
