/**
 * StatusRow — the one "loading" and "couldn't load, retry" row for QAM
 * sections.
 *
 * Sections used to `return null` while loading and after a failed fetch,
 * so the user saw an empty header (or an empty tab) with nothing to focus
 * and no way to recover. Every QAM section with a remote read renders this
 * instead. Renders inside the caller's PanelSection.
 */
import { FC } from "react";
import { ButtonItem, Field, Spinner } from "@decky/ui";
import { PanelSectionRow } from "./QamSection";
import { useTranslation } from "react-i18next";

interface LoadingProps {
  kind: "loading";
  /** Defaults to "Loading…". */
  label?: string;
}

interface ErrorProps {
  kind: "error";
  /** One short clause saying what could not be read. */
  label: string;
  onRetry: () => void;
}

export const StatusRow: FC<LoadingProps | ErrorProps> = (props) => {
  const { t } = useTranslation();
  if (props.kind === "loading") {
    return (
      <PanelSectionRow>
        <Field
          label={props.label ?? t("common.loading")}
          icon={<Spinner style={{ width: 16, height: 16 }} />}
          bottomSeparator="none"
        />
      </PanelSectionRow>
    );
  }
  return (
    <>
      <PanelSectionRow>
        <Field label={props.label} bottomSeparator="none" />
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={props.onRetry}>
          {t("common.retry")}
        </ButtonItem>
      </PanelSectionRow>
    </>
  );
};
