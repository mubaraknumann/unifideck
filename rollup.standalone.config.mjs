// The Unifideck app's bundle (`dist-standalone/`): the same `src/`, without
// Decky. `@decky/api` is replaced by `src/standalone/decky-api.ts`, and the
// UI library is bundled instead of read from the running Decky.
import { fileURLToPath } from "node:url";
import commonjs from "@rollup/plugin-commonjs";
import json from "@rollup/plugin-json";
import { nodeResolve } from "@rollup/plugin-node-resolve";
import replace from "@rollup/plugin-replace";
import typescript from "@rollup/plugin-typescript";
import externalGlobals from "rollup-plugin-external-globals";

const here = (path) => fileURLToPath(new URL(path, import.meta.url));

const hostParts = {
  name: "unifideck-host-parts",
  async resolveId(id, importer) {
    if (id === "@decky/api") return here("./src/standalone/decky-api.ts");
    if (id === "@decky/ui") {
      return this.resolve("decky-ui-v5", importer, { skipSelf: true });
    }
    if (/\/platform\/build$/.test(id)) {
      return here("./src/standalone/build.ts");
    }
    if (/\/platform\/HostCleanupRows$/.test(id)) {
      return here("./src/standalone/HostCleanupRows.tsx");
    }
    if (/\/platform\/installer$/.test(id)) {
      return here("./src/standalone/installer.ts");
    }
    return null;
  },
};

// The library looks at `contextType._currentValue` of every Steam module
// export. While Decky runs, that property of Steam's toast component is a
// getter that leaves Steam's React broken. Read plain values only.
const unsafeRead = "m[prop]?.contextType?._currentValue";
let madeSafe = false;
const safeReads = {
  name: "unifideck-safe-reads",
  transform(code, id) {
    if (!/@decky\+?\/?ui|decky-ui-v5/.test(id) || !code.includes(unsafeRead)) {
      return null;
    }
    madeSafe = true;
    const helper =
      "const __plain=(o,k)=>{const d=o&&(typeof o==='object'||typeof o==='function')" +
      "?Object.getOwnPropertyDescriptor(o,k):undefined;return d&&'value' in d?d.value:undefined};\n";
    const safe = "__plain(__plain(m[prop],'contextType'),'_currentValue')";
    return { code: helper + code.replace(unsafeRead, safe), map: null };
  },
  buildEnd(error) {
    if (!error && !madeSafe) {
      this.error("the unsafe read in decky-ui-v5 has moved: check it again");
    }
  },
};

export default {
  input: "src/standalone/boot.ts",
  plugins: [
    hostParts,
    safeReads,
    json(),
    typescript({ outDir: "dist-standalone" }),
    commonjs(),
    nodeResolve({ browser: true }),
    externalGlobals({
      react: "SP_REACT",
      "react/jsx-runtime": "SP_JSX",
      "react-dom": "SP_REACTDOM",
    }),
    replace({
      preventAssignment: true,
      "process.env.NODE_ENV": JSON.stringify("production"),
    }),
  ],
  context: "window",
  external: ["react", "react/jsx-runtime", "react-dom"],
  output: {
    dir: "dist-standalone",
    format: "esm",
    entryFileNames: "boot.js",
    chunkFileNames: "[name]-[hash].js",
  },
  onwarn(warning, warn) {
    if (!["CIRCULAR_DEPENDENCY", "THIS_IS_UNDEFINED"].includes(warning.code)) {
      warn(warning);
    }
  },
};
