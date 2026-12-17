const fs = require('fs');
const path = require('path');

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

let memStore = null;

function readStore() {
  if (memStore) return memStore;
  try {
    if (fs.existsSync(TMP_FILE)) {
      memStore = JSON.parse(fs.readFileSync(TMP_FILE, 'utf8'));
      if (!memStore.catalog) memStore.catalog = DEFAULT_CATALOG;
      return memStore;
    }
  } catch (e) { console.error('Error reading tmp store:', e); }
  memStore = {
    updated_at: null, source: 'demo', refresh_requested_at: null,
    refresh_area: null, refresh_date_from: null, refresh_date_to: null,
    catalog: DEFAULT_CATALOG, rows: []
  };
  return memStore;
}

function writeStore(data) {
  memStore = data;
  try { fs.writeFileSync(TMP_FILE, JSON.stringify(data), 'utf8'); } catch (e) {}
}

module.exports = async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') return res.status(200).end();
  const store = readStore();
  if (req.method === 'GET') {
    if ((req.query.action || 'data') === 'refresh_status') {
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
      writeStore(store);
      return res.status(200).json({ ok: true, refresh_requested_at: store.refresh_requested_at });
    }
    if (action === 'save_catalog') {
      if (body.catalog && Array.isArray(body.catalog.areas)) {
        store.catalog = body.catalog;
        writeStore(store);
        return res.status(200).json({ ok: true, catalog: store.catalog });
      }
      return res.status(400).json({ error: 'Catálogo inválido' });
    }
    if (action === 'push_data') {
      store.rows = Array.isArray(body.rows) ? body.rows : [];
      store.updated_at = body.updated_at || new Date().toLocaleString('es-CO', { timeZone: 'America/Bogota' });
      store.source = body.source || 'webflowers';
      store.refresh_requested_at = null;
      writeStore(store);
      return res.status(200).json({ ok: true, count: store.rows.length, updated_at: store.updated_at });
    }
    return res.status(400).json({ error: 'Acción no reconocida' });
  }
  return res.status(405).json({ error: 'Método no permitido' });
};
