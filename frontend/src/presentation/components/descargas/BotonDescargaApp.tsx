import { Smartphone } from 'lucide-react';

// APK publicado como release en GitHub. Se usa el tag fijo y no /latest/
// para que otro release del repo no rompa el link.
export const URL_APK =
  'https://github.com/Vncmk78/Taller_mecanico_sistematizado/releases/download/app-v1.0.0/TallerConnect-release.apk';

export function BotonDescargaApp() {
  return (
    <div className="flex flex-col items-center gap-2">
      <a
        href={URL_APK}
        rel="noopener noreferrer"
        className="inline-flex items-center gap-2 bg-surface border border-border-custom text-text-main px-8 py-4 rounded-lg font-bold text-xl transition-all duration-300 hover:bg-bg-secondary no-underline"
      >
        <Smartphone className="w-6 h-6" aria-hidden />
        Descargar app Android
      </a>
      <span className="text-text-muted text-sm">Android 7 o superior · APK 62 MB</span>
    </div>
  );
}
