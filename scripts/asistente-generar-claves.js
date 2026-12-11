/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL.
 *
 * Genera el par de claves Ed25519 del contexto del asistente, solo para desarrollo local.
 * Escribe en .local/asistente/ (ignorado por Git):
 *   contexto-privada.pem  -> ASSISTANT_SIGNING_KEY_FILE de apps/api
 *   contexto-publica.pem  -> SIA_AGENTE_CLAVE_PUBLICA_ARCHIVO del servicio Python
 * No sobrescribe claves existentes. No imprime la clave privada.
 *
 * Uso: node scripts/asistente-generar-claves.js
 */
'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const CARPETA = path.join(__dirname, '..', '.local', 'asistente');
const PRIVADA = path.join(CARPETA, 'contexto-privada.pem');
const PUBLICA = path.join(CARPETA, 'contexto-publica.pem');

function Generar() {
  if (fs.existsSync(PRIVADA) || fs.existsSync(PUBLICA)) {
    process.stdout.write('Ya existen claves en .local/asistente/. No se sobrescribieron.\n');
    return;
  }
  fs.mkdirSync(CARPETA, { recursive: true });
  const { privateKey, publicKey } = crypto.generateKeyPairSync('ed25519');
  fs.writeFileSync(PRIVADA, privateKey.export({ type: 'pkcs8', format: 'pem' }), { mode: 0o600 });
  fs.writeFileSync(PUBLICA, publicKey.export({ type: 'spki', format: 'pem' }));
  process.stdout.write(`Claves creadas en ${path.relative(process.cwd(), CARPETA)}\n`);
  process.stdout.write(`ASSISTANT_SIGNING_KEY_FILE=${PRIVADA}\n`);
  process.stdout.write(`SIA_AGENTE_CLAVE_PUBLICA_ARCHIVO=${PUBLICA}\n`);
}

Generar();
