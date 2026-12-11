/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL.
 *
 * Exporta, desde el código de Node, el catálogo de capacidades, la concesión por rol
 * y el contexto interno de las identidades sintéticas de desarrollo.
 * El servicio Python lo usa para:
 *  - rechazar capacidades desconocidas (deriva de catálogo);
 *  - comprobar que el contexto firmado no supera lo que Node concede al nivel;
 *  - pruebas y la interfaz de desarrollo con las mismas 12 identidades.
 * Python no recalcula roles ni capacidades: este archivo es una copia generada.
 *
 * Uso: node scripts/asistente-exportar-contrato.js
 */
'use strict';

const fs = require('fs');
const path = require('path');
const { CAPABILITY, ROLE_CAPABILITIES } = require('../apps/api/src/infrastructure/auth/capabilities');
const { DEVELOPMENT_PRINCIPALS } = require('../apps/api/src/infrastructure/auth/development-access');
const { AdaptarIdentidadInstitucional } = require('../apps/api/src/infrastructure/auth/institutional-identity-adapter');
const { CopiarAcceso, HuellaCatalogoCapacidades, CONTRATO } = require('../apps/api/src/modules/asistente/contexto-asistente');

const DESTINO = path.join(__dirname, '..', 'services', 'agente-sql-cencinai', 'knowledge', 'authorization', 'node_contract.json');

function Exportar() {
  const identidades = {};
  for (const identidad of DEVELOPMENT_PRINCIPALS) {
    const acceso = AdaptarIdentidadInstitucional(identidad);
    identidades[identidad.principalId] = {
      fuente: acceso.identitySource,
      acceso: CopiarAcceso(acceso)
    };
  }
  const roles = {};
  for (const [rol, capacidades] of Object.entries(ROLE_CAPABILITIES)) {
    roles[rol] = capacidades.slice();
  }
  return {
    version: 'sia-node-contrato-asistente/1',
    contrato_autorizacion: CONTRATO,
    origen: 'apps/api/src/infrastructure/auth (capabilities.js, development-access.js, user-context.js)',
    catalogo_capacidades: {
      huella: HuellaCatalogoCapacidades(),
      capacidades: Object.values(CAPABILITY)
    },
    roles_capacidades: roles,
    identidades_desarrollo: identidades
  };
}

if (require.main === module) {
  const contenido = `${JSON.stringify(Exportar(), null, 2)}\n`;
  fs.mkdirSync(path.dirname(DESTINO), { recursive: true });
  fs.writeFileSync(DESTINO, contenido, 'utf8');
  process.stdout.write(`Contrato exportado: ${path.relative(process.cwd(), DESTINO)}\n`);
}

module.exports = { Exportar };
