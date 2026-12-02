import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { BotonDescargaApp, URL_APK } from './BotonDescargaApp';

describe('BotonDescargaApp', () => {
  it('apunta al APK del release fijo', () => {
    render(<BotonDescargaApp />);
    const enlace = screen.getByRole('link', { name: /descargar app android/i });
    expect(enlace).toHaveAttribute('href', URL_APK);
    expect(URL_APK).toContain('/releases/download/app-v1.0.0/');
  });
});
