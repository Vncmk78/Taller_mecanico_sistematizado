import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ShieldAlert, Settings, Wrench, LogOut, LayoutDashboard } from 'lucide-react';
import { Button } from '@/presentation/components/ui/Button';
import { GlassCard } from '@/presentation/components/ui/GlassCard';
import { Alert } from '@/presentation/components/ui/Alert';
import { useAuth } from '@/presentation/components/auth/authContext';
import { getHomePath } from '@/presentation/routes/rolePaths';

interface AccessDeniedState {
  message?: string;
}

export function AccessDeniedPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout } = useAuth();

  const message = (location.state as AccessDeniedState | null)?.message;

  const handleLogout = () => {
    logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="min-h-[var(--viewport-height)] flex flex-col animate-fade-in">
      <nav className="flex justify-between items-center gap-3 px-4 sm:px-8 lg:px-12 py-4 lg:py-5 border-b border-border-custom bg-surface sticky top-0 z-50">
        <Link to="/" className="flex items-center gap-2.5 text-xl sm:text-2xl font-bold no-underline text-text-main">
          <span className="relative inline-block w-[35px] h-[35px] text-text-muted">
            <Settings className="absolute left-0 top-0 w-6 h-6" />
            <Wrench className="absolute left-3 top-3 w-4 h-4 text-primary-orange -rotate-15" />
          </span>
          TallerConnect
        </Link>
        <Link
          to="/"
          className="bg-primary-blue text-white px-4 sm:px-6 py-2.5 sm:py-3 rounded-lg font-bold text-sm sm:text-base transition-all duration-300 shadow-[0_4px_15px_rgba(21,40,63,0.25)] hover:bg-primary-blue-hover hover:-translate-y-0.5 no-underline flex items-center gap-2 whitespace-nowrap"
        >
          Volver al Inicio
        </Link>
      </nav>

      <main
        id="contenido-principal"
        tabIndex={-1}
        className="flex flex-col items-center justify-center flex-grow px-5 py-8 focus:outline-none"
      >
        <GlassCard className="w-full max-w-[480px] p-6 sm:p-[50px_40px] text-center">
          <ShieldAlert className="w-20 h-20 mx-auto mb-5 text-status-red" />
          <h1 className="text-3xl font-bold tracking-tight text-text-main">
            Acceso Denegado
          </h1>
          <p className="mt-2 text-status-red text-sm font-bold tracking-wide uppercase">
            Error 403
          </p>
          <p className="mt-3 text-text-muted text-base">
            No tienes permisos para realizar esta acción. Si crees que es un error,
            contacta al administrador del sistema.
          </p>

          {message && (
            <Alert tone="orange" className="mt-4 justify-center">
              {message}
            </Alert>
          )}

          <div className="flex flex-col gap-3 mt-8">
            <Button
              variant="primary"
              className="w-full py-4 text-lg"
              onClick={() => navigate(getHomePath(user?.role))}
            >
              <LayoutDashboard className="w-5 h-5" />
              Ir a mi Panel
            </Button>
            <Button variant="secondary" onClick={handleLogout} className="w-full py-3">
              <LogOut className="w-5 h-5" />
              Cerrar Sesión
            </Button>
          </div>
        </GlassCard>
      </main>
    </div>
  );
}