import type { Order } from '@/domain/entities/Order';
import { initialAsyncStatus } from '@/infrastructure/stores/asyncCollection';
import { useOrderStore } from '@/infrastructure/stores/useOrderStore';

export function seedOrderList(scope: string, orders: Order[]) {
    useOrderStore.setState({
        orders,
        lists: {
            [scope]: { ...initialAsyncStatus, status: 'success', ids: new Set(orders.map(({ id }) => id)) },
        },
    });
}
