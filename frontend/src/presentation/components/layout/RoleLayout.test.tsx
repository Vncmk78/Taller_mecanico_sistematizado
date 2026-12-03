import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';
import { RoleLayout, type RoleLayoutProps } from '@/presentation/components/layout/RoleLayout';

const seccionesAdmin = [
  {
    title: 'Portal Administrador',
    items: [
      { to: '/admin', label: 'Panel de Control', end: true },
      { to: '/admin/vehiculos', label: 'Vehículos' },
    ],
  },
];

const seccionesCliente = [
  {
    items: [
      { to: '/client', label: 'Mi Portal', end: true },
      { to: '/client/vehiculos', label: 'Mis Vehículos' },
    ],
  },
];

function renderRoleLayout(props: Partial<RoleLayoutProps> = {}, entry = '/admin') {
  const base: RoleLayoutProps = {
    variant: 'sidebar',
    sections: seccionesAdmin,
    userName: 'admin@taller.cl',
    userSubtitle: 'Administrador',
    onLogout: vi.fn(),
  };

  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route element={<RoleLayout {...base} {...props} />}>
          <Route path="/admin" element={<div>Dashboard del portal</div>} />
          <Route path="/admin/vehiculos" element={<div>Catálogo de vehículos</div>} />
          <Route path="/client" element={<div>Portal del cliente</div>} />
          <Route path="/client/vehiculos" element={<div>Mis vehículos del cliente</div>} />
        </Route>
      </Routes>
    </MemoryRouter>
  );
}

describe('RoleLayout: layout y navegación reutilizable', () => {
  it('variante sidebar: muestra secciones, enlaces y datos del usuario', () => {
    renderRoleLayout();

    expect(screen.getByText('Portal Administrador')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Vehículos' })).toBeInTheDocument();
    expect(screen.getByText('admin@taller.cl')).toBeInTheDocument();
    expect(screen.getByText('Administrador')).toBeInTheDocument();
    expect(screen.getByText('Dashboard del portal')).toBeInTheDocument();
  });

  it('variante topnav: muestra badge, navegación superior y contenido', () => {
    renderRoleLayout({
      variant: 'topnav',
      sections: seccionesCliente,
      badge: 'Portal Cliente',
      userName: 'cliente@taller.cl',
      userSubtitle: 'Cliente',
    }, '/client');

    expect(screen.getByText('Portal Cliente')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Mis Vehículos' })).toBeInTheDocument();
    expect(screen.queryByText('Portal Administrador')).not.toBeInTheDocument();
    expect(screen.getByText('Portal del cliente')).toBeInTheDocument();
    expect(screen.getByText('cliente@taller.cl')).toBeInTheDocument();
  });

  it('variante sidebar: muestra el enlace a la política de cookies', () => {
    renderRoleLayout();

    expect(screen.getByRole('link', { name: 'Política de cookies' })).toHaveAttribute(
      'href',
      '/cookies'
    );
  });

  it('variante topnav: muestra el enlace a la política de cookies', () => {
    renderRoleLayout({
      variant: 'topnav',
      sections: seccionesCliente,
      badge: 'Portal Cliente',
      userName: 'cliente@taller.cl',
      userSubtitle: 'Cliente',
    }, '/client');

    expect(screen.getByRole('link', { name: 'Política de cookies' })).toHaveAttribute(
      'href',
      '/cookies'
    );
  });

  it('navega a la vista correspondiente con un clic en el enlace', async () => {
    renderRoleLayout();

    fireEvent.click(screen.getByRole('link', { name: 'Vehículos' }));

    expect(await screen.findByText('Catálogo de vehículos')).toBeInTheDocument();
    expect(screen.queryByText('Dashboard del portal')).not.toBeInTheDocument();
  });

  it('incluye un skip-link y un main anclable para saltar al contenido', () => {
    renderRoleLayout();

    expect(
      screen.getByRole('link', { name: 'Saltar al contenido principal' })
    ).toHaveAttribute('href', '#contenido-principal');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'contenido-principal');
  });

  it('variante sidebar: nombra los landmarks de navegación', () => {
    renderRoleLayout();

    expect(
      screen.getByRole('navigation', { name: 'Navegación de sesión' })
    ).toBeInTheDocument();
    expect(screen.getByRole('complementary')).toBeInTheDocument();
  });

  it('variante topnav: nombra la navegación principal', () => {
    renderRoleLayout({
      variant: 'topnav',
      sections: seccionesCliente,
      badge: 'Portal Cliente',
      userName: 'cliente@taller.cl',
      userSubtitle: 'Cliente',
    }, '/client');

    expect(
      screen.getByRole('navigation', { name: 'Navegación principal' })
    ).toBeInTheDocument();
  });

  it('variante topnav: permite recorrer horizontalmente la navegación', () => {
    renderRoleLayout({
      variant: 'topnav',
      sections: seccionesCliente,
      badge: 'Portal Cliente',
      userName: 'cliente@taller.cl',
      userSubtitle: 'Cliente',
    }, '/client');

    const navegacion = screen.getByRole('navigation', {
      name: 'Navegación principal',
    });
    expect(navegacion).toHaveClass('overflow-x-auto', 'nav-scrollbar');
    expect(navegacion).toHaveAttribute('tabindex', '0');
  });

  it('en móvil abre y cierra el menú lateral con el botón del encabezado', () => {
    renderRoleLayout();

    const toggle = screen.getByRole('button', { name: 'Abrir menú de navegación' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveAttribute('aria-controls', 'navegacion-lateral');
    expect(screen.getByRole('complementary')).toHaveAttribute('id', 'navegacion-lateral');

    fireEvent.click(toggle);

    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: 'Cerrar menú de navegación' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Cerrar menú lateral' }));

    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: 'Cerrar menú de navegación' })).not.toBeInTheDocument();
  });

  it('al navegar desde el menú lateral en móvil el panel se cierra', async () => {
    renderRoleLayout();

    fireEvent.click(screen.getByRole('button', { name: 'Abrir menú de navegación' }));
    fireEvent.click(screen.getByRole('link', { name: 'Vehículos' }));

    expect(await screen.findByText('Catálogo de vehículos')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Abrir menú de navegación' })).toHaveAttribute(
      'aria-expanded',
      'false'
    );
    expect(screen.queryByRole('button', { name: 'Cerrar menú de navegación' })).not.toBeInTheDocument();
  });

  it('cierra el menú móvil cuando la ruta cambia sin usar un enlace del panel', async () => {
    function NavegacionProgramatica() {
      const navigate = useNavigate();
      return (
        <button type="button" onClick={() => navigate('/admin/vehiculos')}>
          Ir a vehículos por código
        </button>
      );
    }

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <Routes>
          <Route
            element={
              <RoleLayout
                variant="sidebar"
                sections={seccionesAdmin}
                userName="admin@taller.cl"
                userSubtitle="Administrador"
                onLogout={vi.fn()}
              />
            }
          >
            <Route
              path="/admin"
              element={
                <>
                  <div>Dashboard del portal</div>
                  <NavegacionProgramatica />
                </>
              }
            />
            <Route path="/admin/vehiculos" element={<div>Catálogo de vehículos</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    const toggle = screen.getByRole('button', { name: 'Abrir menú de navegación' });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Ir a vehículos por código' }));

    expect(await screen.findByText('Catálogo de vehículos')).toBeInTheDocument();
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: 'Cerrar menú de navegación' })).not.toBeInTheDocument();
  });
});