import { useId, useState } from "react";

export default function HelpTip({ label, text }) {
  const [open, setOpen] = useState(false);
  const id = useId();

  return (
    <span className={`help-tip ${open ? "is-open" : ""}`}>
      <button
        type="button"
        className="help-tip-trigger"
        aria-label={`Ayuda sobre ${label}`}
        aria-describedby={id}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((prev) => !prev)}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            setOpen(false);
            event.currentTarget.blur();
          }
        }}
      >
        <span aria-hidden="true">?</span>
      </button>
      <span id={id} role="tooltip" className="help-tip-content">
        {text}
      </span>
    </span>
  );
}
