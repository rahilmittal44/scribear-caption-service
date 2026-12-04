import { Link } from "../lib/router";
import { Icon, type IconName } from "./Icon";

/** A centered card for a job or page that cannot be shown. */
export function Unavailable({
  icon,
  title,
  children,
}: {
  icon: IconName;
  title: string;
  children: string;
}) {
  return (
    <article className="card unavailable">
      <span className="icon-well">
        <Icon name={icon} size={36} />
      </span>
      <h1>{title}</h1>
      <p>{children}</p>
      <Link to="/" className="button button-primary button-medium">
        Caption a video
      </Link>
    </article>
  );
}
