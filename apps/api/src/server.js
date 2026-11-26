'use strict';

const { CargarConfiguracion } = require('./config/load-config');
const { CrearRegistro } = require('./common/logger');
const { RegistrarProteccionDeProceso } = require('./common/proteccion-proceso');
const { CrearAplicacion } = require('./app');
const { CrearPasarelaBases } = require('./infrastructure/database/sql-client');
const { CrearAdaptadorSidinacc } = require('./infrastructure/integrations/sidinacc-adapter');

/**
 * Arranca la API con la configuración del entorno
 *
 * Abre las dos bases, conecta el adaptador de solo lectura de la réplica
 * y escucha en local. Si SIA_CENCINAI y SIDINACC_LOCAL usan el mismo
 * usuario, deja una advertencia: el aislamiento de permisos no queda
 * demostrado
 *
 * Devuelve el servidor y DetenerServidor para que las pruebas puedan
 * cerrar el proceso sin depender de señales del sistema
 */
function IniciarServidor(env = process.env) {
  // Valida el entorno antes de abrir puertos o conexiones
  const config = CargarConfiguracion(env);
  const logger = CrearRegistro(config.logLevel);
  // Un corte de conexión queda anotado y el proceso sigue.
  // Una excepción fatal pide el cierre para no atender en un estado roto.
  RegistrarProteccionDeProceso(logger);
  // Dos pools: escritura en SIA_CENCINAI y lectura de SIDINACC_LOCAL
  const databases = CrearPasarelaBases(config, {
    registrarFallo: (codigo) => logger.error('Conexión de base recuperable', {
      driverCode: codigo
    })
  });
  // Único camino de la API hacia la réplica institucional
  const adapter = CrearAdaptadorSidinacc(databases.sidinacc);
  // La aplicación recibe dependencias ya construidas y no las abre sola
  const app = CrearAplicacion({ config, databases, adapter, logger });

  // El mismo usuario no demuestra que la réplica quede en solo lectura
  if (config.sameDatabaseUser) {
    logger.warn(
      'Las conexiones SIA y SIDINACC usan el mismo usuario. El aislamiento de permisos no está verificado.'
    );
  }

  const server = app.listen(config.port, config.host, () => {
    logger.info('API escuchando', {
      host: config.host,
      port: config.port,
      environment: config.nodeEnv
    });
  });

  // Puerto ocupado u otro fallo de escucha termina el proceso
  server.on('error', (error) => {
    // Solo el código del sistema, sin volcar la pila al registro
    logger.error('No se pudo escuchar', { driverCode: error.code || 'LISTEN_ERROR' });
    process.exit(1);
  });

  let closing = false;
  /**
   * Cierra primero el puerto y después los pools
   * Una segunda señal no repite el cierre
   */
  async function DetenerServidor() {
    if (closing) {
      return;
    }
    closing = true;
    logger.info('Cierre ordenado iniciado');
    // Esperar close evita cortar solicitudes que aún responden
    await new Promise((resolve) => {
      server.close(() => resolve());
    });
    await databases.close();
    logger.info('Cierre ordenado completado');
  }

  return { server, DetenerServidor };
}

// Este archivo también se importa en pruebas; solo escucha si es el entry
if (require.main === module) {
  try {
    const running = IniciarServidor();
    const stop = () => {
      // El código 0 se fija al terminar el cierre, también si el cierre falla
      running.DetenerServidor().finally(() => process.exit(0));
    };
    process.on('SIGINT', stop);
    process.on('SIGTERM', stop);
  } catch (error) {
    // La configuración inválida se informa sin secretos y sin arrancar
    const message = error instanceof Error ? error.message : 'Configuración inválida.';
    console.error(JSON.stringify({
      level: 'error',
      code: 'INVALID_CONFIGURATION',
      message
    }));
    // exitCode deja terminar el proceso sin cortar la escritura del error
    process.exitCode = 1;
  }
}

module.exports = { IniciarServidor };
