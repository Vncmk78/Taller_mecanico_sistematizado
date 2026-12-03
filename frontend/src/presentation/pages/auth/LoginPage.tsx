import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Mail, Lock, Eye, EyeOff, Settings, Wrench } from 'lucide-react';
import type { UserRole } from '@/domain/entities/User';
import { Button } from '@/presentation/components/ui/Button';
import { Input } from '@/presentation/components/ui/Input';
import { GlassCard } from '@/presentation/components/ui/GlassCard';
import { Alert } from '@/presentation/components/ui/Alert';
import { getApiErrorMessage } from '@/infrastructure/api/errors';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useAuth } from '@/presentation/components/auth/authContext';
import { getHomePath } from '@/presentation/routes/rolePaths';

const loginSchema = z.object({
  email: z.string().email('Ingrese un correo válido'),
  password: z.string().min(6, 'La contraseña debe tener al menos 6 caracteres'),
});

type LoginForm = z.infer<typeof loginSchema>;

export function LoginPage() {
  const [showPassword, setShowPassword] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const navigate = useNavigate();
  const location = useLocation();
  const { login, isLoading } = useAuth();

  const from = (location.state as { from?: string } | null)?.from;
  // Llega desde el registro público: se confirma la creación y se precarga el correo.
  const registro = (location.state as { registro?: { email?: string } } | null)?.registro;
  // Llega del interceptor 401 o del temporizador de expiración. El estado del
  // router puede perderse si el guard de la ruta redirige primero, así que el
  // aviso se respalda en el store.
  const sesionExpiradaState = (location.state as { sesionExpirada?: boolean } | null)?.sesionExpirada;
  const sesionExpiradaStore = useAuthStore((s) => s.sesionExpirada);
  const sesionExpirada = sesionExpiradaState === true || sesionExpiradaStore;

  const targetAfterLogin = (role: UserRole | undefined, requested?: string): string => {
    const home = getHomePath(role);
    // `from` puede ser una ruta de otro portal (p. ej. se intentó entrar a
    // /client sin sesión y ahora inicia sesión un administrador). Si el destino
    // pedido no pertenece al portal del rol que entró, se va al panel del rol.
    return requested && home !== '/login' && requested.startsWith(home) ? requested : home;
  };

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: registro?.email ?? '', password: '' },
  });

  const onSubmit = async (data: LoginForm) => {
    setErrorMessage(null);
    try {
      const user = await login(data.email, data.password);
      navigate(targetAfterLogin(user.role, from), { replace: true });
    } catch (error) {
      setErrorMessage(getApiErrorMessage(error, 'Credenciales incorrectas'));
    }
  };

  return (
    <div className="min-h-[var(--viewport-height)] flex flex-col animate-fade-in">
      <nav className="flex justify-between items-center gap-3 px-4 sm:px-8 lg:px-12 py-4 lg:py-5 border-b border-border-custom bg-surface sticky top-0 z-50">
        <Link to="/" className="flex items-center gap-2.5 text-xl sm:text-2xl font-bold no-underline text-text-main">
          <span aria-hidden className="relative inline-block w-[35px] h-[35px] text-text-muted">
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
          <div className="flex flex-col items-center mb-8">
            <span aria-hidden className="relative inline-block w-20 h-20 mb-4 text-text-muted">
              <Settings className="absolute left-0 top-0 w-20 h-20" />
              <Wrench className="absolute left-[25px] top-[25px] w-10 h-10 text-primary-orange -rotate-15" />
            </span>
            <h1 className="text-3xl font-bold tracking-tight text-text-main">
              TallerConnect
            </h1>
          </div>

          <div className="bg-bg-secondary p-7 rounded-xl border border-border-custom">
            <h2 className="mb-6 text-lg text-text-main font-semibold">
              Iniciar Sesión
            </h2>

            {registro && !errorMessage && (
              <Alert tone="success" className="mb-6 justify-center">
                Cuenta de cliente creada. Inicia sesión para continuar.
              </Alert>
            )}

            {sesionExpirada && !registro && !errorMessage && (
              <Alert tone="warning" className="mb-6 justify-center">
                Tu sesión ha expirado. Inicia sesión nuevamente para continuar.
              </Alert>
            )}

            <form onSubmit={handleSubmit(onSubmit)} noValidate>
              <Input
                label="Correo Electrónico"
                type="email"
                autoComplete="username"
                placeholder="correo@ejemplo.com"
                icon={<Mail className="w-5 h-5" />}
                error={errors.email?.message}
                {...register('email')}
              />

              <Input
                label="Contraseña"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                placeholder="••••••••"
                icon={<Lock className="w-5 h-5" />}
                error={errors.password?.message}
                trailingControl={
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'}
                    aria-pressed={showPassword}
                    className="flex h-11 w-11 items-center justify-center rounded-lg text-text-muted transition-colors hover:bg-surface-elevated hover:text-primary-blue bg-transparent border-none cursor-pointer"
                  >
                    {showPassword ? (
                      <EyeOff className="w-5 h-5" />
                    ) : (
                      <Eye className="w-5 h-5" />
                    )}
                  </button>
                }
                {...register('password')}
              />

              <Button
                type="submit"
                variant="accent"
                isLoading={isLoading}
                className="w-full py-4 text-lg mt-2"
              >
                Ingresar a mi cuenta
              </Button>

              {errorMessage && (
                <Alert tone="error" className="mt-4 justify-center">
                  {errorMessage}
                </Alert>
              )}
            </form>
          </div>

          <p className="mt-6 text-sm text-text-muted">
            ¿No tienes cuenta?{' '}
            <Link to="/registro" className="text-primary-blue font-semibold">
              Crear cuenta de cliente
            </Link>
          </p>
        </GlassCard>
      </main>
    </div>
  );
}
