/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL.
 */
'use strict';

const express = require('express');
const { EnvolverAsincrono } = require('../../common/async-handler');
const { CAPABILITY } = require('../../infrastructure/auth/capabilities');
const { CrearControlCapacidad } = require('../../infrastructure/auth/authorization-policy');

/*
  GET  /api/asistente/disponibilidad (Paso 8): { disponible } para la interfaz
  POST /api/asistente/consultas
  DELETE /api/asistente/conversaciones/:id (Paso 8.1): Nueva conversación o salida; 204 siempre
  La capacidad se exige antes de leer el cuerpo y otra vez en el servicio.
  El cuerpo es JSON acotado a 8 KB con un solo campo: pregunta.
*/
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
  return router;
}

module.exports = { CrearEnrutadorAsistente };
