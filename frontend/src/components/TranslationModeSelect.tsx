import { useId } from "react";
import type { TranslationMode } from "../api/client";
import { TRANSLATION_MODE_LABEL } from "../lib";

export function TranslationModeSelect({ value, onChange, disabled }: {
  value: TranslationMode; onChange: (mode: TranslationMode) => void; disabled?: boolean;
}) {
  const hint = useId();
  return (
    <div>
      <label className="block">
        <span className="mb-1 block text-stone-600">Cách dịch</span>
        <select value={value} disabled={disabled} aria-describedby={hint}
          onChange={(e) => onChange(e.currentTarget.value === "joint" ? "joint" : "separate")}
          className="field w-full">
          <option value="separate">{TRANSLATION_MODE_LABEL.separate}</option>
          <option value="joint">{TRANSLATION_MODE_LABEL.joint}</option>
        </select>
      </label>
      <p id={hint} className="mt-1 text-xs text-stone-500">
        {value === "joint"
          ? "Model đọc cả đoạn để dịch thống nhất, hợp với video ngắn. Câu nào model bỏ sót sẽ được dịch riêng lại."
          : "Mỗi câu dịch riêng, chỉ kèm vài câu ngay trước làm ngữ cảnh."}
      </p>
    </div>
  );
}
