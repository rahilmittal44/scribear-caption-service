import { useEffect, useRef, useState } from "react";

import { Icon } from "./Icon";

const NOTICE_MS = 2_000;

type Copy = "idle" | "copied" | "failed";

const ANNOUNCEMENT: Record<Copy, string> = {
  idle: "",
  copied: "Tracking link copied to the clipboard.",
  failed: "Couldn’t copy the link. It is selected, so you can copy it yourself.",
};

async function copyText(
  text: string,
  fallbackInput: HTMLInputElement | null,
  button: HTMLButtonElement | null,
): Promise<boolean> {
  try {
    // The Clipboard API exists only on HTTPS and localhost.
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Selecting the field lets the older command copy it, or the user if that fails too.
    fallbackInput?.select();
    let copied = false;
    try {
      copied = document.execCommand("copy");
    } catch {
      // No copy method works here. The field stays selected for the user.
    }
    // Selecting moved focus to the field. After a successful copy it belongs on the button.
    if (copied) button?.focus();
    return copied;
  }
}

export function TrackingLinkCard({ url }: { url: string }) {
  const [copy, setCopy] = useState<Copy>("idle");
  const input = useRef<HTMLInputElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const onCopy = async () => {
    const copied = await copyText(url, input.current, button.current);
    window.clearTimeout(timer.current);
    setCopy(copied ? "copied" : "failed");
    if (copied) timer.current = window.setTimeout(() => setCopy("idle"), NOTICE_MS);
  };

  const copied = copy === "copied";
  return (
    <section className="card link-card" aria-labelledby="h-link">
      <h2 id="h-link" className="link-card-title">
        <Icon name="link" />
        Save your tracking link
      </h2>
      <p className="link-card-body">
        This link is the only way to get back to this job from another device or browser. Anyone
        with the link can view the job.
      </p>
      <div className="link-card-row">
        <label htmlFor="track-url" className="visually-hidden">
          Tracking link
        </label>
        <input id="track-url" ref={input} className="link-card-input" readOnly value={url} />
        <button
          ref={button}
          type="button"
          className={copied ? "button button-outline button-copied" : "button button-outline"}
          onClick={() => void onCopy()}
        >
          <Icon name={copied ? "check" : "copy"} />
          {copied ? "Link copied" : "Copy tracking link"}
        </button>
      </div>
      <p className={copy === "failed" ? "hint" : "visually-hidden"} role="status">
        {ANNOUNCEMENT[copy]}
      </p>
    </section>
  );
}
