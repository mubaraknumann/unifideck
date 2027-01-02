/**
 * The Unifideck logo in one colour, for places that show icons: it takes the
 * text colour, so it follows Steam's focused and dimmed states. The coloured
 * originals are in `assets/logo/`; the shape is the same. The margin in the
 * `viewBox` makes it as large as Steam's own icons beside it.
 */
import { FC } from "react";

export const UnifideckIcon: FC = () => (
  <svg
    aria-hidden="true"
    viewBox="4 4 192 192"
    width="1em"
    height="1em"
    fill="currentColor"
  >
    <path d="M34 18H72V57A48 48 0 1 0 128 57V18H166a14 14 0 0 1 14 14V102a80 80 0 0 1-160 0V32a14 14 0 0 1 14-14Z" />
    <circle cx="100" cy="96" r="36" />
  </svg>
);
