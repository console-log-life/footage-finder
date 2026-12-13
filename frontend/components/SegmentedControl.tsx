"use client";

type Option<T extends string> = {
  value: T;
  label: string;
  /** Shown on hover; the labels are short, so this is where the detail goes. */
  hint?: string;
};

type Props<T extends string> = {
  options: Option<T>[];
  value: T;
  onChange: (value: T) => void;
  /** Describes the group for screen readers, e.g. "View" or "Limit search to". */
  label: string;
  size?: "md" | "sm";
};

/**
 * One row of mutually exclusive buttons, the pressed one highlighted.
 *
 * Used for both the view switch (Search / Call audit) and the library filter
 * (All / Footage / Calls). They look the same because they behave the same, and
 * one component means the two cannot drift apart.
 *
 * role="group" with aria-pressed rather than real radios: these take effect
 * immediately and there is no form to submit, so a radio group would promise
 * semantics that are not there.
 */
export default function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  label,
  size = "md",
}: Props<T>) {
  const padding = size === "sm" ? "px-2.5 py-1 text-xs" : "px-3.5 py-1.5 text-sm";

  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex gap-1 rounded-full border border-edge bg-ink-900 p-1"
    >
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            onClick={() => onChange(option.value)}
            aria-pressed={active}
            title={option.hint}
            data-testid={`segment-${option.value}`}
            className={`rounded-full transition ${padding} ${
              active
                ? "bg-accent-500/15 text-mist-50"
                : "text-mist-400 hover:text-mist-50"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
