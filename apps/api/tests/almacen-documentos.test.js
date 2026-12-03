/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-03.
 * HU-026 y RF-058. El mismo contenido se reconoce aunque cambie la extensión.
 */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { CrearAlmacenDocumentos } = require('../src/modules/ciclo-caso/almacen-documentos');

describe('almacén de documentos del caso', () => {
  test('otra extensión del mismo contenido reutiliza la clave', () => {
    const directorio = fs.mkdtempSync(path.join(os.tmpdir(), 'sia-doc-'));
    try {
      const almacen = CrearAlmacenDocumentos(directorio);
      const contenido = Buffer.from('contenido sintetico del expediente');
      const primero = almacen.Guardar(40, 'nota.pdf', contenido);
      const segundo = almacen.Guardar(40, 'nota.docx', contenido);
      expect(primero.duplicadoEnDisco).toBe(false);
      expect(segundo.clave).toBe(primero.clave);
      expect(segundo.duplicadoEnDisco).toBe(true);
      expect(segundo.hash).toBe(primero.hash);
      expect(fs.readdirSync(path.join(directorio, '40'))).toHaveLength(1);
    } finally {
      fs.rmSync(directorio, { recursive: true, force: true });
    }
  });
});
