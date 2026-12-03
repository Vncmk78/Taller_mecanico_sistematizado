import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Camera,
  Clock,
  Mail,
  Phone,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  Wrench,
} from 'lucide-react';
import { BotonDescargaApp } from '@/presentation/components/descargas/BotonDescargaApp';

const features = [
  {
    icon: <Shield className="w-6 h-6" />,
    title: 'Transparencia Total',
    description:
      'El cliente siempre sabrá qué repuesto se instaló, su precio exacto y si proviene de un distribuidor oficial o genérico.',
  },
  {
    icon: <Search className="w-6 h-6" />,
    title: 'Trazabilidad Completa',
    description:
      'Historial inmutable de cada vehículo. Busque por patente y vea instantáneamente mantenciones pasadas.',
  },
  {
    icon: <Camera className="w-6 h-6" />,
    title: 'Evidencia Visual',
    description:
      'Los mecánicos suben fotos y videos del diagnóstico a la plataforma para que apruebe el presupuesto con confianza.',
  },
  {
    icon: <Wrench className="w-6 h-6" />,
    title: 'Flujo Secuencial',
    description:
      'Control estricto de estados: Recibido → Diagnóstico → Esperando Repuestos → Reparación → Listo.',
  },
];

const steps = [
  {
    number: 1,
    title: 'Ingreso',
    description:
      'El cliente reserva hora o ingresa presencialmente. Se crea la orden y se asigna mecánico.',
  },
  {
    number: 2,
    title: 'Diagnóstico',
    description:
      'El mecánico revisa el auto, sube fotos y arma la cotización de repuestos y mano de obra.',
  },
  {
    number: 3,
    title: 'Aprobación',
    description:
      'El cliente recibe una notificación, revisa la evidencia en su celular y aprueba con 1 clic.',
  },
  {
    number: 4,
    title: 'Entrega',
    description:
      'Se realiza el trabajo con los repuestos solicitados. El auto pasa a estado "Listo".',
  },
];

export function HomePage() {
  return (
    <div className="min-h-[var(--viewport-height)] flex flex-col animate-fade-in">
      <nav className="flex flex-wrap justify-between items-center gap-3 px-4 sm:px-6 lg:px-12 py-4 lg:py-5 border-b border-border-custom bg-surface sticky top-0 z-50">
        <Link to="/" className="flex items-center gap-2.5 text-xl sm:text-2xl font-bold text-text-main no-underline">
          <span className="relative inline-block w-[35px] h-[35px] text-text-muted">
            <Settings className="absolute left-0 top-0 w-6 h-6" />
            <Wrench className="absolute left-3 top-3 w-4 h-4 text-primary-orange -rotate-15" />
          </span>
          TallerConnect
        </Link>
        <div className="hidden md:flex gap-6">
          <a href="#inicio" className="text-text-muted text-sm hover:text-primary-orange transition-colors">
            Inicio
          </a>
          <a href="#caracteristicas" className="text-text-muted text-sm hover:text-primary-orange transition-colors">
            Quiénes Somos
          </a>
          <a href="#flujo" className="text-text-muted text-sm hover:text-primary-orange transition-colors">
            Servicios
          </a>
          <a href="#contacto" className="text-text-muted text-sm hover:text-primary-orange transition-colors">
            Contacto
          </a>
        </div>
        <Link
          to="/login"
          className="bg-primary-blue text-white px-4 sm:px-6 py-2.5 sm:py-3 rounded-lg font-bold text-sm sm:text-base transition-all duration-300 shadow-[0_4px_15px_rgba(21,40,63,0.25)] hover:bg-primary-blue-hover hover:-translate-y-0.5 no-underline flex items-center gap-2 whitespace-nowrap"
        >
          Ingresar al Portal
        </Link>
      </nav>

      <main
        id="contenido-principal"
        tabIndex={-1}
        className="flex-grow focus:outline-none"
      >
      <section id="inicio" className="text-center py-16 sm:py-[120px] px-4 sm:px-5 pb-20 flex flex-col items-center">
        <div className="text-primary-blue mb-5">
          <Settings className="w-16 h-16 sm:w-[90px] sm:h-[90px]" />
        </div>
        <h1 className="text-4xl sm:text-5xl lg:text-6xl font-extrabold mb-5 tracking-tight">
          El taller del futuro,{' '}
          <span className="text-primary-orange">hoy.</span>
        </h1>
        <p className="text-text-muted text-xl mb-10 max-w-[700px] leading-relaxed">
          Digitalizamos la gestión integral de talleres mecánicos. Conectamos
          la eficiencia operativa del administrador con la tranquilidad y
          transparencia que exige el cliente.
        </p>
        <div className="flex flex-col sm:flex-row gap-4 items-center">
          <Link
            to="/login"
            className="bg-primary-orange text-white px-8 py-4 rounded-lg font-bold text-xl transition-all duration-300 shadow-[0_4px_15px_rgba(242,106,46,0.25)] hover:bg-primary-orange-hover hover:-translate-y-0.5 no-underline"
          >
            Comenzar Ahora
          </Link>
          <Link
            to="/registro"
            className="bg-surface border border-border-custom text-text-main px-8 py-4 rounded-lg font-bold text-xl transition-all duration-300 hover:bg-bg-secondary no-underline"
          >
            Crear cuenta de cliente
          </Link>
        </div>
        <div className="mt-6">
          <BotonDescargaApp />
        </div>
      </section>

      <h2 id="caracteristicas" className="text-center text-3xl sm:text-4xl mb-12 mt-10">
        ¿Por qué elegir nuestro sistema?
      </h2>
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 px-4 sm:px-6 lg:px-12 mb-24">
        {features.map((feature) => (
          <div
            key={feature.title}
className="card text-left p-6 sm:p-8 lg:p-10 hover:-translate-y-2.5 hover:border-primary-orange/50 hover:shadow-[0_15px_40px_rgba(23,33,43,0.12)] transition-all duration-300"
            >
            <div className="w-[55px] h-[55px] rounded-xl bg-primary-orange/15 text-primary-orange flex items-center justify-center mb-6 border border-primary-orange/30 text-2xl">
              {feature.icon}
            </div>
            <h3 className="text-xl font-semibold mb-3">{feature.title}</h3>
            <p className="text-text-muted">{feature.description}</p>
          </div>
        ))}
      </section>

      <section className="py-12 sm:py-15 px-4 sm:px-6 lg:px-12 bg-bg-secondary border-y border-border-custom mb-20">
        <h2 id="flujo" className="text-center text-3xl sm:text-4xl mb-12 mt-0">
          ¿Cómo funciona el flujo?
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 max-w-[1200px] mx-auto">
          {steps.map((step) => (
            <div key={step.number} className="text-center p-5">
              <div className="w-[60px] h-[60px] rounded-full bg-primary-blue text-white flex items-center justify-center text-2xl font-bold mx-auto mb-5 shadow-[0_0_20px_rgba(21,40,63,0.3)]">
                {step.number}
              </div>
              <h3 className="mb-2.5">{step.title}</h3>
              <p className="text-text-muted">{step.description}</p>
            </div>
          ))}
        </div>
      </section>
      </main>

      <footer
        id="contacto"
        className="bg-primary-blue px-4 py-10 text-sm text-white sm:px-6 sm:py-12 lg:px-12"
      >
        <div className="mx-auto grid w-full max-w-[1200px] grid-cols-1 gap-8 md:grid-cols-3">
          <div className="text-center md:text-left">
            <Link
              to="/"
              className="inline-flex items-center justify-center gap-2.5 text-2xl font-bold text-white no-underline md:justify-start"
            >
              <span className="relative inline-block h-[30px] w-[30px] text-white/60">
                <Settings className="absolute left-0 top-0 h-5 w-5" aria-hidden />
                <Wrench
                  className="absolute left-2.5 top-2.5 h-3 w-3 text-primary-orange -rotate-15"
                  aria-hidden
                />
              </span>
              TallerConnect
            </Link>
            <p className="mx-auto mt-3 max-w-sm text-sm leading-relaxed text-white/70 md:mx-0">
              Gestión integral de talleres mecánicos: órdenes, presupuestos,
              repuestos y evidencias en un solo lugar.
            </p>
          </div>

          <div className="text-center md:text-left">
            <h2 className="text-xs font-bold uppercase tracking-[0.18em] text-white/60">
              Contacto
            </h2>
            <ul className="mt-4 space-y-3 text-white/80">
              <li>
                <a
                  href="tel:+56987654321"
                  className="inline-flex items-center gap-2 text-white/80 no-underline transition-colors hover:text-primary-orange"
                >
                  <Phone className="h-4 w-4 text-white/60" aria-hidden />
                  +56 9 8765 4321
                </a>
              </li>
              <li>
                <a
                  href="mailto:mecanica@sistema.cl"
                  className="inline-flex items-center gap-2 text-white/80 no-underline transition-colors hover:text-primary-orange"
                >
                  <Mail className="h-4 w-4 text-white/60" aria-hidden />
                  mecanica@sistema.cl
                </a>
              </li>
              <li className="inline-flex items-center gap-2 text-white/70">
                <Clock className="h-4 w-4 text-white/60" aria-hidden />
                Lun a vie · 09:00 a 18:00
              </li>
            </ul>
          </div>

          <div className="text-center md:text-left">
            <h2 className="text-xs font-bold uppercase tracking-[0.18em] text-white/60">
              Información legal
            </h2>
            <div className="mt-4 flex flex-col items-center gap-3 md:items-start">
              <Link
                to="/privacidad"
                className="inline-flex items-center gap-2 rounded-lg border border-white/25 px-5 py-2.5 font-bold text-white no-underline transition-colors hover:border-primary-orange hover:text-primary-orange"
              >
                <ShieldCheck className="h-4 w-4" aria-hidden />
                Política de Privacidad
                <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
              <Link
                to="/cookies"
                className="text-sm text-white/70 underline underline-offset-4 transition-colors hover:text-white"
              >
                Política de cookies
              </Link>
            </div>
          </div>
        </div>

        <div className="mx-auto mt-8 max-w-[1200px] border-t border-white/15 pt-5 text-center text-xs text-white/50">
          © 2026 TallerConnect. Todos los derechos reservados.
        </div>
      </footer>
    </div>
  );
}
