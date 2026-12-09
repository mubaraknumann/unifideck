/**
 * Show a `ToggleListModal` and wait for the pick.
 *
 * Shared by the install flow's pickers (optional components, DLC).
 * Resolves the ticked keys, or `null` when the user cancelled.
 */
import { ComponentProps } from "react";
import { showModal } from "@decky/ui";
import { ToggleListModal } from "../../components/modals/ToggleListModal";

type PickProps = Omit<
  ComponentProps<typeof ToggleListModal>,
  "onConfirm" | "closeModal"
>;

export function pickFromToggleList(props: PickProps): Promise<string[] | null> {
  return new Promise((resolve) => {
    let confirmed = false;
    const handle = showModal(
      <ToggleListModal
        {...props}
        onConfirm={(selected) => {
          confirmed = true;
          resolve(selected);
        }}
        closeModal={() => {
          handle?.Close();
          if (!confirmed) resolve(null);
        }}
      />,
    );
  });
}
