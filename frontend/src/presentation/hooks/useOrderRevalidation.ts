import { useCallback, useEffect, useEffectEvent, useRef } from 'react';
import { getToken } from '@/infrastructure/config/tokenStorage';
import type { UserRole } from '@/domain/entities/User';
import { useAuthStore } from '@/infrastructure/stores/useAuthStore';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';
import { hasAnyRole } from '@/presentation/utils/roleVisibility';

const INTERVAL_MS = 30_000;
const MINIMUM_MS = 3_000;

/** Una vista activa consulta al regresar al navegador y mientras siga visible. */
export function useOrderRevalidation(
    portal: UserRole,
    scope: string,
    enabled: boolean,
    refresh: () => Promise<void>
) {
    const user = useAuthStore((state) => state.user);
    const token = useAuthStore((state) => state.token);
    const authenticated = useAuthStore((state) => state.isAuthenticated);
    const session = useOrderStore((state) => state.sessionVersion);
    const lastRead = useRef<{ scope: string; session: number; time: number } | null>(null);

    const markRead = useCallback(() => {
        lastRead.current = { scope, session, time: Date.now() };
    }, [scope, session]);

    const refreshActive = useEffectEvent(() => refresh());

    useEffect(() => {
        if (!enabled || !authenticated || !token || !hasAnyRole(user, portal)) return;

        let timer: number;
        const schedule = () => {
            window.clearTimeout(timer);
            timer = window.setTimeout(() => {
                if (!revalidate()) schedule();
            }, INTERVAL_MS);
        };

        const revalidate = () => {
            const auth = useAuthStore.getState();
            if (document.visibilityState !== 'visible' || !auth.isAuthenticated || auth.token !== token || getToken() !== token
                || auth.user !== user || useOrderStore.getState().sessionVersion !== session) return false;

            const last = lastRead.current;
            if (last?.scope === scope && last.session === session && Date.now() - last.time < MINIMUM_MS) return false;

            markRead();
            void refreshActive();
            schedule();
            return true;
        };

        window.addEventListener('focus', revalidate);
        document.addEventListener('visibilitychange', revalidate);
        schedule();
        return () => {
            window.removeEventListener('focus', revalidate);
            document.removeEventListener('visibilitychange', revalidate);
            window.clearTimeout(timer);
        };
    }, [enabled, authenticated, token, user, portal, scope, session, markRead]);

    return markRead;
}
