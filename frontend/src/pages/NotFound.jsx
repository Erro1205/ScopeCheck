import { Link } from "react-router-dom";
import { Compass } from "lucide-react";
import { Button, EmptyState } from "../components/ui.jsx";

export default function NotFound() {
  return (
    <div className="grid min-h-screen place-items-center">
      <EmptyState icon={Compass} title="Page not found" text="That address does not exist in ScopeCheck."
                  action={<Button as={Link} to="/portal">Go to the portal</Button>} />
    </div>
  );
}

/** Error block for a failed load inside the portal. */
export function LoadError({ error, onRetry }) {
  return (
    <EmptyState icon={Compass} title={error?.status === 404 ? "Not found" : "Could not load this page"} text={error?.message}
                action={onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>} />
  );
}
