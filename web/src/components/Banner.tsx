import type { ReactNode } from "react";

import { Icon, type IconName } from "./Icon";

interface BannerProps {
  tone: "warning" | "success" | "error";
  icon: IconName;
  title: string;
  /** "alert" for blocking problems, "status" for good news. */
  role?: "alert" | "status";
  action?: ReactNode;
  children: ReactNode;
}

export function Banner({ tone, icon, title, role, action, children }: BannerProps) {
  return (
    <div className={`banner banner-${tone}${action ? " banner-with-action" : ""}`} role={role}>
      <span className="banner-icon">
        <Icon name={icon} size={22} />
      </span>
      <div className="banner-text">
        <strong>{title}</strong>
        <span>{children}</span>
      </div>
      {action}
    </div>
  );
}
