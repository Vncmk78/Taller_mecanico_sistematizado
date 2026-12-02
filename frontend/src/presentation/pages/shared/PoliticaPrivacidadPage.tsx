import { Link } from 'react-router-dom';
import { Mail, Phone, Settings, ShieldCheck, Wrench } from 'lucide-react';
import { GlassCard } from '@/presentation/components/ui/GlassCard';

export function PoliticaPrivacidadPage() {
  return (
    <div className="min-h-[var(--viewport-height)] flex flex-col animate-fade-in">
      <nav className="flex flex-wrap justify-between items-center gap-3 px-4 sm:px-6 lg:px-12 py-4 lg:py-5 border-b border-border-custom bg-surface sticky top-0 z-50">
        <Link
          to="/"
          className="flex items-center gap-2.5 text-xl sm:text-2xl font-bold text-text-main no-underline"
        >
          <span className="relative inline-block w-[35px] h-[35px] text-text-muted">
            <Settings className="absolute left-0 top-0 w-6 h-6" aria-hidden />
            <Wrench
              className="absolute left-3 top-3 w-4 h-4 text-primary-orange -rotate-15"
              aria-hidden
            />
          </span>
          TallerConnect
        </Link>
        <Link
          to="/"
          className="bg-primary-blue text-white px-4 sm:px-6 py-2.5 sm:py-3 rounded-lg font-bold text-sm sm:text-base transition-all duration-300 shadow-[0_4px_15px_rgba(21,40,63,0.25)] hover:bg-primary-blue-hover hover:-translate-y-0.5 no-underline whitespace-nowrap"
        >
          Volver al Inicio
        </Link>
      </nav>

      <main
        id="contenido-principal"
        tabIndex={-1}
        className="flex-grow focus:outline-none px-4 sm:px-6 lg:px-12 py-10 sm:py-14"
      >
        <GlassCard className="mx-auto w-full max-w-[900px] p-6 sm:p-10">
          <div className="flex items-center gap-3">
            <ShieldCheck className="h-9 w-9 text-primary-orange" aria-hidden />
            <div>
              <h1 className="text-3xl font-bold tracking-tight text-text-main">
                Política de Privacidad
              </h1>
              <p className="text-sm text-text-muted">
                Última actualización: 02-12-2026
              </p>
            </div>
          </div>

          <p className="mt-6 text-text-muted">
            En <strong>TallerConnect</strong> nos preocupamos por proteger los
            datos personales de nuestros clientes, mecánicos y administradores.
            Esta política explica qué información recopilamos, para qué la
            utilizamos y cómo puedes ejercer tus derechos.
          </p>

          <section aria-labelledby="responsable" className="mt-8">
            <h2 id="responsable" className="text-xl font-bold text-text-main">
              1. Responsable del tratamiento
            </h2>
            <p className="mt-2 text-text-muted">
              TallerConnect es operado por Taller Mecánico Grupo 10, con
              domicilio en Concepción, Chile. Para consultas sobre privacidad
              puedes escribir a{' '}
              <a
                href="mailto:privacidad@tallerconnect.cl"
                className="text-primary-blue underline underline-offset-2 hover:text-primary-orange"
              >
                privacidad@tallerconnect.cl
              </a>{' '}
              o llamar al{' '}
              <a
                href="tel:+56987654321"
                className="text-primary-blue underline underline-offset-2 hover:text-primary-orange"
              >
                +56 9 8765 4321
              </a>
              .
            </p>
          </section>

          <section aria-labelledby="datos" className="mt-8">
            <h2 id="datos" className="text-xl font-bold text-text-main">
              2. Datos que recopilamos
            </h2>
            <ul className="mt-3 list-disc space-y-2 pl-6 text-text-muted">
              <li>
                Datos de identificación y contacto: nombre, correo electrónico,
                teléfono y rol dentro de la plataforma.
              </li>
              <li>
                Datos de vehículos: patente, marca, modelo, año y kilometraje.
              </li>
              <li>
                Datos de servicio: órdenes de trabajo, diagnósticos,
                presupuestos, repuestos, observaciones e historial de estados.
              </li>
              <li>
                Evidencias: fotografías y videos asociados al diagnóstico y
                reparación de un vehículo.
              </li>
              <li>
                Datos técnicos: dirección IP, fecha y hora de acceso, navegador
                y registros de seguridad.
              </li>
            </ul>
          </section>

          <section aria-labelledby="finalidades" className="mt-8">
            <h2 id="finalidades" className="text-xl font-bold text-text-main">
              3. Para qué utilizamos los datos
            </h2>
            <ul className="mt-3 list-disc space-y-2 pl-6 text-text-muted">
              <li>Crear y administrar tu cuenta y tus permisos de acceso.</li>
              <li>
                Gestionar vehículos, órdenes de trabajo, presupuestos y
                evidencias del servicio.
              </li>
              <li>
                Enviar avisos operativos relacionados con tus órdenes,
                presupuestos y notificaciones del sistema.
              </li>
              <li>
                Entregar soporte técnico, responder consultas y resolver
                incidencias.
              </li>
              <li>
                Proteger la plataforma, prevenir fraudes y mantener registros de
                auditoría.
              </li>
              <li>
                Elaborar estadísticas internas con información agregada o
                anonimizada.
              </li>
            </ul>
          </section>

          <section aria-labelledby="base-legal" className="mt-8">
            <h2 id="base-legal" className="text-xl font-bold text-text-main">
              4. Base legal
            </h2>
            <p className="mt-2 text-text-muted">
              Tratamos tus datos sobre la base de tu consentimiento, la
              ejecución del contrato de servicio, el cumplimiento de
              obligaciones legales y nuestro interés legítimo en mantener la
              seguridad y continuidad de la plataforma.
            </p>
          </section>

          <section aria-labelledby="conservacion" className="mt-8">
            <h2 id="conservacion" className="text-xl font-bold text-text-main">
              5. Conservación de la información
            </h2>
            <p className="mt-2 text-text-muted">
              Mantendremos tus datos mientras tu cuenta esté activa y durante el
              tiempo necesario para cumplir las finalidades descritas. Los
              registros de órdenes y presupuestos se conservan por hasta 5 años;
              las evidencias, hasta 12 meses después del cierre de la orden; y
              los registros técnicos de seguridad, por hasta 12 meses.
            </p>
          </section>

          <section aria-labelledby="terceros" className="mt-8">
            <h2 id="terceros" className="text-xl font-bold text-text-main">
              6. Comunicación a terceros
            </h2>
            <p className="mt-2 text-text-muted">
              No vendemos ni arrendamos tus datos personales. Podemos
              compartirlos con proveedores de alojamiento, almacenamiento de
              evidencias y servicios de correo que actúan por cuenta de
              TallerConnect bajo obligaciones de confidencialidad, o con
              autoridades cuando exista un requerimiento legal.
            </p>
          </section>

          <section aria-labelledby="seguridad" className="mt-8">
            <h2 id="seguridad" className="text-xl font-bold text-text-main">
              7. Seguridad
            </h2>
            <p className="mt-2 text-text-muted">
              Aplicamos medidas técnicas y organizativas razonables, como
              contraseñas almacenadas de forma segura, sesiones con tokens de
              acceso, control de permisos por rol, conexiones cifradas y acceso
              restringido a las evidencias mediante enlaces temporales.
            </p>
          </section>

          <section aria-labelledby="derechos" className="mt-8">
            <h2 id="derechos" className="text-xl font-bold text-text-main">
              8. Tus derechos
            </h2>
            <p className="mt-2 text-text-muted">
              Puedes solicitar el acceso, rectificación, eliminación u
              oposición al tratamiento de tus datos, así como revocar tu
              consentimiento o solicitar su portabilidad. Para ejercer estos
              derechos escríbenos a{' '}
              <a
                href="mailto:privacidad@tallerconnect.cl"
                className="text-primary-blue underline underline-offset-2 hover:text-primary-orange"
              >
                privacidad@tallerconnect.cl
              </a>
              . Responderemos dentro de los plazos que exige la normativa
              aplicable. También puedes presentar un reclamo ante el Consejo
              para la Transparencia de Chile.
            </p>
          </section>

          <section aria-labelledby="cookies" className="mt-8">
            <h2 id="cookies" className="text-xl font-bold text-text-main">
              9. Cookies y almacenamiento local
            </h2>
            <p className="mt-2 text-text-muted">
              Usamos una cookie técnica para recordar tu aceptación del aviso de
              cookies y almacenamiento local para conservar preferencias de la
              sesión y de los listados. Puedes revisar el detalle en nuestra{' '}
              <Link
                to="/cookies"
                className="text-primary-blue underline underline-offset-2 hover:text-primary-orange"
              >
                Política de cookies
              </Link>
              .
            </p>
          </section>

          <section aria-labelledby="cambios" className="mt-8">
            <h2 id="cambios" className="text-xl font-bold text-text-main">
              10. Cambios a esta política
            </h2>
            <p className="mt-2 text-text-muted">
              Podemos actualizar esta política para reflejar cambios en el
              servicio o en la normativa aplicable. Publicaremos la versión
              vigente en esta misma página e indicaremos la fecha de su última
              actualización.
            </p>
          </section>
        </GlassCard>
      </main>

      <footer className="flex flex-col sm:flex-row gap-3 sm:justify-between sm:items-center px-4 sm:px-6 lg:px-12 py-8 bg-primary-blue text-white text-sm text-center sm:text-left">
        <span>TallerConnect</span>
        <div className="leading-relaxed text-white/80">
          <Phone className="w-4 inline text-white/60 mr-1" aria-hidden /> +56 9
          8765 4321
          <br />
          <Mail className="w-4 inline text-white/60 mr-1" aria-hidden />{' '}
          privacidad@tallerconnect.cl
        </div>
      </footer>
    </div>
  );
}
