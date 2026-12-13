/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL.
 */
'use strict';

const express = require('express');
const { EnvolverAsincrono } = require('../../common/async-handler');
const { CAPABILITY } = require('../../infrastructure/auth/capabilities');
const { CrearControlCapacidad } = require('../../infrastructure/auth/authorization-policy');
const { ErrorInfraestructura } = require('../../common/errors');

/*
  GET  /api/asistente/disponibilidad (Paso 8): { disponible } para la interfaz
  POST /api/asistente/consultas
  DELETE /api/asistente/conversaciones/:id (Paso 8.1): Nueva conversación o salida; 204 siempre
  La capacidad se exige antes de leer el cuerpo y otra vez en el servicio.
  El cuerpo es JSON acotado a 8 KB con un solo campo: pregunta.
  POST /api/asistente/exportaciones/respuesta (Paso 8.3): PDF o XLSX de una respuesta sellada
  POST /api/asistente/exportaciones/conversacion (Paso 8.3): PDF de la conversación visible
  Las exportaciones exigen assistant.query y reporting.export antes de leer el cuerpo.
*/

function EnviarArchivo(res, resultado) {
  const ascii = resultado.nombre.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^\x20-\x7E]|["\\]/g, '');
  res.setHeader('Content-Type', resultado.tipo);
  res.setHeader('Content-Disposition',
    `attachment; filename="${ascii}"; filename*=UTF-8''${encodeURIComponent(resultado.nombre)}`);
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.status(200).end(resultado.archivo);
}

function Exportacion(modulo) {
  if (!modulo.exportacion) {
    throw new ErrorInfraestructura('El Asistente de datos no está disponible en este entorno.');
  }
  return modulo.exportacion;
}
function CrearEnrutadorAsistente(modulo) {
  const router = express.Router();
  router.get(
    '/disponibilidad',
    CrearControlCapacidad(CAPABILITY.ASSISTANT_QUERY),
    EnvolverAsincrono(async (req, res) => {
      res.status(200).json(await modulo.servicio.Disponibilidad(req.acceso));
    })
  );
  router.post(
    '/consultas',
    CrearControlCapacidad(CAPABILITY.ASSISTANT_QUERY),
    express.json({ limit: '8kb', strict: true }),
    EnvolverAsincrono(async (req, res) => {
      const respuesta = await modulo.servicio.Consultar(req.acceso, req.body);
      res.status(200).json(respuesta);
    })
  );
  router.delete(
    '/conversaciones/:id',
    CrearControlCapacidad(CAPABILITY.ASSISTANT_QUERY),
    EnvolverAsincrono(async (req, res) => {
      await modulo.servicio.EliminarConversacion(req.acceso, req.params.id);
      res.status(204).end();
    })
  );
  router.post(
    '/exportaciones/respuesta',
    CrearControlCapacidad(CAPABILITY.ASSISTANT_QUERY),
    CrearControlCapacidad(CAPABILITY.REPORTING_EXPORT),
    express.json({ limit: '6mb', strict: true }),
    EnvolverAsincrono(async (req, res) => {
      EnviarArchivo(res, await Exportacion(modulo).ExportarRespuesta(req.acceso, req.body));
    })
  );
  router.post(
    '/exportaciones/conversacion',
    CrearControlCapacidad(CAPABILITY.ASSISTANT_QUERY),
    CrearControlCapacidad(CAPABILITY.REPORTING_EXPORT),
    express.json({ limit: '24mb', strict: true }),
    EnvolverAsincrono(async (req, res) => {
      EnviarArchivo(res, await Exportacion(modulo).ExportarConversacion(req.acceso, req.body));
    })
  );
  return router;
}

module.exports = { CrearEnrutadorAsistente };
