import type { Deal } from './queries'

/** A deal named for a picker or a row: the customer is not part of the deal's name (REB-1187). */
export function dealLabel(deal: Pick<Deal, 'name' | 'customer_legal_name'>): string {
  return deal.customer_legal_name ? `${deal.name} · ${deal.customer_legal_name}` : deal.name
}
