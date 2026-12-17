const { put, list } = require('@vercel/blob');
const fs = require('fs');
const path = require('path');

const BLOB_PATH = 'recepcion_flores_ubate.json';
const TMP_FILE = path.join('/tmp', 'recepcion_flores_ubate.json');

const DEFAULT_CATALOG = {
  masterPin: '9999',
  areas: [
    { id: 'LMZ', name: 'LMZ', flower: 'Limonium', pin: '1001', blocks: ['14','16','18','20','22','32','33','34','35','36','37'] },
    { id: 'SEZ', name: 'SEZ', flower: 'Sinensis', pin: '1002', blocks: ['02','03','17','21','23','24','30','31'] },
    { id: 'SAZ', name: 'SAZ', flower: 'Statice',  pin: '1003', blocks: ['01','12','25','27','28','29'] },
    { id: 'CLZ-1', name: 'CLZ-1', flower: 'Clavel', pin: '2001', blocks: ['06','09','17','7A'] },
    { id: 'CLZ-2', name: 'CLZ-2', flower: 'Clavel', pin: '2002', blocks: ['10','11','19','7B'] },
    { id: 'CLZ-3', name: 'CLZ-3', flower: 'Clavel', pin: '2003', blocks: ['04','08','5A','5B'] }
  ]
};

const DEFAULT_DATA = {
  updated_at: null,
  source: 'demo',
  refresh_requested_at: null,
  refresh_area: null,
  refresh_date_from: null,
  refresh_date_to: null,
  catalog: DEFAULT_CATALOG,
  rows: []
};

async function readStore() {
  if (process.env.BLOB_READ_WRITE_TOKEN) {
    try {
      const { blobs } = await list({ prefix: BLOB_PATH, limit: 1 });
      if (blobs && blobs.length > 0) {
        const resp = await fetch(blobs[0].url, { cache: 'no-store' });
        if (resp.ok) {
          const parsed = await resp.json();
          if (!parsed.catalog) parsed.catalog = DEFAULT_CATALOG;
          return parsed;
        }
      }
    } catch (e) { console.error('Error reading Vercel Blob:', e); }
  }
  try {
    if (fs.existsSync(TMP_FILE)) {
      const parsed = JSON.parse(fs.readFileSync(TMP_FILE, 'utf8'));
      if (!parsed.catalog) parsed.catalog = DEFAULT_CATALOG;
      return parsed;
    }
  } catch (e) { console.error('Error reading tmp store:', e); }
  return JSON.parse(JSON.stringify(DEFAULT_DATA));
}

async function writeStore(data) {
  const payload = JSON.stringify(data);
  if (process.env.BLOB_READ_WRITE_TOKEN) {
    try {
      await put(BLOB_PATH, payload, { access: 'public', addRandomSuffix: false, contentType: 'application/json' });
      return;
    } catch (e) { console.error('Error writing Vercel Blob:', e); }
  }
  try { fs.writeFileSync(TMP_FILE, payload, 'utf8'); } catch (e) { console.error('Error writing tmp store:', e); }
}

module.exports = async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') return res.status(200).end();
  const store = await readStore();
  if (req.method === 'GET') {
    const action = req.query.action || 'data';
    if (action === 'refresh_status') {
      return res.status(200).json({ refresh_requested_at: store.refresh_requested_at, refresh_area: store.refresh_area, refresh_date_from: store.refresh_date_from, refresh_date_to: store.refresh_date_to, updated_at: store.updated_at });
    }
    return res.status(200).json({ updated_at: store.updated_at, source: store.source, refresh_requested_at: store.refresh_requested_at, catalog: store.catalog || DEFAULT_CATALOG, rows: store.rows || [] });
  }
  if (req.method === 'POST') {
    const body = req.body || {};
    const action = body.action || 'push_data';
    if (action === 'request_refresh') {
      store.refresh_requested_at = new Date().toISOString();
      store.refresh_area = body.area || 'TODAS';
      store.refresh_date_from = body.date_from || null;
      store.refresh_date_to = body.date_to || null;
      await writeStore(store);
      return res.status(200).json({ ok: true, refresh_requested_at: store.refresh_requested_at });
    }
    if (action === 'save_catalog') {
      if (body.catalog && Array.isArray(body.catalog.areas)) {
        store.catalog = body.catalog;
        await writeStore(store);
        return res.status(200).json({ ok: true, catalog: store.catalog });
      }
      return res.status(400).json({ error: 'Catálogo inválido' });
    }
    if (action === 'push_data') {
      const rows = Array.isArray(body.rows) ? body.rows : [];
      store.rows = rows;
      store.updated_at = body.updated_at || new Date().toLocaleString('es-CO', { timeZone: 'America/Bogota' });
      store.source = body.source || 'webflowers';
      store.refresh_requested_at = null;
      await writeStore(store);
      return res.status(200).json({ ok: true, count: rows.length, updated_at: store.updated_at });
    }
    return res.status(400).json({ error: 'Acción no reconocida' });
  }
  return res.status(405).json({ error: 'Método no permitido' });
};
