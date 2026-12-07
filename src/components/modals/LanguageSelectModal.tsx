/**
 * LanguageSelectModal — language picker for multi-language
 * installs.
 *
 * Games can ship their languages as separate downloads. When the
 * backend's `get_gog_game_languages` (GOG) or
 * `get_install_languages` (Epic Selective Downloads titles, EA
 * builds) returns more than one option, the install flow defers to this
 * modal so the user picks before the download is queued. With one
 * language available the modal is skipped entirely (queued with
 * the default).
 *
 * Store-neutral by design: it takes an option list and hands back
 * the picked value verbatim, so a new store only has to report its
 * languages. Epic passes `labels` since its SDL configs carry their
 * own display names.
 *
 * Pure presentational : the actual install RPC is the caller's
 * responsibility — this component only collects the choice.
 */
import { FC, useState } from "react";
import { ConfirmModal, Dropdown, DropdownOption } from "@decky/ui";
import { useTranslation } from "react-i18next";
import i18n from "i18next";
import { pickDefaultLanguage } from "../../lib/i18n/pick-default-language";
import { UI } from "../../lib/ui-colors";

/**
 * Display label for a bare locale code (what GOG reports): the language's
 * own name, then its name in the UI language when that differs, e.g.
 * "Deutsch (German)" for an English UI, "Deutsch (allemand)" for a French
 * one. The gloss used to be English in every UI language. Falls back to the
 * raw code when the runtime does not know it. Stores that ship their own
 * labels pass them via `labels` instead.
 */
export function languageLabel(code: string, uiLanguage: string): string {
  // The region only matters where it changes the written language
  // (Simplified/Traditional Chinese, Brazilian Portuguese); elsewhere it
  // made "Deutsch (Deutschland)".
  const SCRIPT: Record<string, string> = {
    "zh-CN": "zh-Hans",
    "zh-TW": "zh-Hant",
  };
  const base = code.split("-")[0];
  const id = SCRIPT[code] ?? (base === "zh" || code === "pt-BR" ? code : base);
  const capital = (name: string, locale: string): string =>
    name.charAt(0).toLocaleUpperCase(locale) + name.slice(1);
  try {
    const own = new Intl.DisplayNames([id], { type: "language" }).of(id);
    const inUi = new Intl.DisplayNames([uiLanguage], { type: "language" }).of(
      id,
    );
    if (!own) return inUi ?? code;
    const ownLabel = capital(own, id);
    if (!inUi || inUi === own) return ownLabel;
    const gloss = capital(inUi, uiLanguage);
    // A gloss that already has parentheses ("Portugiesisch (Brasilien)")
    // is set off with a dot instead of nesting them.
    return gloss.includes("(")
      ? `${ownLabel} · ${gloss}`
      : `${ownLabel} (${gloss})`;
  } catch {
    return code;
  }
}

interface Props {
  gameTitle: string;
  languages: string[];
  onConfirm: (language: string) => void;
  closeModal?: () => void;
  /** Locale tag to pre-select if the game offers it. Defaults to
   *  the active UI language (which reflects the "auto" preference
   *  resolved to the system language). */
  preferredTag?: string;
  /** Per-option display names, consulted ahead of {@link languageLabel}.
   *  Epic's SDL configs ship their own labels (e.g. `zh-Hans` →
   *  "中文 (简体中文）"), which beat guessing from the raw tag. */
  labels?: Record<string, string>;
}

/**
 * Single-select dropdown of the offered language options. Confirm =
 * close + invoke `onConfirm(language)` so the parent can call
 * `install_game(..., { language })`.
 */
export const LanguageSelectModal: FC<Props> = ({
  gameTitle,
  languages,
  onConfirm,
  closeModal,
  preferredTag = i18n.language,
  labels,
}) => {
  const { t } = useTranslation();
  const safeLanguages = languages.length > 0 ? languages : ["en-US"];
  const [selected, setSelected] = useState<string>(() =>
    pickDefaultLanguage(safeLanguages, preferredTag),
  );

  const options: DropdownOption[] = safeLanguages.map((lang) => ({
    data: lang,
    label: labels?.[lang] ?? languageLabel(lang, i18n.language),
  }));

  return (
    <ConfirmModal
      strTitle={t("installLanguageModal.title")}
      strDescription={t("installLanguageModal.description", {
        title: gameTitle,
      })}
      strOKButtonText={t("installLanguageModal.install")}
      strCancelButtonText={t("common.cancel")}
      onOK={() => {
        onConfirm(selected);
        closeModal?.();
      }}
      onCancel={closeModal}
      bHideCloseIcon={false}
    >
      <div
        style={{
          padding: 12,
          background: "rgba(0, 0, 0, 0.2)",
          borderRadius: 8,
        }}
      >
        <label
          style={{
            display: "block",
            marginBottom: 8,
            color: UI.white,
            fontSize: 14,
          }}
        >
          {t("installLanguageModal.label")}
        </label>
        <Dropdown
          rgOptions={options}
          selectedOption={selected}
          onChange={(opt: DropdownOption) => setSelected(opt.data as string)}
        />
      </div>
    </ConfirmModal>
  );
};
