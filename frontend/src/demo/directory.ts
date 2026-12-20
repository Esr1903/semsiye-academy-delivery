import type { CatalogQuery, Result } from '../Catalog'

const countries: Record<string, string> = {
  TR: 'Türkiye', DE: 'Almanya', US: 'ABD', GB: 'Birleşik Krallık', FI: 'Finlandiya',
  FR: 'Fransa', NL: 'Hollanda', IT: 'İtalya', CA: 'Kanada',
}

function fold(value: string) {
  return value.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replaceAll('ı', 'i').trim()
}

async function load() {
  const response = await fetch('./directory.json', { cache: 'no-cache' })
  if (!response.ok) throw new Error('Katalog okunamadı.')
  const { items, version }: Pick<Result, 'items' | 'version'> = await response.json()
  return {
    version,
    rows: items.map(item => ({
      key: fold([item.name, ...item.aliases, item.id].join(' ')),
      item: { ...item, observations: {}, ror_url: 'https://ror.org/' + item.id },
    })),
  }
}

let catalog: ReturnType<typeof load> | undefined

export async function searchDirectory(filter: CatalogQuery, signal: AbortSignal): Promise<Result> {
  catalog ??= load().catch(error => {
    catalog = undefined
    throw error
  })
  const { rows, version } = await catalog
  signal.throwIfAborted()
  const region = Object.fromEntries(Object.entries(countries).filter(([key]) =>
    filter.region === 'all' || (filter.region === 'domestic') === (key === 'TR')))
  const cities = new Set<string>()
  const term = fold(filter.q)
  const matches = rows.filter(({ item, key }) => {
    const places = item.locations.filter(p => region[p.country] && (!filter.country || filter.country === p.country))
    for (const place of places) if (place.label) cities.add(place.label)
    return key.includes(term) && places.some(p => !filter.city || p.label === filter.city)
  })
  const start = (filter.page - 1) * 12
  return {
    countries: region, cities: [...cities].sort((a, b) => a.localeCompare(b, 'tr')),
    total: matches.length, version, page_size: 12,
    items: matches.slice(start, start + 12).map(row => row.item),
  }
}
