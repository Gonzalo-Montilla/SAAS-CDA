import { Component, type ReactNode } from 'react';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error: Error): State {
    if (error?.message?.includes('removeChild')) {
      return { hasError: false, message: '' };
    }
    return { hasError: true, message: error?.message || '' };
  }

  componentDidCatch(error: Error) {
    if (error?.message?.includes('removeChild')) return;
    console.error('Error capturado:', error);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-slate-50 p-6">
          <div className="max-w-md text-center">
            <p className="text-lg font-bold text-slate-900">La pantalla no pudo mostrarse</p>
            <p className="text-sm text-slate-600 mt-2">
              Recarga la página. Lo que ya estaba guardado sigue en el sistema.
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="mt-4 px-4 py-2 rounded-lg bg-slate-900 text-white font-semibold"
            >
              Recargar
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}

export default ErrorBoundary;
