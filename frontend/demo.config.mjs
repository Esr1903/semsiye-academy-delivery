import { readFileSync } from 'node:fs'
import { gunzipSync } from 'node:zlib'
import { createHash } from 'node:crypto'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

function directory() {
  const manifest = JSON.parse(readFileSync('../data/catalog/manifest.json', 'utf8'))
  const bytes = gunzipSync(readFileSync('../data/catalog/' + manifest.file))
  if (createHash('sha256').update(bytes).digest('hex') !== manifest.json_sha256) {
    throw Error('Katalog özeti uyuşmuyor.')
  }
  const records = JSON.parse(bytes)
  if (records.length !== manifest.count || new Set(records.map(r => r.id)).size !== manifest.count) {
    throw Error('Katalog kimlikleri veya satır sayısı hatalı.')
  }
  return JSON.stringify({
    version: manifest.version,
    items: records.map(({ id, name, aliases, locations, websites, modified }) => ({
      id, name, aliases, modified,
      websites: websites.filter(url => /^https?:\/\//i.test(url)),
      locations: locations.map(({ country, city, geonames_id }) => ({ country, label: city, geonames_id })),
    })),
  })
}

export default defineConfig({
  root: 'demo',
  publicDir: '../public',
  base: './',
  plugins: [react(), tailwindcss(), {
    name: 'ror-directory',
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'directory.json', source: directory() })
    },
  }],
  build: { license: { fileName: 'licenses.md' } },
})
