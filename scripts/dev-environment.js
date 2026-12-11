'use strict';

const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const pidFile = path.join(root, '.local', 'dev-processes.json');
const envFile = path.join(root, 'apps', 'api', '.env');
const agentDir = path.join(root, 'services', 'agente-sql-cencinai');

/*
  Asistente de datos (Paso 8): el servicio Python del agente es opcional.
  Se inicia solo si existe su entorno virtual y la API tiene ASSISTANT_SERVICE_URL.
  SIA_SIN_ASISTENTE=1 lo omite. Si falla, la API y la web siguen funcionando (la ruta responde 503).
*/
function PythonAsistente() {
  if (process.env.SIA_SIN_ASISTENTE === '1') {
    return null;
  }
  const python = process.platform === 'win32'
    ? path.join(agentDir, '.venv', 'Scripts', 'python.exe')
    : path.join(agentDir, '.venv', 'bin', 'python');
  if (!fs.existsSync(python)) {
    return null;
  }
  let config = '';
  try {
    config = fs.readFileSync(envFile, 'utf8');
  } catch {
    return null;
  }
  return /^ASSISTANT_SERVICE_URL=\S+/m.test(config) ? python : null;
}

function IniciarAsistente() {
  const python = PythonAsistente();
  if (!python) {
    console.log(JSON.stringify({ asistente: 'omitido' }));
    return null;
  }
  const child = spawn(python, ['-m', 'src.service_http'], { cwd: agentDir, stdio: 'inherit' });
  child.on('error', () => console.log(JSON.stringify({ asistente: 'no_iniciado' })));
  return child;
}

function readPids() {
  if (!fs.existsSync(pidFile)) {
    return [];
  }
  try {
    const data = JSON.parse(fs.readFileSync(pidFile, 'utf8'));
    return Array.isArray(data.pids) ? data.pids : [];
  } catch {
    return [];
  }
}

function killPid(pid) {
  return new Promise((resolve) => {
    if (process.platform !== 'win32') {
      try {
        process.kill(pid, 'SIGTERM');
      } catch {
        // El proceso ya no existe.
      }
      resolve();
      return;
    }
    const killer = spawn('taskkill', ['/PID', String(pid), '/T', '/F'], { stdio: 'ignore' });
    killer.on('exit', () => resolve());
    killer.on('error', () => resolve());
  });
}

async function stop() {
  const pids = readPids();
  await Promise.all(pids.map(killPid));
  if (fs.existsSync(pidFile)) {
    fs.rmSync(pidFile, { force: true });
  }
  console.log(JSON.stringify({ status: 'stopped', count: pids.length }));
}

function start() {
  if (!fs.existsSync(envFile)) {
    console.error('Falta apps/api/.env. Copie apps/api/.env.example y complete los valores locales.');
    process.exitCode = 1;
    return;
  }

  stop().then(() => {
    fs.mkdirSync(path.dirname(pidFile), { recursive: true });
    const pids = [];
    for (const script of ['dev:api', 'dev:web']) {
      const child = spawn(`npm run ${script}`, {
        cwd: root,
        stdio: 'inherit',
        shell: true
      });
      if (child.pid) {
        pids.push(child.pid);
      }
    }
    const asistente = IniciarAsistente();
    if (asistente && asistente.pid) {
      pids.push(asistente.pid);
    }
    fs.writeFileSync(pidFile, JSON.stringify({ pids }));
    console.log(JSON.stringify({ status: 'started', pids }));

    const shutdown = () => {
      stop().finally(() => process.exit(0));
    };
    process.on('SIGINT', shutdown);
    process.on('SIGTERM', shutdown);
  }).catch((error) => {
    console.error(JSON.stringify({
      status: 'error',
      message: error instanceof Error ? error.message : 'No se pudo iniciar el entorno.'
    }));
    process.exitCode = 1;
  });
}

const command = process.argv[2];
if (command === 'start') {
  start();
} else if (command === 'stop') {
  stop();
} else if (command === 'asistente') {
  if (!IniciarAsistente()) {
    console.error('El Asistente de datos requiere services/agente-sql-cencinai/.venv y ASSISTANT_SERVICE_URL en apps/api/.env.');
    process.exitCode = 1;
  }
} else {
  console.error('Uso: node scripts/dev-environment.js <start|stop|asistente>');
  process.exitCode = 1;
}
