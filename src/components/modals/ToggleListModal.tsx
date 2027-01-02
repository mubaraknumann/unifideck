/**
 * ToggleListModal — pick any number of items from a list of switches.
 *
 * The one picker behind every "which of these to install" question: Xbox PC
 * DLC (`DlcSelectModal`, with sizes and a running total) and the optional
 * components of an Epic Selective Downloads title
 * (`services/store/component-flow.tsx`, names only).
 *
 * Pure presentational: the caller saves the choice. `onConfirm` gets the
 * ticked keys in list order.
 */
import { FC, ReactNode, useState } from "react";
import { ConfirmModal, Focusable, ToggleField } from "@decky/ui";
import { useTranslation } from "react-i18next";

export interface ToggleListItem {
  key: string;
  label: string;
  /** Second line under the label (a size, a state). */
  description?: string;
}

interface Props {
  title: string;
  description: string;
  okText: string;
  items: ToggleListItem[];
  /** Keys ticked when the modal opens. */
  initial: Iterable<string>;
  /** Shown under the list, recomputed as switches change (a total). */
  footer?: (ticked: ReadonlySet<string>) => ReactNode;
  onConfirm: (selected: string[]) => void;
  closeModal?: () => void;
}

export const ToggleListModal: FC<Props> = ({
  title,
  description,
  okText,
  items,
  initial,
  footer,
  onConfirm,
  closeModal,
}) => {
  const { t } = useTranslation();
  const [ticked, setTicked] = useState<Set<string>>(() => new Set(initial));
  const toggle = (key: string, on: boolean) =>
    setTicked((prev) => {
      const next = new Set(prev);
      if (on) next.add(key);
      else next.delete(key);
      return next;
    });
  return (
    <ConfirmModal
      strTitle={title}
      strDescription={description}
      strOKButtonText={okText}
      strCancelButtonText={t("common.cancel")}
      onOK={() => {
        onConfirm(items.map((i) => i.key).filter((key) => ticked.has(key)));
        closeModal?.();
      }}
      onCancel={closeModal}
      bHideCloseIcon={false}
    >
      <Focusable style={{ maxHeight: "50vh", overflowY: "auto" }}>
        {items.map((item) => (
          <ToggleField
            key={item.key}
            label={item.label}
            description={item.description}
            checked={ticked.has(item.key)}
            onChange={(on: boolean) => toggle(item.key, on)}
          />
        ))}
      </Focusable>
      {footer && (
        <div style={{ marginTop: 12, fontSize: 13, opacity: 0.8 }}>
          {footer(ticked)}
        </div>
      )}
    </ConfirmModal>
  );
};
