/**
 * QAM section and row, drawn with Steam's own Quick Access classes.
 *
 * `@decky/ui`'s `PanelSection` is whatever component the running Decky maps
 * it to. On Steam CL 11299077 Decky v4.0.0-pre1 mapped it to a different
 * Steam section (blue title, no side padding), so the whole panel ran edge
 * to edge (read off the live client 2026-12-05). These render the markup
 * Steam's own QAM uses, with the class names from our class table, so the
 * layout follows Steam alone.
 */
import { FC, ReactNode } from "react";
import { quickAccessControlsClasses } from "../../lib/steam-bridge/steam-modules/named-classes";

interface SectionProps {
  title?: ReactNode;
  children?: ReactNode;
}

export const PanelSection: FC<SectionProps> = ({ title, children }) => {
  const c = quickAccessControlsClasses();
  return (
    <div className={c.PanelSection}>
      {title != null && title !== "" && (
        <div className={c.PanelSectionTitle}>{title}</div>
      )}
      {children}
    </div>
  );
};

export const PanelSectionRow: FC<{ children?: ReactNode }> = ({ children }) => (
  <div className={quickAccessControlsClasses().PanelSectionRow}>{children}</div>
);
