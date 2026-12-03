import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { PoliticaPrivacidadPage } from '@/presentation/pages/shared/PoliticaPrivacidadPage';

function renderPage() {
  return render(
    <MemoryRouter>
      <PoliticaPrivacidadPage />
    </MemoryRouter>
  );
}

describe('PoliticaPrivacidadPage', () => {
  it('muestra el título y el responsable del tratamiento', () => {
    renderPage();

    expect(
      screen.getByRole('heading', {
        name: 'Política de Privacidad',
        level: 1,
      })
    ).toBeInTheDocument();
    expect(screen.getByText(/Taller Mecánico Grupo 10/)).toBeInTheDocument();
  });

  it('explica las finalidades y los derechos del usuario', () => {
    renderPage();

    expect(
      screen.getByRole('heading', { name: /Para qué utilizamos los datos/ })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: /Tus derechos/ })
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole('link', { name: 'privacidad@tallerconnect.cl' })[0]
    ).toHaveAttribute('href', 'mailto:privacidad@tallerconnect.cl');
  });

  it('enlaza a la política de cookies', () => {
    renderPage();

    expect(
      screen.getByRole('link', { name: 'Política de cookies' })
    ).toHaveAttribute('href', '/cookies');
  });
});
