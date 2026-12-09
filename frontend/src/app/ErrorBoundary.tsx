import { Compass, RotateCw } from 'lucide-react';
import { Component, type ErrorInfo, type ReactNode } from 'react';
import { isRouteErrorResponse, useRouteError } from 'react-router-dom';

import { Button } from '@/ui/Button';
import { LogoMark } from '@/ui/brand/Logo';

function Fallback({ onRetry, detail }: { onRetry?: () => void; detail?: string }) {
  return (
    <div role="alert" className="grid min-h-[60vh] place-items-center px-6 py-16">
      <div className="flex max-w-md flex-col items-center gap-4 text-center">
        <LogoMark size={44} aria-hidden />
        <h1 className="font-display text-3xl font-medium text-fg">This page hit turbulence</h1>
        <p className="text-sm leading-6 text-fg-2">
          Something went wrong while drawing this screen. Your trips are safe. Reloading usually clears it.
        </p>
        {detail ? <p className="font-mono text-2xs text-fg-3">{detail}</p> : null}
        <div className="mt-2 flex flex-wrap justify-center gap-2">
          <Button
            variant="primary"
            leftIcon={RotateCw}
            onClick={() => {
              if (onRetry) onRetry();
              else window.location.reload();
            }}
          >
            Try again
          </Button>
          <Button variant="outline" leftIcon={Compass} onClick={() => window.location.assign('/')}>
            Back to planning
          </Button>
        </div>
      </div>
    </div>
  );
}

interface Props {
  children: ReactNode;
  /** Replace the default fallback. */
  fallback?: (reset: () => void) => ReactNode;
}

/** Catches render errors below it. The detail is never a stack trace. */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // The one place a console message is right: nobody else will see this failure.
    console.error('Render error caught by ErrorBoundary', error, info.componentStack);
  }

  reset = () => this.setState({ failed: false });

  render() {
    if (!this.state.failed) return this.props.children;
    return this.props.fallback ? this.props.fallback(this.reset) : <Fallback onRetry={this.reset} />;
  }
}

/** The router's `errorElement`: render errors and failed lazy imports (for example, offline). */
export function RouteError() {
  const error = useRouteError();
  const detail = isRouteErrorResponse(error) ? `${error.status} ${error.statusText}` : undefined;
  return <Fallback detail={detail} />;
}
