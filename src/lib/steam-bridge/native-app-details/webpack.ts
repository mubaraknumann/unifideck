/**
 * Find Steam components and CSS-module class maps by SHAPE.
 *
 * Moved to `../steam-modules`, which reads both webpack and Vite builds of
 * Steam. Kept as a re-export so the native App-Details files keep one
 * import path.
 */
export {
  findClassMap,
  findExportInModule,
  getWebpackRequire,
  isClassComponent,
  isForwardRef,
  isMemo,
  REACT_FORWARD_REF,
  REACT_MEMO,
  type ForwardRefObject,
  type MemoObject,
} from "../steam-modules";
