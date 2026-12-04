import { Link } from "react-router";
import type { Theme } from "../lib/theme";
import { Icon } from "./Icon";

export function Header({ theme, onToggleTheme }: { theme: Theme; onToggleTheme: () => void }) {
  const isDark = theme === "dark";
  return (
    <header className="site-header">
      <div className="site-header-inner">
        <Link to="/" className="wordmark" aria-label="ScribeAR Captions, home">
          <span className="wordmark-name">
            Scribe<span className="wordmark-ar">AR</span>
          </span>
          <span className="wordmark-divider" />
          <span className="wordmark-product">Captions</span>
        </Link>
        <button
          type="button"
          className="theme-toggle"
          aria-pressed={isDark}
          onClick={onToggleTheme}
        >
          <Icon name={isDark ? "sun" : "moon"} />
          <span className="theme-toggle-label">{isDark ? "Light theme" : "Dark theme"}</span>
        </button>
      </div>
    </header>
  );
}
