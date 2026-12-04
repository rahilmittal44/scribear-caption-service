import type { Step } from "../lib/jobView";
import { Icon } from "./Icon";

export function Stepper({ steps }: { steps: Step[] }) {
  return (
    <ol className="stepper" aria-label="Progress">
      {steps.map((step) => (
        <li
          key={step.label}
          className={`step step-${step.tone}`}
          aria-current={step.current ? "step" : undefined}
        >
          <span className="step-bar" />
          <span className="step-body">
            <Icon name={step.icon} />
            <span className="step-text">
              <span className="step-label">{step.label}</span>
              <span className="step-sub">{step.sub}</span>
            </span>
          </span>
        </li>
      ))}
    </ol>
  );
}
